"""Server-run turns over HTTP (ADR-072 WP-02): detach, follow, status and stop.

``POST /api/v3/chat/stream`` with ``detach=true`` hands the turn to the ``TurnRunner``
(``kernel/turn_runner.py``); the response is a *follower* of the run's frame log. Closing it ends
only the follower -- the turn keeps running and any device may pick it up again::

    GET  /chat/runs/{run_id}                 status, last_seq, first_seq
    GET  /chat/runs/{run_id}/events          frames after ``after`` (long-polls ``wait_s``)
    POST /chat/runs/{run_id}/stop            ask the run to stop (idempotent)

A frame carries ``seq``; the SSE follower sends it as the event ``id``, so a client that comes back
sends ``after=<last id>`` to ``/events`` (or reads from 0 to replay). A follower asking for a
sequence number older than the retained window is told (``gap``) rather than shown a silent hole.

**Ownership.** Every route is owner-scoped: another person's run id answers exactly as a missing one
(404 ``run_not_found``), so neither frames nor existence leak. **Off by default**: with
``AURA_SERVER_RUN_TURNS_ENABLED`` false ``detach=true`` is a 400 ``server_run_disabled`` (never run
attached behind the caller's back) and the run routes answer 404.

No ``from __future__ import annotations``: FastAPI resolves the route signatures by name.
"""

import asyncio
import json
import time
from typing import Any, Callable

__all__ = ["SSE_KEEPALIVE_S", "detach_refusal", "register_turn_run_routes", "start_detached_turn"]

#: Same cadence as ``api.v3.SSE_KEEPALIVE_S`` (nginx closes a proxied response after 300 s of silence).
SSE_KEEPALIVE_S = 15.0
_FOLLOW_SLEEP_S = 0.1
_STOP_WAIT_S = 2.0


def _error(JSONResponse: Any, status: int, code: str, message: str, **extra: Any) -> Any:
    return JSONResponse(status_code=status, content={"error": code, "message": message, **extra})


def detach_refusal(container: Any, caller: Any, JSONResponse: Any) -> Any | None:
    """The refusal for a ``detach=true`` request that cannot be honoured, or ``None`` if it can."""
    if getattr(container, "turn_runner", None) is None:
        return _error(JSONResponse, 400, "server_run_disabled",
                      "Server-run turns are not enabled on this deployment; send the request without detach.")
    if caller.is_service:
        return _error(JSONResponse, 400, "server_run_unsupported", "A service key cannot start a server-run turn.")
    return None


def _session_key(user_id: str, session_id: str | None) -> str | None:
    # Scoped by owner: two people who happen to pick the same session id never block each other,
    # and a 409 can only ever name the caller's own run.
    return None if not session_id else f"{user_id}:{session_id}"


def _sse(frame: Any) -> bytes:
    return f"id: {frame.seq}\nevent: {frame.type}\ndata: {json.dumps(frame.data, default=str)}\n\n".encode()


async def start_detached_turn(
    container: Any, caller: Any, turn: Any, session_id: str | None, reservation: Any,
    *, release_turn: Callable, StreamingResponse: Any, JSONResponse: Any, correlation_id: str,
) -> Any:
    """Start the run and answer with a follower of it (or 409 when the session already has one)."""
    from ..kernel.turn_runner import TurnInProgress

    runner = container.turn_runner
    user_id = caller.user_id.value

    async def counted() -> None:  # the reservation stays: the message is the person's from the first token
        return None

    async def failed_uncounted() -> None:
        await release_turn(reservation)

    try:
        meta = await runner.start(
            turn, owner_id=user_id, session_key=_session_key(user_id, session_id),
            on_counted=counted, on_failed_uncounted=failed_uncounted,
        )
    except TurnInProgress as busy:
        await release_turn(reservation)
        return _error(JSONResponse, 409, "turn_in_progress",
                      "A turn is already running for this session; wait for it or stop it.", run_id=busy.run_id)
    except BaseException:
        await release_turn(reservation)
        raise
    return StreamingResponse(
        _follow(container, user_id, meta.run_id, after=0),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                 "X-Correlation-Id": correlation_id, "X-Run-Id": meta.run_id},
    )


