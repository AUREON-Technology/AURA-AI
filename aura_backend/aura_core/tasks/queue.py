"""The agent task queue: priorities, concurrency caps, scheduled starts, fair ordering (ADR-043).

``AIKernel`` is the only execution path and stays so: the queue never runs anything itself. It
decides *when* a user's task may start and hands it to a ``runner`` (``KernelTaskRunner``), which
builds a kernel turn from the request the owner submitted. This is the layer ``llm/admission.py``
is not: admission queues individual *generations* inside the router; this queues *tasks* -- whole
agent turns that may make many generations -- so a person's backlog cannot hold every slot.

Ordering, for the slots that are free right now:

1. **Priority** (``high`` < ``normal`` < ``low``), with *aging*: a waiting task gains one level per
   ``aging_s`` seconds, so a ``low`` task is not starved by a steady stream of ``normal`` ones.
2. **Fairness**: among equals, the user running the fewest tasks goes first, so one person's twenty
   queued tasks do not push another's single one behind all of them.
3. **Arrival order**.

Two caps apply to what *runs*: ``max_concurrent`` overall and ``max_concurrent_per_user``. Two
bound what *waits*: ``max_queued`` and ``max_queued_per_user``; past either, :meth:`submit` refuses
with :class:`TaskQueueFullError` (429 + ``Retry-After``) rather than accepting work it will not get
to. A task may carry ``run_at``; it is invisible to the picker until then.

All of this is per process (see ``AgentTaskSettings``). A task's *record* is shared through the
store, so any worker can show its status; only the owning worker can run or cancel it directly, and
a cancel that reaches another worker is picked up from the record by the owner's heartbeat loop.

Lifecycle: :meth:`start` is called when the app starts and :meth:`stop` when it shuts down; ``stop``
cancels running work and marks every task it still holds, so none is left reading ``running`` for
a process that is gone. A *crash* cannot do that, which is what the heartbeat is for: a queued or
running task whose heartbeat has gone silent is reported ``failed`` (``interrupted``).
"""

from __future__ import annotations

import asyncio
import re
import itertools
import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping

from ..domain.errors import ConflictError, RateLimitedError
from ..domain.cooperative_stop import StopToken, stop_scope
from ..domain.side_effects import SideEffectLog, side_effect_scope
from ..execution.progress import StepProgress, progress_scope
from ..observability.logging import get_logger
from .models import PRIORITIES, TRANSIENT_ERROR_KINDS, AgentTask, TaskOutcome, TaskStatus

__all__ = ["AgentTaskQueue", "TaskQueueFullError", "TaskStateMovedError", "is_stale"]

logger = get_logger("tasks.queue")

Runner = Callable[[AgentTask, Mapping[str, Any]], Awaitable[TaskOutcome]]


class TaskStateMovedError(ConflictError):
    """409: the task's status changed between the caller reading it and queueing it again (another
    approve or retry won, or it was cancelled). The caller reloads and decides again (FR-AG-02)."""

    kind = "task_state_moved"


class TaskQueueFullError(RateLimitedError):
    """Nothing was accepted: the queue is at a bound. 429 with ``Retry-After``; the same request
    may be sent again later (its idempotency key, if any, is released)."""

    kind = "task_queue_full"


class _RecordMoved(Exception):
    """The task record changed between a read and the write that was based on it (AG-021)."""


@dataclass(eq=False)
class _Entry:
    task_id: str
    owner: str
    rank: int
    seq: int
    eligible_at: datetime
    reservation: Any = None
    release: Callable[[Any], Awaitable[None]] | None = None
    ready: bool = False
    runner_task: "asyncio.Task[Any] | None" = None
    cancel_reason: str | None = None
    #: Serialises this task's record writes within the process: a heartbeat that read the record
    #: just before the final state was saved must not write the old state back over it.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    finished: bool = False
    #: The running task's step progress (ADR-066), saved with the heartbeat and at the end.
    progress: StepProgress | None = None
    #: Side-effecting tools this attempt let through (KAN-192).
    effects: SideEffectLog | None = None
    #: The cross-worker running place this attempt holds for its owner (KAN-195), if any.
    slot: int | None = None
    #: The fleet-wide running place, with ``AURA_AGENT_TASKS_SHARED_LIMITS`` (KAN-195).
    gslot: int | None = None
    #: A cancel's request to stop at the next step, before any hard cancel (KAN-199).
    stop: StopToken = field(default_factory=StopToken)
    #: The one grace-then-cancel in progress for this attempt, so every heartbeat and every cancel
    #: request joins it instead of starting another (a second hard cancel landing while the first
    #: is still unwinding would interrupt the task's own clean-up).
    stop_task: "asyncio.Task[None] | None" = None


def is_stale(task: AgentTask, *, now: datetime, stale_after_s: float) -> bool:
    """A queued or running task whose process stopped vouching for it."""
    if task.status not in TaskStatus.LIVE:
        return False
    beat = task.heartbeat_at or task.updated_at
    return (now - beat).total_seconds() > stale_after_s


