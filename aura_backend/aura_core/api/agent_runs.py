"""Agent runs as tasks: status, logs, cancel and a paged, filtered history (``/api/v3/agents/runs``).

An agent "task" here is an ``AgentRun`` (``aura_core/domain/agent_runs.py``): the durable record of
one bounded plan-execute loop, written as a chat turn plans. There is no separate "create" or
"start": a run exists because a turn ran, and it runs inside that request. What this adds around
the existing ``GET /agents/runs`` and ``GET /agents/runs/{id}``::

    GET  /agents/runs                  paged (cursor), filtered (agent, status, since, until, retry_of)
    GET  /agents/runs/{id}/status      a small, cheap answer for polling
    GET  /agents/runs/{id}/logs        the run's steps after ``after_seq``, for following a live run
    POST /agents/runs/{id}/cancel      ask a live run to stop (cooperative, at the next step boundary)

and ``retry_of`` on ``/chat``, which links a new run to the one it retries.

**Logs are structured and carry no content.** A step is a phase, a kind, a tool name, a status, an
error kind and a digest of the arguments (``domain/agent_runs.py``'s content rule): never the
user's words or the model's text. That is a property of the ledger, not something this route
chose, and it is why a log line cannot leak a prompt.

**Cancel is cooperative.** It stops *further* work: the run's budget gate refuses the next tool
dispatch and the loop ends at the next pass boundary. A model call or tool already running
finishes first. The turn then answers with what completed; a client that wants the stream gone
also closes it.

**Orphaned runs.** A run still ``running`` that no worker has touched for ``STALE_RUN_S`` lost its
worker. Every read and the cancel route close it (:func:`reconcile_run`), so a client following
``/logs`` stops instead of waiting for a step that will never come (FR-AG-10).

**Ownership.** Every read and write takes the caller's user id; another person's run id is
indistinguishable from one that does not exist (404). A service key has no runs.

No ``from __future__ import annotations``: ``register_run_ops`` defines nothing FastAPI must
resolve by name, but the module follows ``agents.py`` so the two cannot differ.
"""

import base64
import binascii
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..domain.agent_runs import AgentRun, AgentRunStatus
from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..domain.identifiers import AgentRunId
from ..kernel.active_turns import MAX_PAUSE_S
from .agent_audit import audit_agent_action

#: A ``running`` run untouched for this long, that no worker reports alive, has lost its worker. The
#: loop saves only between passes and a pause holds it for up to ``MAX_PAUSE_S`` (AG-025), so age alone
#: proves nothing: ``RunCancellation.is_alive`` is what protects a long run. The age is the grace for a
#: run no alive key was ever written for.
STALE_RUN_S = 900 + int(MAX_PAUSE_S)
DEFAULT_LOGS_LIMIT = 200
MAX_LOGS_LIMIT = 500

__all__ = [
    "STALE_RUN_S",
    "decode_run_cursor",
    "encode_run_cursor",
    "reconcile_run",
    "reconciled",
    "register_run_ops",
    "run_list_fingerprint",
]


async def reconcile_run(run: AgentRun, *, store: Any, now: datetime, live: bool) -> AgentRun:
    """``run`` unchanged, unless its worker died: then it is closed, saved and returned closed."""
    if run.status != AgentRunStatus.RUNNING or live or now - run.updated_at <= timedelta(seconds=STALE_RUN_S):
        return run
    closed = run.with_(status=AgentRunStatus.CANCELLED, stop_reason="orphaned", finished_at=now, updated_at=now)
    await store.save_run(closed)
    return closed


async def reconciled(container: Any, run: AgentRun) -> AgentRun:
    """:func:`reconcile_run` as of now, asking which runs any worker is still executing."""
    if run.status != AgentRunStatus.RUNNING:
        return run
    cancellation = getattr(container, "run_cancellation", None)
    live = cancellation is not None and await cancellation.is_alive(run.user_id.value, run.id.value)
    return await reconcile_run(run, store=container.agent_runs, now=datetime.now(timezone.utc), live=live)


def run_list_fingerprint(
    *, agent: str | None, status: str | None, since: datetime | None, until: datetime | None,
    retry_of: str | None,
) -> dict[str, Any]:
    """The list parameters a cursor is only valid for."""
    return {"agent": agent, "status": status, "since": since.isoformat() if since else None,
            "until": until.isoformat() if until else None, "retry_of": retry_of}


