"""Background jobs for long adaptation work (adaptation upgrade, tier 2).

A twin snapshot can read several connectors for up to an hour each, and a gate run reads the
connected system once per generated tool. Both used to run inside the HTTP request: the console
waited on a request that a proxy would time out long before it finished. :class:`AdaptationJobs`
runs them as asyncio tasks in the gateway process that accepted them, and keeps each job's state,
progress and outcome in an :class:`~aura_core.ports.adaptation.AdaptationOpsStore`, so any worker
can answer "how is it going".

Rules:

- One active job per kind per project (:meth:`AdaptationOpsStore.claim`): a second snapshot while
  one runs is refused, not queued behind it.
- A running job writes a heartbeat. A job whose heartbeat is older than ``stale_after_s`` (its
  worker restarted or died) reads back as ``interrupted``; nothing it did is undone, the step it
  was in simply did not finish.
- Cancel asks the task to stop at its next step; in another worker it is recorded and honoured
  when that worker next reports progress.
- A failure records a short, safe reason (the error's kind and message for AURA's own errors, the
  exception type otherwise), never a vendor message that could echo a credential.
"""

from __future__ import annotations

import asyncio
import secrets
from dataclasses import replace
from datetime import timedelta
from typing import Any, Awaitable, Callable, Mapping

from ..domain.adaptation_ops import AdaptationJob, JobKind, JobState
from ..domain.errors import AuraError, ConflictError, NotFoundError
from ..observability.logging import get_logger

__all__ = ["AdaptationJobs", "JobCancelled", "Progress"]

logger = get_logger("adaptation.jobs")

#: ``progress(step=..., done=..., total=...)``: what a handler calls as it goes.
Progress = Callable[..., Awaitable[None]]
Handler = Callable[[Mapping[str, Any], str, Progress], Awaitable[Mapping[str, Any]]]


class JobCancelled(Exception):
    """Raised inside a handler (at a progress report) once its job was asked to stop."""