async def _follow(container: Any, owner_id: str, run_id: str, *, after: int) -> Any:
    """Re-yield the run's frames as SSE until it ends. Never touches the runner's task: leaving
    (cancelled by the server on a disconnect) ends this generator and nothing else."""
    log, runner = container.turn_run_log, container.turn_runner
    cursor, told_gap, last_sent = after, False, time.monotonic()
    while True:
        meta, frames, gap = await log.read(run_id, after=cursor)
        if gap and not told_gap:
            told_gap = True
            yield (f"event: gap\ndata: {json.dumps({'type': 'gap', 'first_seq': meta.first_seq})}\n\n").encode()
        for frame in frames:
            yield _sse(frame)
            cursor = frame.seq
            last_sent = time.monotonic()
        if frames:
            continue
        if meta.status != "running":
            return
        # A dead worker's run ends here for its followers instead of never.
        if (await runner.reconcile(owner_id, run_id)) is None:
            return
        if time.monotonic() - last_sent >= SSE_KEEPALIVE_S:
            yield b": keepalive\n\n"
            last_sent = time.monotonic()
        await asyncio.sleep(_FOLLOW_SLEEP_S)


def register_turn_run_routes(
    router: Any, container: Any, *, principal: Callable, Depends: Any, JSONResponse: Any,
) -> None:
    from fastapi import Query

    async def owned(caller: Any, run_id: str) -> Any | None:
        """The caller's run (after ending it if its worker died), else ``None`` -- one answer for a
        missing run, another person's run and a deployment without server-run turns."""
        runner = getattr(container, "turn_runner", None)
        if runner is None or caller.is_service:
            return None
        return await runner.reconcile(caller.user_id.value, run_id)

    def not_found(run_id: str) -> Any:
        return _error(JSONResponse, 404, "run_not_found", "run not found", run_id=run_id)

    def meta_body(meta: Any) -> dict[str, Any]:
        return {"run_id": meta.run_id, "status": meta.status, "last_seq": meta.last_seq,
                "first_seq": meta.first_seq, "created_at": meta.created_at.isoformat(),
                "updated_at": meta.updated_at.isoformat()}

    @router.get("/chat/runs/{run_id}")
    async def run_status(run_id: str, caller: Any = Depends(principal)) -> Any:
        meta = await owned(caller, run_id)
        return not_found(run_id) if meta is None else JSONResponse(content=meta_body(meta))

    @router.get("/chat/runs/{run_id}/events")
    async def run_events(
        run_id: str,
        after: int = Query(0, ge=0),
        limit: int = Query(200, ge=1, le=500),
        wait_s: float = Query(0.0, ge=0.0, le=120.0),
        caller: Any = Depends(principal),
    ) -> Any:
        meta = await owned(caller, run_id)
        if meta is None:
            return not_found(run_id)
        deadline = time.monotonic() + min(wait_s, float(container.settings.server_run_turns.follow_max_wait_s))
        log, runner = container.turn_run_log, container.turn_runner
        while True:
            meta, frames, gap = await log.read(run_id, after=after, limit=limit)
            if frames or meta.status != "running" or time.monotonic() >= deadline:
                break
            await asyncio.sleep(_FOLLOW_SLEEP_S)
            meta = await runner.reconcile(caller.user_id.value, run_id) or meta
        cursor = frames[-1].seq if frames else after
        return JSONResponse(content={
            "status": meta.status,
            "frames": [{"seq": f.seq, "at": f.at.isoformat(), "type": f.type, "data": f.data} for f in frames],
            "last_seq": cursor,
            "gap": gap,
            "done": meta.status != "running" and cursor >= meta.last_seq,
        })

    @router.post("/chat/runs/{run_id}/stop")
    async def run_stop(run_id: str, caller: Any = Depends(principal)) -> Any:
        meta = await owned(caller, run_id)
        if meta is None:
            return not_found(run_id)
        stopped = await container.turn_runner.stop(caller.user_id.value, run_id)
        deadline = time.monotonic() + _STOP_WAIT_S
        while stopped and time.monotonic() < deadline:
            meta = await container.turn_run_log.meta(run_id) or meta
            if meta.status != "running":
                break
            await asyncio.sleep(0.05)
        meta = await container.turn_run_log.meta(run_id) or meta
        hold_cancelled = False
        holds = getattr(container, "approval_holds", None)
        if not stopped and holds is not None and meta.status == "waiting_approval" and meta.session_key:
            # Stop during an approval wait (ADR-072 WP-06): nothing is running to cancel, so the
            # stop ends the hold -- the held call can no longer be approved -- and leaves the saved
            # workspace alone.
            session_id = meta.session_key.removeprefix(f"{caller.user_id.value}:")
            hold_cancelled = await holds.cancel(caller.user_id.value, session_id)
        return JSONResponse(content={
            "stopped": stopped or hold_cancelled, "status": meta.status,
            **({"hold_cancelled": True} if hold_cancelled else {}),
        })