def encode_run_cursor(fingerprint: dict[str, Any], *, created_at: datetime, run_id: str) -> str:
    raw = json.dumps({"q": fingerprint, "t": created_at.isoformat(), "i": run_id},
                     separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_run_cursor(cursor: str, fingerprint: dict[str, Any]) -> tuple[datetime, str]:
    """The ``(created_at, id)`` position a cursor names, refused unless it was made for *these*
    list parameters: resuming a different list at that position would skip or repeat runs."""
    try:
        padded = cursor + "=" * (-len(cursor) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        if not isinstance(data, dict) or data.get("q") != fingerprint:
            raise ValueError("parameters differ")
        if not isinstance(data.get("i"), str) or not data["i"]:
            raise ValueError("malformed")
        at = datetime.fromisoformat(data["t"])
        return at, data["i"]
    except (ValueError, TypeError, KeyError, binascii.Error, UnicodeDecodeError):
        raise ValidationError(
            "not a cursor for this list; start again without one", details={"field": "cursor"},
        ) from None


def register_run_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
) -> None:
    from fastapi import Query

    def store() -> Any:
        found = getattr(container, "agent_runs", None)
        if found is None:
            raise NotFoundError("agent runs are not recorded on this deployment")
        return found

    def run_id_of(value: str) -> AgentRunId:
        try:
            return AgentRunId(value)
        except ValueError:
            raise NotFoundError("run not found", details={"run_id": value}) from None

    async def owned_run(caller: Any, run_id: str) -> Any:
        """The caller's run, or the one 404 that also answers another person's id."""
        if caller.is_service:
            raise NotFoundError("run not found", details={"run_id": run_id})
        run = await store().get_run(run_id_of(run_id), user_id=caller.user_id)
        if run is None:
            raise NotFoundError("run not found", details={"run_id": run_id})
        return run

    async def read_run(caller: Any, run_id: str) -> Any:
        return await reconciled(container, await owned_run(caller, run_id))

    @router.get("/agents/runs/{run_id}/status")
    async def run_status(request: Request, run_id: str, caller: Any = Depends(principal)) -> Any:
        """Just enough to poll: the status and what moved, without the steps."""
        await enforce_rate_limit(request, caller, "read")
        run = await read_run(caller, run_id)
        return JSONResponse(content={
            "id": run.id.value, "status": run.status, "terminal": run.is_terminal,
            "agent_id": run.agent_id, "iterations": run.iterations, "tool_calls": run.tool_calls,
            "plan_steps_total": run.plan_steps_total, "plan_steps_succeeded": run.plan_steps_succeeded,
            "stop_reason": run.stop_reason, "exhausted_budget": run.exhausted_budget,
            "retry_of": run.retry_of, "created_at": run.created_at.isoformat(),
            "updated_at": run.updated_at.isoformat(),
            "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        })

    @router.get("/agents/runs/{run_id}/logs")
    async def run_logs(
        request: Request,
        run_id: str,
        caller: Any = Depends(principal),
        after_seq: int = Query(default=-1, ge=-1, description="Only steps after this seq; -1 for all."),
        limit: int = Query(default=DEFAULT_LOGS_LIMIT, ge=1, le=MAX_LOGS_LIMIT),
    ) -> Any:
        """The run's steps, oldest first. Pass the last ``seq`` back as ``after_seq`` to follow a
        live run; stop when ``terminal`` is true and ``next_after_seq`` is null."""
        await enforce_rate_limit(request, caller, "read")
        run = await read_run(caller, run_id)
        steps = list(await store().list_steps(run.id, user_id=caller.user_id, limit=limit + 1, after_seq=after_seq))
        page, more = steps[:limit], len(steps) > limit
        return JSONResponse(content={
            "run_id": run.id.value, "status": run.status, "terminal": run.is_terminal,
            "logs": [s.as_dict() for s in page],
            "next_after_seq": page[-1].seq if page and more else None,
        })

    @router.post("/agents/runs/{run_id}/cancel", dependencies=idempotent)
    async def cancel_run(request: Request, run_id: str, caller: Any = Depends(principal)) -> Any:
        """Ask a live run to stop. Takes effect at the next step boundary (see the module notes)."""
        await enforce_rate_limit(request, caller, "cancel")
        run = await owned_run(caller, run_id)
        if run.is_terminal:
            raise ConflictError(
                f"this run already finished ({run.status})",
                details={"reason": "already_finished", "status": run.status},
            )
        async def audit(**extra: Any) -> None:
            await audit_agent_action(
                container, request, caller, "run_cancel", resource=f"agent_run:{run.id.value}",
                detail={"run_id": run.id.value, **extra},
            )

        closed = await reconciled(container, run)
        if closed.is_terminal:
            # Its worker died: there is nothing to signal, and it is closed now.
            await audit(orphaned=True)
            return JSONResponse(content={"id": run.id.value, "status": closed.status, "orphaned": True})
        cancellation = getattr(container, "run_cancellation", None)
        if cancellation is None:
            raise ConflictError("runs cannot be cancelled on this deployment", details={"reason": "unavailable"})
        await cancellation.request(caller.user_id.value, run.id.value)
        await audit()
        return JSONResponse(status_code=202, content={
            "id": run.id.value, "status": "cancel_requested", "current_status": run.status,
            "effective": "at the next step boundary",
        })
