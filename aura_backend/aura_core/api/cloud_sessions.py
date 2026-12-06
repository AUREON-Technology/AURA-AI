"""Cloud sessions: the server-side record (``/api/v3/cloud/sessions``), ADR-072 WP-03.

The model is ``domain/cloud_sessions.py``. This module is only the owner-scoped record routes:

    POST   /cloud/sessions                    create (201) -- or return the open one for that repo (200)
    GET    /cloud/sessions                    list the caller's open sessions
    GET    /cloud/sessions/{session_id}       read one, with its text, output and events
    POST   /cloud/sessions/{session_id}/clone     start or retry the clone (202); GET the same path for its state
    POST   /cloud/sessions/{session_id}/archive   free the repository slot, keep the record
    DELETE /cloud/sessions/{session_id}       delete the record

**Not here:** sending a message, following events, stopping a turn, the eligibility gate (Engineer
entitlement, consent, GitHub connected) and the retention purge. Those are separate work packages;
nothing here runs anything.

**Off by default.** While ``AURA_CLOUD_SESSIONS_ENABLED`` is false every route answers 404, the same
as an unknown path. **Owner-scoped:** another person's session id answers exactly as a missing one
(404), and a service key has no cloud sessions.

No ``from __future__ import annotations``, like the other API modules (FastAPI reads the annotations).
"""

import uuid
from typing import Any, Callable

from ..domain.cloud_sessions import CloudSession, CloudSessionPayload, normalize_repo
from ..domain.errors import NotFoundError

__all__ = ["register_cloud_session_ops"]

MAX_LIST = 100


def register_cloud_session_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
    require_cloud: Callable | None = None,
) -> None:
    from pydantic import BaseModel, Field

    class CreateRequest(BaseModel):
        repo: str = Field(min_length=1, max_length=200)
        title: str = Field(default="", max_length=300)

    def store() -> Any:
        found = getattr(container, "cloud_sessions", None)
        if found is None or not container.settings.cloud_sessions.enabled:
            raise NotFoundError("not found")  # off means absent, not forbidden
        return found

    def owner_of(caller: Any) -> str:
        if caller.is_service:
            raise NotFoundError("a service key has no cloud sessions")
        return caller.user_id.value

    async def session_or_404(owner: str, session_id: str) -> CloudSession:
        found = await store().get(owner, session_id)
        if found is None:
            raise NotFoundError("cloud session not found", details={"session_id": session_id})
        return found

    @router.post("/cloud/sessions")
    async def create_cloud_session(request: Request, payload: CreateRequest, caller: Any = Depends(principal)) -> Any:
        """Open a session on ``owner/name``. The caller already has an open one for that repository
        -> that one comes back (200), not a second."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        found = store()
        repo = normalize_repo(payload.repo)
        at = container.clock.now()
        fresh = CloudSession(
            session_id=uuid.uuid4().hex, owner_id=owner, repo=repo, status="running", created_at=at,
            updated_at=at, last_activity_at=at, payload=CloudSessionPayload(title=payload.title.strip()).validated(),
        )
        stored, created = await found.create_or_get(fresh)
        return JSONResponse(status_code=201 if created else 200, content={**stored.as_dict(), "created": created})

    @router.get("/cloud/sessions")
    async def list_cloud_sessions(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        rows = await store().list(owner_of(caller), limit=MAX_LIST)
        return JSONResponse(content={"sessions": [r.as_dict() for r in rows]})

    @router.get("/cloud/sessions/{session_id}")
    async def get_cloud_session(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        found = await session_or_404(owner_of(caller), session_id)
        return JSONResponse(content=found.as_dict(with_payload=True))

    def clones() -> Any:
        found = getattr(container, "cloud_clone", None)
        if found is None:
            raise NotFoundError("cloning is not available on this deployment")
        return found

    @router.post("/cloud/sessions/{session_id}/clone")
    async def start_cloud_clone(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        """Start (or retry) cloning the session's repository. Returns at once: 202 with the clone
        state when a clone was started, 200 when one is already running or done. Poll
        ``GET /cloud/sessions/{id}/clone`` (or the session itself) for progress."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        store()
        if require_cloud is not None:  # opening a workspace is the server sandbox: the same per-request gate
            await require_cloud(caller)
        status, started = await clones().start(owner, session_id)
        return JSONResponse(status_code=202 if started else 200, content={"session_id": session_id, "clone": status.as_dict()})

    @router.get("/cloud/sessions/{session_id}/clone")
    async def get_cloud_clone(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        store()
        status = await clones().status(owner, session_id)
        return JSONResponse(content={"session_id": session_id, "clone": status.as_dict() if status else None})

    @router.post("/cloud/sessions/{session_id}/archive")
    async def archive_cloud_session(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        found = store()
        archived = await found.archive(owner, session_id, container.clock.now())
        if archived is None:
            raise NotFoundError("cloud session not found", details={"session_id": session_id})
        return JSONResponse(content=archived.as_dict())

    @router.delete("/cloud/sessions/{session_id}")
    async def delete_cloud_session(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        if not await store().delete(owner, session_id):
            raise NotFoundError("cloud session not found", details={"session_id": session_id})
        return JSONResponse(content={"deleted": True, "session_id": session_id})