class AgentTaskQueue:
    def __init__(
        self, *, store: Any, runner: Runner, settings: Any, clock: Any = None,
        on_finished: Any = None, reservations: Any = None, metrics: Any = None,
        revoke_holds: Any = None,
    ) -> None:
        self._store = store
        #: ``async revoke_holds(task)``: makes the confirmations a parked task is waiting on unanswerable
        #: (SEC-002), so cancelling the task also ends what could still approve its calls. A failure in
        #: it is logged and never stops the cancel. ``None``: tasks hold no revocable confirmations.
        self._revoke_holds = revoke_holds
        #: The ``Metrics`` object (KAN-198), or ``None``. Duck-typed: this layer does not import the
        #: observability package, and a series that is missing is skipped, never raised.
        self._metrics = metrics
        #: Called with the task as recorded once a run ends (ADR-065: plan-ready and finished
        #: notifications). A failure in it is logged and never reaches the task.
        self._on_finished = on_finished
        #: How a reservation survives its process (KAN-191): an object with ``dump(reservation)``
        #: -> a JSON-safe dict (or ``None``), ``load(dict)`` -> the reservation, and an async
        #: ``release(reservation)``. ``None``: tasks carry no reservation to give back.
        self._reservations = reservations
        self._runner = runner
        self._s = settings
        self._clock = clock
        self._pending: dict[str, _Entry] = {}
        self._running: dict[str, _Entry] = {}
        self._running_by_user: dict[str, int] = defaultdict(int)
        self._seq = itertools.count(1)
        self._wake = asyncio.Event()
        self._loop_task: "asyncio.Task[None] | None" = None
        self._beat_task: "asyncio.Task[None] | None" = None
        self._stopping = False
        self._last_recovery = 0.0

    # -- time ------------------------------------------------------------------------------

    def _now(self) -> datetime:
        if self._clock is not None and hasattr(self._clock, "now"):
            return self._clock.now()
        return datetime.now(timezone.utc)

    # -- lifecycle -------------------------------------------------------------------------

    @property
    def running(self) -> bool:
        return self._loop_task is not None and not self._loop_task.done()

    async def start(self) -> None:
        """Idempotent. Safe to call again after :meth:`stop` (a test client re-entering its
        lifespan)."""
        if self.running:
            return
        self._stopping = False
        self._wake = asyncio.Event()
        loop = asyncio.get_running_loop()
        self._loop_task = loop.create_task(self._run_loop(), name="agent-task-queue")
        self._beat_task = loop.create_task(self._heartbeat_loop(), name="agent-task-heartbeat")
        logger.info("agent task queue started", extra={
            "max_concurrent": self._s.max_concurrent, "max_queued": self._s.max_queued,
        })
        await self.recover()

    async def stop(self) -> None:
        """Cancel running work, mark every task still held, and stop the loops. Never raises."""
        if self._loop_task is None and not self._pending and not self._running:
            return
        self._stopping = True
        for task in (self._loop_task, self._beat_task):
            if task is not None:
                task.cancel()
        for task in (self._loop_task, self._beat_task):
            if task is not None:
                try:
                    await task
                except (asyncio.CancelledError, Exception):
                    pass
        self._loop_task = self._beat_task = None

        running = list(self._running.values())
        for entry in running:
            entry.cancel_reason = "shutdown"
            if entry.runner_task is not None:
                entry.runner_task.cancel()
        runners = [e.runner_task for e in running if e.runner_task is not None]
        if runners:
            # Inside the container's 5 s per-resource shutdown bound.
            await asyncio.wait(runners, timeout=3.5)

        for entry in list(self._pending.values()):
            self._pending.pop(entry.task_id, None)
            await self._hand_back(entry)
        logger.info("agent task queue stopped")

    async def _hand_back(self, entry: _Entry) -> None:
        """A task this process never got to is not lost with it (KAN-191): it stays ``queued``,
        marked as held by nobody, with its reservation kept on the record, and the next process to
        start takes it up (:meth:`recover`). One that was never fully stored is just dropped."""
        if not entry.ready:
            await self._give_back(entry)
            return
        try:
            task = await self._store.get(entry.owner, entry.task_id)
            if task is None or task.is_terminal:
                await self._give_back(entry)
                return
            if task.status == TaskStatus.QUEUED:
                await self._store.save(task.with_(orphaned=True, updated_at=self._now()))
                return
        except Exception:
            logger.warning("could not hand a waiting task back on shutdown", exc_info=True)
        await self._mark_unfinished(entry, "server_shutdown",
                                    "the server shut down before this task started")

    async def _mark_unfinished(self, entry: _Entry, kind: str, message: str) -> None:
        try:
            task = await self._store.get(entry.owner, entry.task_id)
            if task is not None and not task.is_terminal:
                now = self._now()
                failed = task.with_(
                    status=TaskStatus.FAILED, finished_at=now, updated_at=now,
                    error={"kind": kind, "message": message, "retryable": True, "details": {}},
                )
                await self._store.save(failed)
                self._observe_final(failed)
        except Exception:
            logger.warning("could not mark a task on shutdown", exc_info=True)
        await self._give_back(entry)

    # -- submission ------------------------------------------------------------------------

    def _retry_after(self) -> int:
        # A rough, honest hint: roughly one task-slot's worth of waiting, bounded.
        return max(5, min(300, int(self._s.task_timeout_s // max(1, self._s.max_concurrent) // 10)))

    async def submit(
        self, task: AgentTask, spec: Mapping[str, Any], *, reservation: Any = None,
        release: Callable[[Any], Awaitable[None]] | None = None,
    ) -> AgentTask:
        """Accept ``task`` (status ``queued``) or refuse it. Creates its record and spec."""
        await self.start()
        self._admit(task.owner)
        await self._admit_shared(task)
        entry = self._enter(task, reservation, release)
        try:
            await self._store.create(task, spec)
            await self._keep_reservation(task, reservation)
        except BaseException:
            self._pending.pop(task.id, None)
            raise
        entry.ready = True
        self._wake.set()
        return task

    async def requeue(
        self, task: AgentTask, spec: Mapping[str, Any], *, reservation: Any = None,
        release: Callable[[Any], Awaitable[None]] | None = None, expected_status: str | None = None,
    ) -> AgentTask:
        """Queue an existing task again (an approval resumes it). Same bounds as :meth:`submit`.

        With ``expected_status`` the move to ``queued`` is compare-and-set (FR-AG-02, AG-103,
        AG-111): it is written only if the stored record is still in that status and unchanged since
        it was read here, so two concurrent approves or retries queue the task once and a cancel that
        lands first is not overwritten. A lost race raises :class:`TaskStateMovedError` (409)."""
        await self.start()
        self._admit(task.owner)
        await self._admit_shared(task)
        if expected_status is not None and self.owns(task.id):
            # A second approve or retry reaching this process while the first is queued or running
            # (review of #595, 2026-12-21): refused before it can replace the first one's entry.
            # No await between this check and ``_enter``, so two calls cannot both pass it.
            raise TaskStateMovedError(
                "the task changed while it was being queued; reload it and try again",
                details={"expected": expected_status, "status": "queued"},
            )
        entry = self._enter(task, reservation, release)
        try:
            version = None
            if expected_status is not None:
                current, version = await self._store.get_versioned(task.owner, task.id)
                if current is None or current.status != expected_status:
                    raise TaskStateMovedError(
                        "the task changed while it was being queued; reload it and try again",
                        details={"expected": expected_status, "status": current.status if current else None},
                    )
            queued = task.with_(orphaned=False)
            if expected_status is None:
                await self._store.set_spec(task.owner, task.id, spec)
                await self._store.save(queued)
            else:
                if not await self._store.save_if(queued, version):
                    raise TaskStateMovedError(
                        "the task changed while it was being queued; reload it and try again",
                        details={"expected": expected_status},
                    )
                # Only the request that won the compare-and-set writes its spec, so a losing
                # approve cannot leave its approvals on the task.
                await self._store.set_spec(task.owner, task.id, spec)
            await self._keep_reservation(task, reservation)
        except BaseException:
            # Only this call's own entry: another call's entry for the same task stays queued.
            if self._pending.get(task.id) is entry:
                self._pending.pop(task.id, None)
            raise
        entry.ready = True
        self._wake.set()
        return task

    def _admit(self, owner: str) -> None:
        waiting = len(self._pending)
        mine = sum(1 for e in self._pending.values() if e.owner == owner)
        if waiting >= self._s.max_queued:
            raise TaskQueueFullError(
                "the task queue is full; try again shortly", retry_after=self._retry_after(),
                details={"scope": "global", "queued": waiting, "limit": self._s.max_queued},
            )
        if mine >= self._s.max_queued_per_user:
            raise TaskQueueFullError(
                "you have too many tasks waiting; wait for some to start or cancel some",
                retry_after=self._retry_after(),
                details={"scope": "user", "queued": mine, "limit": self._s.max_queued_per_user},
            )

    async def _admit_fleet(self, task: AgentTask) -> None:
        """``MAX_QUEUED`` for the whole fleet (with ``AURA_AGENT_TASKS_SHARED_LIMITS``): the waiting
        tasks of every owner among the newest created, wherever they are held. Same read-before-write
        caveat as the per-user count. An unreadable store leaves the local limit in force."""
        try:
            live = await self._store.live_tasks()
        except Exception:
            logger.warning("could not count waiting tasks across workers", exc_info=True)
            return
        now = self._now()
        count = sum(1 for t in live if t.status == TaskStatus.QUEUED and t.id != task.id
                    and not is_stale(t, now=now, stale_after_s=self._s.stale_after_s))
        if count >= self._s.max_queued:
            raise TaskQueueFullError(
                "the task queue is full; try again shortly", retry_after=self._retry_after(),
                details={"scope": "global", "queued": count, "limit": self._s.max_queued},
            )

    async def _admit_shared(self, task: AgentTask) -> None:
        """The per-user queue limit across every worker (KAN-195): the owner's tasks that are
        waiting, wherever they are held. The local count in :meth:`_admit` only sees this process.
        It is a read before a write, so two workers admitting at the same instant can overshoot
        the limit by up to the number of workers; it does not drift. If the store cannot be
        read the local limit stands alone."""
        if self._s.shared_limits:
            await self._admit_fleet(task)
        limit = self._s.max_queued_per_user
        try:
            waiting = await self._store.list_tasks(
                task.owner, status=TaskStatus.QUEUED, limit=limit + 1)
        except Exception:
            logger.warning("could not count a user's waiting tasks across workers", exc_info=True)
            return
        now = self._now()
        count = sum(1 for t in waiting if t.id != task.id
                    and not is_stale(t, now=now, stale_after_s=self._s.stale_after_s))
        if count >= limit:
            raise TaskQueueFullError(
                "you have too many tasks waiting; wait for some to start or cancel some",
                retry_after=self._retry_after(),
                details={"scope": "user", "queued": count, "limit": limit},
            )

    def _enter(self, task: AgentTask, reservation: Any, release: Any) -> _Entry:
        eligible = max(task.created_at, task.run_at) if task.run_at else task.created_at
        entry = _Entry(
            task_id=task.id, owner=task.owner, rank=PRIORITIES.get(task.priority, 1),
            seq=next(self._seq), eligible_at=eligible, reservation=reservation, release=release,
        )
        self._pending[task.id] = entry
        return entry

    # -- introspection ---------------------------------------------------------------------

    def poke(self) -> None:
        """Ask the loop to look again now (after a clock change a test or an operator made)."""
        self._wake.set()

    def owns(self, task_id: str) -> bool:
        return task_id in self._pending or task_id in self._running

    # -- observability (KAN-198) -----------------------------------------------------------

    @staticmethod
    def _kind_label(error: Mapping[str, Any] | None) -> str:
        """``error.kind`` as a metric label: the recorded kinds are a fixed vocabulary, and anything
        else (a custom or malformed value) is "other" rather than a new series."""
        kind = (error or {}).get("kind") if isinstance(error, Mapping) else None
        if not kind:
            return ""
        text = str(kind)
        return text if re.fullmatch(r"[a-z][a-z0-9_]{0,39}", text) else "other"

    def _observe_final(self, task: AgentTask) -> None:
        """Count a task that has reached a final state, once, where its record is written."""
        if self._metrics is None:
            return
        try:
            self._metrics.agent_tasks_total.labels(
                status=str(task.status), error_kind=self._kind_label(task.error)).inc()
            if (task.error or {}).get("details", {}).get("dead_letter"):
                self._metrics.agent_tasks_dead_lettered_total.inc()
        except Exception:  # pragma: no cover - never lets a metric touch a task
            logger.debug("task metrics unavailable", exc_info=True)

    def _observe_lost(self) -> None:
        if self._metrics is None:
            return
        try:
            self._metrics.agent_tasks_total.labels(status=str(TaskStatus.FAILED), error_kind="lost").inc()
        except Exception:  # pragma: no cover
            logger.debug("task metrics unavailable", exc_info=True)

    @staticmethod
    def _waiting_since(task: AgentTask) -> datetime:
        """When a queued task became eligible to run: its ``run_at`` (a retry's backoff), else when
        it was last queued (a re-run), else when it was created."""
        return task.run_at or (task.updated_at if task.attempts > 0 else task.created_at)

    def _sync_gauges(self) -> None:
        """This process's own running and waiting counts, refreshed on every turn of the run loop
        (at most a second apart)."""
        if self._metrics is None:
            return
        try:
            self._metrics.agent_tasks_running_here.set(len(self._running))
            self._metrics.agent_tasks_queued_here.set(len(self._pending))
        except Exception:  # pragma: no cover
            logger.debug("task metrics unavailable", exc_info=True)

    def _observe_wait(self, task: AgentTask, started: datetime) -> None:
        if self._metrics is None:
            return
        try:
            self._metrics.agent_task_queue_wait_seconds.observe(
                max(0.0, (started - self._waiting_since(task)).total_seconds()))
        except Exception:  # pragma: no cover
            logger.debug("task metrics unavailable", exc_info=True)

    def _observe_retry(self, error: Mapping[str, Any] | None) -> None:
        if self._metrics is None:
            return
        try:
            self._metrics.agent_task_retries_total.labels(error_kind=self._kind_label(error)).inc()
        except Exception:  # pragma: no cover
            logger.debug("task metrics unavailable", exc_info=True)

    async def fleet_health(self) -> dict[str, Any]:
        """What the whole fleet is doing, read from the shared store (not this process's view):
        waiting, running, running-but-silent, and the age of the oldest waiting task. Raises when the
        store does; the callers (readiness, the scrape) treat that as "unknown"."""
        now = self._now()
        tasks = await self._store.live_tasks(limit=self._s.recover_window)
        queued = [t for t in tasks if t.status == TaskStatus.QUEUED]
        running = [t for t in tasks if t.status == TaskStatus.RUNNING]
        ages = [(now - self._waiting_since(t)).total_seconds()
                for t in queued if (t.run_at is None or t.run_at <= now)]
        return {
            "queued": len(queued), "running": len(running),
            "stale": sum(1 for t in running if is_stale(t, now=now, stale_after_s=self._s.stale_after_s)),
            "oldest_queued_age_s": round(max(ages), 1) if ages else 0.0,
            "window": self._s.recover_window,
        }

    def stats(self) -> dict[str, Any]:
        return {
            "running": len(self._running), "queued": len(self._pending),
            "max_concurrent": self._s.max_concurrent, "max_queued": self._s.max_queued,
        }

    def position(self, task_id: str) -> int | None:
        """1-based place among this process's waiting tasks by the order the picker would take
        them (ignoring slot limits), or ``None`` if it is not waiting here."""
        entry = self._pending.get(task_id)
        if entry is None:
            return None
        now = self._now()
        order = sorted(self._pending.values(), key=lambda e: self._key(e, now))
        return order.index(entry) + 1

    # -- the loop --------------------------------------------------------------------------

    def _key(self, entry: _Entry, now: datetime) -> tuple[int, int, int]:
        waited = max(0.0, (now - entry.eligible_at).total_seconds())
        rank = max(0, entry.rank - int(waited // self._s.aging_s))
        return (rank, self._running_by_user[entry.owner], entry.seq)

    def _pick(self, now: datetime) -> _Entry | None:
        best: _Entry | None = None
        best_key: tuple[int, int, int] | None = None
        for entry in self._pending.values():
            if not entry.ready or entry.eligible_at > now:
                continue
            if self._running_by_user[entry.owner] >= self._s.max_concurrent_per_user:
                continue
            key = self._key(entry, now)
            if best_key is None or key < best_key:
                best, best_key = entry, key
        return best

    def _dispatch(self) -> None:
        now = self._now()
        while len(self._running) < self._s.max_concurrent:
            entry = self._pick(now)
            if entry is None:
                return
            self._pending.pop(entry.task_id, None)
            self._running[entry.task_id] = entry
            self._running_by_user[entry.owner] += 1
            entry.runner_task = asyncio.get_running_loop().create_task(
                self._execute(entry), name=f"agent-task-{entry.task_id}"
            )

    def _sleep_for(self) -> float:
        now = self._now()
        soonest = None
        for entry in self._pending.values():
            if entry.eligible_at > now:
                delta = (entry.eligible_at - now).total_seconds()
                soonest = delta if soonest is None else min(soonest, delta)
        return max(0.05, min(1.0, soonest)) if soonest is not None else 1.0

    async def _run_loop(self) -> None:
        while not self._stopping:
            try:
                self._dispatch()
            except Exception:  # pragma: no cover - the loop must outlive one bad entry
                logger.exception("agent task dispatch failed")
            self._sync_gauges()
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=self._sleep_for())
            except asyncio.TimeoutError:
                pass
            self._wake.clear()

    async def _execute(self, entry: _Entry) -> None:
        outcome: TaskOutcome | None = None
        task: AgentTask | None = None
        #: The task is not this worker's to run or to write (finished, running elsewhere, or taken
        #: first): give back what this entry reserved and leave the record exactly as it is.
        yielded = False
        try:
            task, version = await self._store.get_versioned(entry.owner, entry.task_id)
            if task is None:
                # Evicted or expired while it waited: the caller was promised this task and there is
                # no record left to mark failed. Loud and counted (error_kind "lost"), not just a line.
                logger.error("a queued task's record is gone; dropping it (lost)",
                             extra={"task": entry.task_id})
                self._observe_lost()
                outcome = TaskOutcome(status=TaskStatus.FAILED, release_reservation=True)
                return
            if task.status != TaskStatus.QUEUED or task.cancel_requested:
                # Settled through another worker while it waited. A task that is already finished, or
                # that another worker is running right now, is not this worker's to touch: it used to be
                # written ``cancelled`` here, which erased a run in progress (NFR-004). Only a task
                # someone asked to cancel is settled, and only if the record has not moved since it was
                # read -- whoever moved it owns the outcome.
                if not task.is_terminal and (task.cancel_requested or task.status != TaskStatus.RUNNING):
                    settled = task.with_(
                        status=TaskStatus.CANCELLED, finished_at=self._now(), updated_at=self._now(),
                    )
                    if await self._store.save_if(settled, version):
                        self._observe_final(settled)
                yielded = True
                task = None
                return
            spec = await self._store.spec(entry.owner, entry.task_id)
            if spec is None:
                outcome = TaskOutcome(
                    status=TaskStatus.FAILED, release_reservation=True,
                    error={"kind": "task_expired", "retryable": True, "details": {},
                           "message": "the task's request is no longer stored; submit it again"},
                )
            elif not await self._take_slot(entry):
                # Another worker is already running this owner's share: wait, do not run.
                entry.eligible_at = self._now() + timedelta(seconds=self._defer_s())
                self._pending[entry.task_id] = entry
                task = None
                return
            else:
                now = self._now()
                self._observe_wait(task, now)
                running = task.with_(status=TaskStatus.RUNNING, started_at=now, updated_at=now,
                                     heartbeat_at=now)
                # Compare-and-set (NFR-004): the record must still be exactly what was read as queued.
                # Two workers can both pick up one task (a recovery requeue plus a worker that had only
                # stalled); exactly one of them wins this write and runs it.
                if not await self._store.save_if(running, version):
                    await self._free_slot(entry)
                    logger.info("another worker took the task first", extra={"task": entry.task_id})
                    yielded = True
                    task = None
                    return
                task = running
                entry.progress = StepProgress()
                entry.effects = SideEffectLog(on_first=lambda e=entry: self._persist_side_effects(e))
                with progress_scope(entry.progress.note), side_effect_scope(entry.effects), \
                        stop_scope(entry.stop):
                    outcome = await asyncio.wait_for(
                        self._runner(task, spec), timeout=self._s.task_timeout_s
                    )
                    if entry.stop.honored and outcome.status != TaskStatus.CANCELLED:
                        # It stopped early because it was asked to, at a step boundary: what it
                        # finished is kept, and nothing was cut off mid-step.
                        outcome = TaskOutcome(
                            status=TaskStatus.CANCELLED, release_reservation=True,
                            result={**(outcome.result or {}), "stopped_at": "step_boundary"},
                            run_id=outcome.run_id, turn_id=outcome.turn_id,
                        )
        except asyncio.TimeoutError:
            outcome = TaskOutcome(
                status=TaskStatus.FAILED, release_reservation=True,
                error={"kind": "timeout", "retryable": True, "details": {},
                       "message": f"the task ran longer than {int(self._s.task_timeout_s)} seconds"},
            )
        except asyncio.CancelledError:
            if entry.cancel_reason == "shutdown":
                outcome = TaskOutcome(
                    status=TaskStatus.FAILED, release_reservation=True,
                    error={"kind": "server_shutdown", "retryable": True, "details": {},
                           "message": "the server shut down while this task was running"},
                )
            else:
                outcome = TaskOutcome(status=TaskStatus.CANCELLED, release_reservation=True)
        except Exception as exc:
            logger.exception("agent task runner crashed", extra={"task": entry.task_id})
            outcome = TaskOutcome(
                status=TaskStatus.FAILED, release_reservation=True,
                error={"kind": "internal_error", "retryable": False, "details": {},
                       "message": f"the task failed unexpectedly ({type(exc).__name__})"},
            )
        finally:
            await self._free_slot(entry)
            self._running.pop(entry.task_id, None)
            self._running_by_user[entry.owner] -= 1
            if self._running_by_user[entry.owner] <= 0:
                self._running_by_user.pop(entry.owner, None)
            self._wake.set()
            if outcome is not None:
                await self._finish(entry, task, outcome)
            elif yielded:
                entry.finished = True
                await self._give_back(entry)

    # -- per-user cap across workers (KAN-195) ----------------------------------------------

    def _lease_s(self) -> int:
        return max(1, math.ceil(self._s.stale_after_s))

    def _defer_s(self) -> float:
        return max(1.0, self._s.heartbeat_s / 2)

    async def _take_slot(self, entry: _Entry) -> bool:
        """Claim one of the owner's running places in the shared store. ``False`` only when every
        place is held (by this or another worker). If the store cannot be reached the task runs
        under this process's own cap alone: a cache outage should not stop every task."""
        try:
            index = await self._store.claim_user_slot(
                entry.owner, self._s.max_concurrent_per_user, self._lease_s())
        except Exception:
            logger.warning("could not claim a per-user running place; using this process's cap",
                           exc_info=True)
            return True
        if index is None:
            return False
        entry.slot = index
        if self._s.shared_limits:
            try:
                gindex = await self._store.claim_global_slot(self._s.max_concurrent, self._lease_s())
            except Exception:
                logger.warning("could not claim a fleet running place; using this process's cap",
                               exc_info=True)
                return True
            if gindex is None:
                await self._free_slot(entry)  # the user's place goes back; the fleet is full
                return False
            entry.gslot = gindex
        return True

    async def _free_slot(self, entry: _Entry) -> None:
        gindex, entry.gslot = entry.gslot, None
        if gindex is not None:
            try:
                await self._store.release_global_slot(gindex)
            except Exception:
                logger.warning("could not release a fleet running place", exc_info=True)
        index, entry.slot = entry.slot, None
        if index is None:
            return
        try:
            await self._store.release_user_slot(entry.owner, index)
        except Exception:
            logger.warning("could not release a per-user running place", exc_info=True)

    async def _persist_side_effects(self, entry: _Entry) -> None:
        """Write down, as soon as it happens, that this attempt let a side-effecting tool through, so
        a crash that loses this process still leaves the fact on the record (KAN-192)."""
        async with entry.lock:
            await self._store.update(
                entry.owner, entry.task_id,
                lambda t: t.with_(side_effects=True)
                if not t.side_effects and t.status == TaskStatus.RUNNING else None)

    def _final_error(self, entry: _Entry, base: AgentTask, outcome: TaskOutcome) -> dict[str, Any] | None:
        """The failure as recorded. A task whose attempt changed the world is not offered for a
        re-run, and one that has used its attempts is ``dead_letter`` (KAN-192)."""
        error = outcome.error
        if outcome.status != TaskStatus.FAILED or not error:
            return error
        error = dict(error)
        details = dict(error.get("details") or {})
        effects = entry.effects
        if effects is not None and effects.ran:
            error["retryable"] = False
            details["side_effects_ran"] = True
            details["side_effect_tools"] = list(effects.tools)
            if effects.in_flight:
                # Stopped while one of them was still running: whether it took effect is unknown
                # (KAN-199), which is different from "it ran and finished".
                details["outcome_unknown"] = True
                details["in_flight_tools"] = list(effects.in_flight)
        cap = self._s.max_attempts
        if cap and error.get("retryable") and base.attempts >= cap:
            error["retryable"] = False
            details["dead_letter"] = True
            details["max_attempts"] = cap
        error["details"] = details
        return error

    def _backoff(self, auto_retries: int, retry_after: Any) -> float:
        """Seconds before the next automatic run: doubling from ``auto_retry_base_s``, capped at
        ``auto_retry_max_s``, jittered by up to 20% so a fleet of tasks that failed together does not
        come back together, and never sooner than the provider asked (``retry_after``)."""
        delay = min(self._s.auto_retry_max_s, self._s.auto_retry_base_s * (2 ** auto_retries))
        delay *= random.uniform(0.8, 1.2)
        try:
            delay = max(delay, float(retry_after or 0))
        except (TypeError, ValueError):
            pass
        return min(delay, self._s.auto_retry_max_s)

    async def _save_queued(self, queued: AgentTask, version: bytes | None) -> None:
        if not await self._store.save_if(queued, version):
            raise _RecordMoved()

    async def _auto_retry(
        self, entry: _Entry, base: AgentTask, status: str, error: Mapping[str, Any] | None,
        now: datetime, *, version: bytes | None,
    ) -> AgentTask | None:
        """Run a task that failed for a transient reason again, on its own (KAN-192, opt-in).

        Only a failure that says nothing about the task (``TRANSIENT_ERROR_KINDS``), that is still
        retryable after the side-effect and attempt checks, and within ``auto_retry_attempts``.
        A restart (``server_shutdown``) hands the task back for the next process; anything else
        waits out a backoff in this one. Returns the queued task, or ``None`` when the failure
        stands."""
        if (self._s.auto_retry_attempts <= 0 or status != TaskStatus.FAILED or not error
                or not error.get("retryable") or error.get("kind") not in TRANSIENT_ERROR_KINDS
                or base.auto_retries >= self._s.auto_retry_attempts or base.cancel_requested):
            return None
        shutdown = error.get("kind") == "server_shutdown"
        if self._stopping and not shutdown:
            return None
        if await self._store.spec(entry.owner, entry.task_id) is None:
            return None
        if shutdown:
            queued = base.with_(
                status=TaskStatus.QUEUED, updated_at=now, finished_at=None, heartbeat_at=now,
                attempts=base.attempts + 1, auto_retries=base.auto_retries + 1, result=None,
                error=None, orphaned=True, side_effects=False,
            )
            await self._save_queued(queued, version)  # its reservation stays on the record for the next process
            self._observe_retry(error)
            return queued
        delay = self._backoff(base.auto_retries, (error.get("details") or {}).get("retry_after"))
        queued = base.with_(
            status=TaskStatus.QUEUED, updated_at=now, finished_at=None, heartbeat_at=now,
            run_at=now + timedelta(seconds=delay), attempts=base.attempts + 1,
            auto_retries=base.auto_retries + 1, result=None, error=None, orphaned=False,
            side_effects=False,
        )
        await self._save_queued(queued, version)
        self._observe_retry(error)
        # The reservation moves to the waiting entry; this one returns before it is given back.
        again = self._enter(queued, entry.reservation, entry.release)
        again.ready = True
        self._wake.set()
        return queued

    async def _finish(self, entry: _Entry, task: AgentTask | None, outcome: TaskOutcome) -> None:
        recorded: AgentTask | None = None
        try:
            async with entry.lock:
                entry.finished = True
                for _attempt in range(8):
                    latest, version = await self._store.get_versioned(entry.owner, entry.task_id)
                    base = latest or task
                    if base is None:
                        break
                    now = self._now()
                    status = outcome.status
                    if latest is not None and latest.status == TaskStatus.CANCELLED:
                        status = TaskStatus.CANCELLED  # a cancel that landed first stays a cancel
                    finished = None if status in (
                        TaskStatus.AWAITING_APPROVAL, TaskStatus.QUEUED) else now
                    error = self._final_error(entry, base, outcome)
                    result = outcome.result if outcome.result is not None else base.result
                    if (status == TaskStatus.CANCELLED and entry.effects is not None
                            and entry.effects.in_flight):
                        # A cancel is a hard stop: a side-effecting call it interrupted may or may
                        # not have taken effect. Say so on the record instead of a bare "cancelled".
                        result = {**(result or {}), "outcome_unknown": list(entry.effects.in_flight)}
                    try:
                        again = await self._auto_retry(entry, base, status, error, now, version=version)
                        if again is not None:
                            # Not finished: the task is queued again, and keeps its reservation.
                            return
                        final = base.with_(
                            status=status, updated_at=now, finished_at=finished, heartbeat_at=now,
                            result=result,
                            error=error, run_id=outcome.run_id or base.run_id,
                            turn_id=outcome.turn_id or base.turn_id,
                            cancel_requested=base.cancel_requested and status != TaskStatus.CANCELLED,
                            progress=entry.progress.view() if entry.progress is not None else base.progress,
                        )
                        if latest is None or not await self._store.save_if(final, version):
                            if latest is not None:
                                raise _RecordMoved()
                            await self._store.save(final)  # the record is gone: nothing to protect
                    except _RecordMoved:
                        # Another worker wrote the record since we read it (a cancel, a heartbeat): decide
                        # again from what it holds now instead of overwriting it (AG-021).
                        continue
                    recorded = final
                    self._observe_final(final)
                    break
                else:
                    logger.warning("a task's record kept changing; its outcome was not recorded")
        except Exception:
            logger.warning("could not record a task's outcome", exc_info=True)
        if self._on_finished is not None and recorded is not None:
            try:
                await self._on_finished(recorded)
            except Exception:
                logger.warning("a task's finished hook failed", exc_info=True)
        if outcome.release_reservation or outcome.status in (TaskStatus.FAILED, TaskStatus.CANCELLED):
            await self._give_back(entry)

    async def _give_back(self, entry: _Entry) -> None:
        if entry.release is not None and entry.reservation is not None:
            reservation, entry.reservation = entry.reservation, None
            try:
                await entry.release(reservation)
            except Exception:
                logger.warning("could not give back a task's reserved message", exc_info=True)

    # -- heartbeat and cross-worker cancel -------------------------------------------------

    async def _heartbeat_loop(self) -> None:
        while not self._stopping:
            await asyncio.sleep(self._s.heartbeat_s)
            try:
                await self._beat()
            except asyncio.CancelledError:
                raise
            except Exception:  # pragma: no cover
                logger.warning("agent task heartbeat failed", exc_info=True)

    async def _beat(self) -> None:
        now = self._now()
        if now.timestamp() - self._last_recovery >= self._s.stale_after_s / 2:
            await self.recover()
        for entry in self._running.values():
            if entry.gslot is not None:
                try:
                    await self._store.refresh_global_slot(entry.gslot, self._lease_s())
                except Exception:
                    logger.warning("could not refresh a fleet running place", exc_info=True)
            if entry.slot is not None:
                try:
                    await self._store.refresh_user_slot(entry.owner, entry.slot, self._lease_s())
                except Exception:
                    logger.warning("could not refresh a per-user running place", exc_info=True)
        for entry in [*self._pending.values(), *self._running.values()]:
            async with entry.lock:
                if entry.finished:
                    continue
                task = await self._store.get(entry.owner, entry.task_id)
                if task is None:
                    continue
                running = entry.task_id in self._running
                if task.status == TaskStatus.CANCELLED or (task.cancel_requested and running):
                    # Cancelled through another worker: honour it here, where the work is.
                    if running and entry.runner_task is not None and not entry.runner_task.done():
                        entry.cancel_reason = "cancelled"
                        self._start_stop(entry)
                    elif not running:
                        self._pending.pop(entry.task_id, None)
                        await self._give_back(entry)
                    continue
                if task.status in TaskStatus.LIVE:
                    # Only the heartbeat's own fields, on whatever the record holds *now*: a cancel flag a
                    # peer set since the read above must survive (AG-021).
                    view = entry.progress.view() if entry.progress is not None else None
                    await self._store.update(
                        entry.owner, entry.task_id,
                        lambda t: t.with_(heartbeat_at=now, progress=view if view is not None else t.progress)
                        if t.status in TaskStatus.LIVE else None)

    # -- recovery (KAN-191) ----------------------------------------------------------------

    async def _keep_reservation(self, task: AgentTask, reservation: Any) -> None:
        """Write down what was reserved, so a process that did not take it can give it back."""
        if self._reservations is None or reservation is None:
            return
        try:
            dumped = self._reservations.dump(reservation)
            if dumped is not None:
                await self._store.set_reservation(task.owner, task.id, dumped)
        except Exception:
            logger.warning("could not record a task's reservation", exc_info=True)

    async def _release_recorded(self, task: AgentTask) -> None:
        """Give back the reservation written down for ``task``, at most once across all workers."""
        if self._reservations is None:
            return
        try:
            if not await self._store.claim_once(task.owner, "release", task.id):
                return
            recorded = await self._store.reservation(task.owner, task.id)
            if recorded is None:
                return
            await self._reservations.release(self._reservations.load(recorded))
        except Exception:
            logger.warning("could not give back an interrupted task's reservation", exc_info=True)

    def _orphan(self, task: AgentTask, now: datetime) -> bool:
        """Whether nobody vouches for ``task``: a clean shutdown handed it back, or its process
        went silent past the stale threshold."""
        return task.orphaned or is_stale(task, now=now, stale_after_s=self._s.stale_after_s)

    async def recover(self) -> int:
        """Take up the tasks no process holds (called at start and then from the heartbeat).

        A waiting task whose process stopped cleanly, or went silent, is put back in this queue
        (bounded by ``max_recoveries``; its ``run_at`` still applies). A *running* one cannot be
        re-run -- it may have already acted -- so it is reported ``failed`` / ``interrupted`` with
        its reservation given back and the finished notification sent. One worker wins each
        claim; the rest skip it. Never raises. Returns how many tasks it dealt with.
        """
        self._last_recovery = self._now().timestamp()
        handled = 0
        try:
            tasks = await self._store.live_tasks(limit=self._s.recover_window)
        except Exception:
            logger.warning("task recovery could not list live tasks", exc_info=True)
            return 0
        now = self._now()
        for task in tasks:
            if self.owns(task.id) or not self._orphan(task, now):
                continue
            try:
                if await self._recover_one(task, requeue=True) is not None:
                    handled += 1
            except Exception:
                logger.warning("could not recover a task", exc_info=True,
                               extra={"task": task.id})
        if handled:
            logger.info("recovered agent tasks", extra={"count": handled})
            self._wake.set()
        return handled

    async def _recover_one(self, task: AgentTask, *, requeue: bool) -> AgentTask | None:
        """Handle one task nobody holds. ``None`` when another worker already claimed it."""
        marker = f"{task.id}:{task.updated_at.isoformat()}:{task.attempts}:{task.recoveries}"
        if not await self._store.claim_once(task.owner, "recover", marker):
            return None
        now = self._now()
        spec = await self._store.spec(task.owner, task.id) if task.status == TaskStatus.QUEUED else None
        if (requeue and task.status == TaskStatus.QUEUED and spec is not None
                and task.recoveries < self._s.max_recoveries):
            revived = task.with_(orphaned=False, recoveries=task.recoveries + 1,
                                 heartbeat_at=now, updated_at=now)
            await self._store.save(revived)
            entry = self._enter(revived, None, None)
            if self._reservations is not None:
                # The reservation stays on the record; this process only knows how to read it.
                recorded = await self._store.reservation(task.owner, task.id)
                if recorded is not None:
                    entry.reservation = self._reservations.load(recorded)
                    entry.release = self._reservations.release
            entry.ready = True
            return revived
        message = ("the server that was running this task stopped; submit it again"
                   if task.status == TaskStatus.RUNNING else
                   "the server stopped before this task started and it could not be restarted; "
                   "submit it again")
        details: dict[str, Any] = {}
        if task.status == TaskStatus.RUNNING and task.side_effects:
            # The process died after letting a side-effecting tool through; nobody saw it finish.
            details = {"side_effects_ran": True, "outcome_unknown": True}
        failed = task.with_(
            status=TaskStatus.FAILED, finished_at=now, updated_at=now, orphaned=False,
            error={"kind": "interrupted", "retryable": not details, "details": details,
                   "message": message},
        )
        await self._store.save(failed)
        self._observe_final(failed)
        await self._release_recorded(failed)
        if self._on_finished is not None:
            try:
                await self._on_finished(failed)
            except Exception:
                logger.warning("a task's finished hook failed", exc_info=True)
        return failed

    async def settle_stale(self, task: AgentTask) -> AgentTask:
        """What a read of ``task`` should see: if its process went silent, the task is dealt with
        now (as :meth:`recover` would) rather than only reported -- the reservation is given back
        and the notification sent, once, whichever worker or poll gets there first."""
        if self.owns(task.id) or not self._orphan(task, self._now()):
            return task
        try:
            settled = await self._recover_one(task, requeue=True)
        except Exception:
            logger.warning("could not settle a stale task", exc_info=True)
            return task
        if settled is not None:
            self._wake.set()
            return settled
        return await self._store.get(task.owner, task.id) or task  # another worker got there first

    # -- cancel ----------------------------------------------------------------------------

    def _start_stop(self, entry: _Entry) -> "asyncio.Task[None] | None":
        """Begin stopping a task running here, or join the stop already under way. The request to stop
        is made at once; the grace period and the hard cancel that may follow run as one background
        task per attempt, which the entry keeps (an unreferenced task can be collected mid-run).
        ``None`` when the task is not running here any more."""
        runner = entry.runner_task
        if runner is None or runner.done():
            return None
        entry.stop.request()
        if entry.stop_task is None or entry.stop_task.done():
            entry.stop_task = asyncio.get_running_loop().create_task(
                self._stop(entry, runner), name=f"stop-agent-task-{entry.task_id}")
        return entry.stop_task

    async def _stop(self, entry: _Entry, runner: "asyncio.Task[Any]") -> None:
        grace = self._s.cancel_grace_s
        if grace > 0:
            await asyncio.wait({runner}, timeout=grace)
        if not runner.done():
            runner.cancel()
            await asyncio.wait({runner}, timeout=5.0)

    async def _stop_running(self, entry: _Entry) -> None:
        """Stop a task running here: ask it to stop at the next step, give it ``cancel_grace_s`` to
        do so, and only then cancel it hard (KAN-199). A hard cancel can land inside a tool, which
        is what the outcome-unknown record is for; the grace period is what makes that the exception.
        Returns once the task has stopped (or the hard cancel has had 5 s to unwind)."""
        stopping = self._start_stop(entry)
        if stopping is not None:
            await asyncio.wait({stopping})

    #: Statuses ``cancel_all`` acts on: everything pending or running (owner decision D-5).
    #: ``plan_approved`` / ``plan_revised`` / ``plan_rejected`` are already decided and terminal.
    _CANCEL_ALL_STATUSES = (
        TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.AWAITING_APPROVAL, TaskStatus.PLAN_READY,
    )

    async def cancel_all(self, owner: str) -> tuple[dict[str, int], int]:
        """Cancel every pending or running task of ``owner`` (the stop-all button).

        Returns ``(cancelled_by_prior_status, failed)``. Counts are by the status a task had
        before, with no zero entries; ``failed`` counts tasks whose cancel raised (logged, and
        the rest still cancelled). Idempotent: terminal tasks are untouched, so a second press
        reports ``({}, 0)``. Only the owner's tasks are looked at. The snapshot is taken first
        so a task that is cancelled does not change what the sweep sees.
        """
        # The index window bounds the sweep (newest ~200 tasks), the same bound the list route has.
        snapshot = [
            t for t in await self._store.list_tasks(owner, limit=10_000)
            if t.status in self._CANCEL_ALL_STATUSES
        ]
        by_status: dict[str, int] = {}
        failed = 0
        for task in snapshot:
            try:
                after = await self.cancel(task)
            except Exception:
                failed += 1
                logger.warning("stop-all could not cancel a task", extra={"task": task.id}, exc_info=True)
                continue
            # A task that finished on its own between the snapshot and now is not "cancelled".
            if after.status in (TaskStatus.CANCELLED,) or after.cancel_requested:
                by_status[task.status] = by_status.get(task.status, 0) + 1
        return by_status, failed

    async def revoke_pending(self, task: AgentTask) -> None:
        """Make the held calls of a task that may no longer be approved unanswerable."""
        await self._revoke(task)

    async def _revoke(self, task: AgentTask) -> None:
        if self._revoke_holds is None:
            return
        try:
            await self._revoke_holds(task)
        except Exception:
            # Loud: a hold that stays answerable after its task was cancelled is the exposure SEC-002 closes.
            logger.error("could not revoke the held approvals of a cancelled task",
                         extra={"task": task.id}, exc_info=True)

    async def cancel_team_tasks(self, owner: str, workspace_id: str) -> int:
        """Cancel ``owner``'s pending tasks that read or are billed to ``workspace_id`` (a team
        they just left or were removed from; owner decision D-4, findings AG-102/AG-123). Their
        personal tasks and tasks of other teams are untouched. Returns how many were cancelled."""
        from .runner import team_workspaces_of

        cancelled = 0
        for task in await self._store.list_tasks(owner, limit=10_000):
            if task.is_terminal:
                continue
            spec = await self._store.spec(owner, task.id) or {}
            if workspace_id not in team_workspaces_of(spec):
                continue
            try:
                await self.cancel(task)
            except Exception:
                logger.warning("cancelling a removed member's team task %s failed", task.id, exc_info=True)
                continue
            cancelled += 1
        return cancelled

    async def cancel(self, task: AgentTask) -> AgentTask:
        """Cancel ``task`` (already authorised as the caller's). Returns its new state.

        Waiting or approving: cancelled at once. Running here: its turn is cancelled and the
        task reads ``cancelled`` once that unwinds. Running on another worker: flagged
        ``cancel_requested``; the owner's heartbeat loop stops it within ``heartbeat_s``."""
        if task.is_terminal:
            return task
        now = self._now()
        entry = self._running.get(task.id)
        if entry is not None and entry.runner_task is not None:
            entry.cancel_reason = "cancelled"
            await self._stop_running(entry)
            return await self._store.get(task.owner, task.id) or task.with_(status=TaskStatus.CANCELLED)
        pending = self._pending.pop(task.id, None)
        if pending is not None or task.status in (
            TaskStatus.QUEUED, TaskStatus.AWAITING_APPROVAL, TaskStatus.PLAN_READY,
        ):
            # A queued task may be an approved one whose holds nothing has claimed yet (AP-04).
            if task.status in (TaskStatus.AWAITING_APPROVAL, TaskStatus.QUEUED):
                await self._revoke(task)
            cancelled = await self._store.update(
                task.owner, task.id,
                lambda t: t if t.is_terminal else t.with_(
                    status=TaskStatus.CANCELLED, finished_at=now, updated_at=now, cancel_requested=True),
            ) or task
            if cancelled.status == TaskStatus.CANCELLED and not task.is_terminal:
                self._observe_final(cancelled)
            if pending is not None:
                await self._give_back(pending)
            return cancelled
        # Running, but not here.
        flagged = await self._store.update(
            task.owner, task.id,
            lambda t: t if t.is_terminal or t.cancel_requested else t.with_(cancel_requested=True, updated_at=now),
        )
        return flagged or task
