"""Server-run turns (ADR-072 decision 1): a turn the server holds, not the device that sent it.

``TurnRunner.start`` consumes ``kernel.stream(turn)`` in its **own asyncio task** and appends every
frame to a :class:`~aura_core.ports.turn_runs.TurnRunLog`. The sender's HTTP stream is only a
follower of that log, so a disconnect ends the follower and nothing else; a returning device reads
from the sequence number it last saw. The kernel is untouched and stays the only execution path
(ADR-006): this changes *who holds the stream*, not what may execute. Stop is an explicit request
(:meth:`stop`), and "stop all" still reaches the run because the kernel registers the runner's
task with :class:`ActiveTurns` like any other turn.

A run ends in exactly one terminal status (``domain/turn_runs.py``). A turn that ends holding calls
for approval is ``waiting_approval``; approving is a new request, as without server-run. A worker
that dies leaves a ``running`` record with no heartbeat; :meth:`reconcile` turns that into
``interrupted`` and frees the session, so followers get an end instead of waiting forever.

Layering: ``kernel`` may import ``domain`` and ``ports`` only (``tests/architecture``).
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from datetime import datetime, timezone
from typing import Any

from ..domain.turn_runs import RunMeta, status_for_done_frame
from ..ports.turn_runs import TurnRunLog
from .active_turns import ActiveTurns

__all__ = ["TurnInProgress", "TurnRunner"]

logger = logging.getLogger(__name__)

_WATCH_POLL_S = 0.2
#: Margin on a session claim beyond the run's own ceiling, so a claim never lapses under a live run.
_CLAIM_MARGIN_S = 120


class TurnInProgress(Exception):
    """The session already has a running run; ``run_id`` is that run."""

    def __init__(self, run_id: str) -> None:
        super().__init__("a turn is already running for this session")
        self.run_id = run_id


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TurnRunner:
    def __init__(
        self,
        kernel_stream: Callable[[Any], AsyncIterator[Mapping[str, Any]]],
        log: TurnRunLog,
        active_turns: ActiveTurns,
        cancellation: Any,
        settings: Any,
        *,
        clock: Callable[[], datetime] = _utcnow,
        telemetry: Any = None,
        session_status: Any = None,
    ) -> None:
        self._stream = kernel_stream
        self._log = log
        self._active = active_turns
        self._cancellation = cancellation
        self._settings = settings
        self._clock = clock
        #: ``CloudTelemetry`` (WP-11) or ``None``. Observation only: it never decides anything.
        self._telemetry = telemetry
        #: ``CloudSessionTurnStatus`` or ``None``: moves a cloud session's status when a turn starts
        #: and when it ends (``turn_started`` / ``turn_finished``), and keeps its conversation (the
        #: message at the start, the reply at ``turn_closing``). Bookkeeping only; never raises.
        self._session_status = session_status
        self._tasks: set[asyncio.Task] = set()

    # -- starting ------------------------------------------------------------------------------

    async def start(
        self,
        turn: Any,
        *,
        owner_id: str,
        session_key: str | None,
        on_counted: Callable[[], Awaitable[None]],
        on_failed_uncounted: Callable[[], Awaitable[None]],
    ) -> RunMeta:
        run_id = uuid.uuid4().hex
        if session_key is not None:
            claim_ttl = self._settings.max_run_s + _CLAIM_MARGIN_S
            if not await self._log.claim_session(session_key, run_id, ttl_s=claim_ttl):
                holder = await self._log.session_holder(session_key)
                # A holder whose worker died would block the session until its claim lapsed:
                # reconcile it, and claim again if that freed the session.
                if holder is not None:
                    await self.reconcile_any(holder)
                if not await self._log.claim_session(session_key, run_id, ttl_s=claim_ttl):
                    raise TurnInProgress(holder or await self._log.session_holder(session_key) or "")
        try:
            meta = await self._log.open(run_id, owner_id, session_key)
        except BaseException:
            if session_key is not None:
                await self._log.release_session(session_key, run_id)
            raise
        self._observe("turn_started", run_id=run_id, owner_id=owner_id, session_key=session_key)
        await self._session_hook("turn_started", owner_id, session_key, run_id=run_id, turn=turn)
        task = asyncio.get_running_loop().create_task(
            self._run(turn, run_id, owner_id, session_key, on_counted, on_failed_uncounted),
            name=f"turn-run-{run_id}",
        )
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return meta

    # -- the run itself ------------------------------------------------------------------------

    async def _run(
        self, turn: Any, run_id: str, owner_id: str, session_key: str | None,
        on_counted: Callable[[], Awaitable[None]], on_failed_uncounted: Callable[[], Awaitable[None]],
    ) -> None:
        task = asyncio.current_task()
        assert task is not None
        watch = self._cancellation.watch(owner_id, run_id)
        heartbeat = asyncio.create_task(self._heartbeat(run_id))
        watcher = asyncio.create_task(self._watch(watch, owner_id, task))
        status: str | None = None
        saw_error = False
        counted = False
        stream = None
        began = time.monotonic()
        try:
            async with asyncio.timeout(self._settings.max_run_s):
                stream = self._stream(turn)
                async for frame in stream:
                    ftype = str(frame.get("type", "message"))
                    await self._log.append(run_id, ftype, frame)
                    if ftype in ("token", "done") and not counted:
                        counted = True
                        await self._safe(on_counted)
                    if ftype == "done":
                        status = status_for_done_frame(frame)
                    elif ftype == "error":
                        if frame.get("error") == "turn_stopped":
                            status = "stopped"
                        else:
                            saw_error = True
            if status is None:
                status = "failed" if saw_error else "done"
        except TimeoutError:
            await self._append_quietly(run_id, "error", {
                "type": "error", "error": "run_timeout",
                "message": "The turn ran longer than the server allows and was ended."})
            status = "failed"
        except asyncio.CancelledError:
            if self._active.consume_stop(task) or watch.cancelled:
                task.uncancel()
                await self._append_quietly(run_id, "error", {
                    "type": "error", "error": "turn_stopped", "message": "The turn was stopped."})
                status = "stopped"
            else:
                # The process is going away (shutdown / deploy): say so and let the cancel through.
                status = "interrupted"
                raise
        except Exception as exc:
            logger.exception("server-run turn failed")
            await self._append_quietly(run_id, "error", {
                "type": "error", "error": "internal_error", "message": type(exc).__name__})
            status = "failed"
        finally:
            heartbeat.cancel()
            watcher.cancel()
            for t in (heartbeat, watcher):
                try:
                    await t
                except (asyncio.CancelledError, Exception):
                    pass
            await self._safe(watch.close)
            if stream is not None and hasattr(stream, "aclose"):
                await self._safe(stream.aclose)
            final = status or "interrupted"
            # Before the log says the run is over: a device that sees the end and reads the session finds
            # the reply already there.
            await self._session_hook("turn_closing", owner_id, session_key, run_id=run_id, outcome=final)
            recorded = final  # what the log says; differs when reconcile() ended the run first
            try:
                recorded = (await self._log.finish(run_id, final)).status
            except Exception:
                logger.exception("could not record the end of run %s", run_id)
            if session_key is not None:
                await self._safe(lambda: self._log.release_session(session_key, run_id))
            if recorded == final:  # else reconcile() already reported this run as interrupted
                self._observe(
                    "turn_finished", run_id=run_id, owner_id=owner_id, session_key=session_key,
                    outcome=final, seconds=time.monotonic() - began)
                await self._session_hook("turn_finished", owner_id, session_key, final)
            if not counted:
                await self._safe(on_failed_uncounted)

    async def _heartbeat(self, run_id: str) -> None:
        while True:
            await asyncio.sleep(self._settings.heartbeat_s)
            try:
                await self._log.touch(run_id)
            except Exception:  # pragma: no cover - a cache blip must not end the run
                logger.debug("heartbeat failed", exc_info=True)

    async def _watch(self, watch: Any, owner_id: str, task: asyncio.Task) -> None:
        while not watch.cancelled:
            await asyncio.sleep(_WATCH_POLL_S)
        if not self._active.stop_task(owner_id, task) and not self._active.is_tracked(owner_id, task):
            # The kernel has not registered the turn yet (a stop that landed before the first frame).
            self._active.mark_stopped(task)
            task.cancel()

    def _observe(self, method: str, **fields: Any) -> None:
        if self._telemetry is None:
            return
        try:
            getattr(self._telemetry, method)(**fields)
        except Exception:  # pragma: no cover - observation never fails a run
            logger.debug("turn telemetry failed", exc_info=True)

    async def _session_hook(self, method: str, *args: Any, **fields: Any) -> None:
        if self._session_status is None:
            return
        try:
            await getattr(self._session_status, method)(*args, **fields)
        except Exception:  # pragma: no cover - bookkeeping never fails a run
            logger.debug("cloud session status update failed", exc_info=True)

    @staticmethod
    async def _safe(fn: Callable[[], Awaitable[Any]]) -> None:
        try:
            await fn()
        except Exception:
            logger.exception("server-run turn hook failed")

    async def _append_quietly(self, run_id: str, ftype: str, data: Mapping[str, Any]) -> None:
        try:
            await self._log.append(run_id, ftype, data)
        except Exception:
            logger.debug("could not append the closing frame", exc_info=True)

    # -- controls ------------------------------------------------------------------------------

    async def stop(self, owner_id: str, run_id: str) -> bool:
        """Ask the run to stop; True if it was running. Another owner's run is "not running"."""
        meta = await self._log.meta(run_id)
        if meta is None or meta.owner_id != owner_id:
            return False
        meta = await self.reconcile(owner_id, run_id)
        if meta is None or meta.status != "running":
            return False
        await self._cancellation.request(owner_id, run_id)
        self._observe("turn_stop_requested", run_id=run_id, owner_id=owner_id)
        return True

    async def reconcile(self, owner_id: str, run_id: str) -> RunMeta | None:
        """The run's meta, first ending a ``running`` run whose heartbeat went silent as
        ``interrupted`` (its worker died) and freeing its session."""
        meta = await self._log.meta(run_id)
        if meta is None or meta.owner_id != owner_id:
            return None
        return await self._reconcile_meta(meta)

    async def reconcile_any(self, run_id: str) -> RunMeta | None:
        meta = await self._log.meta(run_id)
        return None if meta is None else await self._reconcile_meta(meta)

    async def _reconcile_meta(self, meta: RunMeta) -> RunMeta:
        if meta.status != "running":
            return meta
        silent_s = (self._clock() - meta.updated_at).total_seconds()
        if silent_s <= self._settings.stale_after_s:
            return meta
        await self._append_quietly(meta.run_id, "error", {
            "type": "error", "error": "run_interrupted",
            "message": "The server running this turn went away before it finished."})
        await self._session_hook(
            "turn_closing", meta.owner_id, meta.session_key, run_id=meta.run_id, outcome="interrupted")
        ended = await self._log.finish(meta.run_id, "interrupted")
        if meta.session_key is not None:
            await self._log.release_session(meta.session_key, meta.run_id)
        self._observe(
            "turn_finished", run_id=meta.run_id, owner_id=meta.owner_id, session_key=meta.session_key,
            outcome="interrupted", seconds=(self._clock() - meta.created_at).total_seconds(), reconciled=True)
        await self._session_hook("turn_finished", meta.owner_id, meta.session_key, "interrupted")
        return ended