class AdaptationJobs:
    def __init__(self, *, project_id: str, store: Any, clock: Any, handlers: Mapping[JobKind, Handler],
                 heartbeat_s: float = 30.0, stale_after_s: float = 300.0, audit: Any = None) -> None:
        self._project_id = project_id
        self._store = store
        self._clock = clock
        self._handlers = dict(handlers)
        self._heartbeat_s = heartbeat_s
        self._stale_after = timedelta(seconds=stale_after_s)
        self._audit = audit
        self._tasks: dict[str, asyncio.Task] = {}

    @property
    def project_id(self) -> str:
        return self._project_id

    # -- starting ---------------------------------------------------------------------------

    async def start(self, kind: JobKind, *, by: str, params: Mapping[str, Any] | None = None,
                    not_since: Any = None) -> AdaptationJob:
        """Store and start a job, or refuse (``ConflictError``) while one of its kind is active."""
        if kind not in self._handlers:
            raise ConflictError("this install cannot run that kind of job", details={"kind": kind.value})
        await self._expire_stale(kind)
        now = self._clock.now()
        job = AdaptationJob(
            id=f"job_{secrets.token_hex(8)}", project_id=self._project_id, kind=kind, state=JobState.QUEUED,
            requested_by=by, created_at=now, updated_at=now, params=dict(params or {}),
            progress={"step": "queued"},
        )
        if not await self._store.claim(job, not_since=not_since):
            raise ConflictError(f"a {kind.value.replace('_', ' ')} job is already running for this project",
                                details={"kind": kind.value})
        self._tasks[job.id] = asyncio.get_running_loop().create_task(self._run(job))
        return job

    async def try_start(self, kind: JobKind, *, by: str, not_since: Any,
                        params: Mapping[str, Any] | None = None) -> AdaptationJob | None:
        """For schedules: start only if no job of ``kind`` is active or was created after
        ``not_since``; ``None`` when another worker (or an earlier tick) already did."""
        try:
            return await self.start(kind, by=by, params=params, not_since=not_since)
        except ConflictError:
            return None

    async def wait(self, job_id: str) -> AdaptationJob:
        """Wait for a job this process started (tests, the CLI) and return its final record."""
        task = self._tasks.get(job_id)
        if task is not None:
            await asyncio.gather(task, return_exceptions=True)
        found = await self.get(job_id)
        if found is None:
            raise NotFoundError("job not found", details={"id": job_id})
        return found

    # -- reading ----------------------------------------------------------------------------

    async def get(self, job_id: str) -> AdaptationJob | None:
        job = await self._store.get_job(self._project_id, job_id)
        return await self._fresh(job) if job is not None else None

    async def list(self, *, kind: JobKind | None = None, limit: int = 20) -> list[AdaptationJob]:
        return [await self._fresh(j) for j in await self._store.jobs(self._project_id, kind=kind, limit=limit)]

    async def cancel(self, job_id: str, *, by: str) -> AdaptationJob:
        job = await self.get(job_id)
        if job is None:
            raise NotFoundError("job not found", details={"id": job_id})
        if not job.active:
            raise ConflictError("the job has already finished", details={"state": job.state.value})
        await self._store.put_job(replace(job, cancel_requested=True, updated_at=self._clock.now()))
        task = self._tasks.get(job_id)
        if task is not None:
            task.cancel()
        await self._audit_event(job, "cancel_requested", by)
        return (await self.get(job_id)) or job

    async def shutdown(self) -> None:
        """Cancel this process's running jobs (gateway shutdown); they read back interrupted."""
        for task in list(self._tasks.values()):
            task.cancel()
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    # -- running ----------------------------------------------------------------------------

    async def _run(self, job: AdaptationJob) -> None:
        current = replace(job, state=JobState.RUNNING, updated_at=self._clock.now(), progress={"step": "starting"})
        await self._safe_put(current)
        state = {"job": current}
        beat = asyncio.get_running_loop().create_task(self._heartbeat(state))

        async def progress(**fields: Any) -> None:
            stored = await self._store.get_job(self._project_id, job.id)
            if stored is not None and stored.cancel_requested:
                raise JobCancelled()
            state["job"] = state["job"].with_progress(self._clock.now(), **fields)
            await self._safe_put(state["job"])

        try:
            result = await self._handlers[job.kind](job.params, job.requested_by, progress)
            final = state["job"].finished(JobState.SUCCEEDED, self._clock.now(), result=dict(result or {}))
        except (JobCancelled, asyncio.CancelledError):
            stored = await self._store.get_job(self._project_id, job.id)
            cancelled = stored is not None and stored.cancel_requested
            final = state["job"].finished(JobState.CANCELLED if cancelled else JobState.INTERRUPTED,
                                          self._clock.now(), error="cancelled" if cancelled else "worker_stopped")
        except AuraError as exc:
            final = state["job"].finished(JobState.FAILED, self._clock.now(), error=f"{exc.kind}: {exc.message}"[:300])
        except Exception as exc:  # a bug must still leave a finished record, not a job stuck "running"
            logger.exception("adaptation job failed", extra={"job": job.id, "kind": job.kind.value})
            final = state["job"].finished(JobState.FAILED, self._clock.now(), error=f"internal_error:{type(exc).__name__}")
        finally:
            beat.cancel()
        await self._safe_put(final)
        await self._audit_event(final, final.state.value, job.requested_by)
        self._tasks.pop(job.id, None)

    async def _heartbeat(self, state: dict[str, AdaptationJob]) -> None:
        while True:
            await asyncio.sleep(self._heartbeat_s)
            state["job"] = state["job"].with_progress(self._clock.now())
            await self._safe_put(state["job"])

    async def _safe_put(self, job: AdaptationJob) -> None:
        try:
            await self._store.put_job(job)
        except Exception:  # the store briefly unreachable must not kill the work itself
            logger.warning("could not record adaptation job progress", extra={"job": job.id})

    async def _fresh(self, job: AdaptationJob) -> AdaptationJob:
        """A running job whose heartbeat stopped, in a worker that is not running it, is interrupted."""
        if job.active and job.id not in self._tasks and self._clock.now() - job.updated_at > self._stale_after:
            stopped = job.finished(JobState.INTERRUPTED, self._clock.now(), error="worker_stopped")
            await self._safe_put(stopped)
            return stopped
        return job

    async def _expire_stale(self, kind: JobKind) -> None:
        for job in await self._store.jobs(self._project_id, kind=kind, limit=5):
            await self._fresh(job)

    async def _audit_event(self, job: AdaptationJob, outcome: str, by: str) -> None:
        if self._audit is None:
            return
        from ..ports.runtime import AuditEvent

        try:
            await self._audit.record(AuditEvent(
                action=f"adaptation.job.{job.kind.value}", actor=by, resource=f"job:{job.project_id}:{job.id}",
                outcome=outcome, detail={"error": job.error} if job.error else {},
            ))
        except Exception:  # pragma: no cover - defensive
            logger.debug("job audit write failed", exc_info=True)
