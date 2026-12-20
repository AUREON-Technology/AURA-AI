"""The operator's view of Engineer activity (ENG-A01): ``GET /api/v3/admin/engineer/activity``.

Before this, an operator could not see Engineer runs, workspace states or connected daemons
without logs or SQL. This route answers "is the Engineer working, and for how many people?"
and nothing more:

* **Runs** in a recent window: totals by status and by tool, and the newest rows -- who, which
  tool, how it ended, when. Never the goal, the command output, the diff or a file path: those
  are the user's work, and the store's operator read (``EngineerRunOperatorReads``) does not even
  load them.
* **Server workspaces** (ADR-013): how many are hot, warm or cold, and each one's repository,
  state, provider and last use. Never the host path or the container id.
* **Desktop daemons:** how many people and computers are connected to *this* worker. Counts
  only, and labelled as this worker's, because other workers' sessions are not visible here.

Admin, not Super Admin: it changes nothing. Every view writes an audit event anyway, because it
shows other people's activity.
"""

# No `from __future__ import annotations`: FastAPI resolves handler annotations at decoration time.
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from ..observability.logging import get_logger

__all__ = ["REASON_NO_OPERATOR_READ", "REASON_STORE_UNAVAILABLE", "register_engineer_activity_ops"]

logger = get_logger("api.admin_engineer")

#: How many of the newest runs the totals count; the page lists at most this many.
_MAX_ROWS = 500

#: Stable reason codes for "the run history could not be read" (UX-025, WP-UX-12). The console maps
#: a code to its own localized sentence; the English ``reason`` stays beside it as a fallback for
#: one release so an older console keeps working. Add a code, never rename one.
REASON_NO_OPERATOR_READ = "no_operator_read"
REASON_STORE_UNAVAILABLE = "store_unavailable"
_REASON_TEXT = {
    REASON_NO_OPERATOR_READ: "this deployment's run store has no operator read",
    REASON_STORE_UNAVAILABLE: "the run store is unavailable",
}


def register_engineer_activity_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    require_admin: Callable,
    audit_admin: Callable,
    Depends: Any,
    JSONResponse: Any,
    Query: Any,
    Request: Any,
) -> None:
    @router.get("/admin/engineer/activity")
    async def engineer_activity(
        request: Request,
        caller=Depends(principal),
        hours: int = Query(default=24, ge=1, le=24 * 30),
        limit: int = Query(default=100, ge=1, le=_MAX_ROWS),
    ) -> JSONResponse:
        require_admin(caller)
        now = datetime.now(timezone.utc)
        since = now - timedelta(hours=hours)
        body = {
            "generated_at": now.isoformat(),
            "window_hours": hours,
            "runs": await _runs(container, since=since, limit=limit),
            "workspaces": await _workspaces(container),
            "daemons": await _daemons(container),
        }
        await audit_admin(
            request, caller, "admin.engineer.activity_viewed", "engineer", "ok",
            detail={"window_hours": hours},
        )
        return JSONResponse(content=body, headers={"Cache-Control": "no-store"})


def _no_runs(code: str) -> dict[str, Any]:
    return {"available": False, "reason_code": code, "reason": _REASON_TEXT[code], "total": 0, "truncated": False, "people": 0,
            "by_status": {}, "by_tool": {}, "recent": []}


async def _runs(container: Any, *, since: datetime, limit: int) -> dict[str, Any]:
    store = getattr(container, "engineer_runs", None)
    read = getattr(store, "list_recent_across_users", None)
    if read is None:
        return _no_runs(REASON_NO_OPERATOR_READ)
    try:
        # One row past the cap tells whether the window holds more than the totals count.
        rows = list(await read(since=since, limit=_MAX_ROWS + 1))
    except Exception:  # noqa: BLE001 -- the page says what it could not read; it does not 500
        logger.warning("engineer activity: run store unavailable", exc_info=True)
        return _no_runs(REASON_STORE_UNAVAILABLE)
    truncated = len(rows) > _MAX_ROWS
    rows = rows[:_MAX_ROWS]
    return {
        "available": True,
        "reason_code": None,
        "reason": None,
        "total": len(rows),
        "truncated": truncated,
        "people": len({r.user_id.value for r in rows}),
        "by_status": dict(Counter(r.status for r in rows)),
        "by_tool": dict(Counter(r.tool for r in rows).most_common(12)),
        "recent": [
            {
                "id": r.id.value,
                "user_id": r.user_id.value,
                "persona": r.persona,
                "tool": r.tool,
                "status": r.status,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows[:limit]
        ],
    }


async def _workspaces(container: Any) -> dict[str, Any]:
    sandbox = getattr(getattr(container, "settings", None), "sandbox", None)
    enabled = bool(getattr(sandbox, "enabled", False))
    listing = getattr(getattr(container, "workspaces", None), "list_all", None)
    unavailable = {"enabled": enabled, "available": False, "by_status": {}, "items": []}
    if listing is None:
        return unavailable
    try:
        items = list(await listing())
    except Exception:  # noqa: BLE001
        logger.warning("engineer activity: workspace store unavailable", exc_info=True)
        return unavailable
    return {
        "enabled": enabled,
        "available": True,
        "by_status": dict(Counter(w.status for w in items)),
        "items": [
            {
                "id": w.id.value,
                "user_id": w.user_id.value,
                "repo": w.repo,
                "status": w.status,
                "provider": w.provider,
                "last_active_at": w.last_active_at.isoformat(),
            }
            for w in items[:_MAX_ROWS]
        ],
    }


async def _daemons(container: Any) -> dict[str, Any]:
    counts = getattr(getattr(container, "host_agent_registry", None), "local_counts", None)
    if counts is None:
        return {"available": False, "scope": "this_worker", "people": 0, "computers": 0}
    people, computers = await counts()
    return {"available": True, "scope": "this_worker", "people": people, "computers": computers}
