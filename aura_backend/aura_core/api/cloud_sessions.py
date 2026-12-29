"""Cloud sessions: the server-side record (``/api/v3/cloud/sessions``), ADR-072 WP-03.

The model is ``domain/cloud_sessions.py``. This module is only the owner-scoped record routes:

    POST   /cloud/sessions                    create (201) -- or return the open one for that repo (200)
    GET    /cloud/sessions                    list the caller's open sessions
    GET    /cloud/sessions/{session_id}       read one, with its conversation (``events``: a ``message`` or
                                              ``reply`` each, ``domain/cloud_transcript.py``) and the ``run``
                                              that is going on now (``{run_id, status}`` or null)
    POST   /cloud/sessions/{session_id}/clone     start or retry the clone (202); GET the same path for its state
    POST   /cloud/sessions/{session_id}/archive   free the repository slot, keep the record
    DELETE /cloud/sessions/{session_id}       delete the record, with its chat and turn logs (WP-07)
    GET    /cloud/sessions/{session_id}/approvals                       the session's held calls as phone cards (KAN-336)
    POST   /cloud/sessions/{session_id}/approvals/{approval_id}/reject  refuse one; 409 if already decided

**Approving a cloud session's held call is ``POST /chat``** with ``session_id`` and ``approval_ids``, exactly
as for every other session (see ``api/approvals.py``): the approval is released by resuming the turn that
held it, so the call runs in the same request and stays bound to the call the person was shown. These two
routes give the phone what it needs around that: the cards (pending, approved, rejected, expired,
superseded) and a refusal scoped to this session.

and, for the operator (Super Admin; ``register_cloud_retention_admin``):

    GET    /admin/cloud-retention             when the 30-day purge last ran, and its mode
    POST   /admin/cloud-retention/run         run one pass now (can only ever be *more* cautious than
                                              the settings: ``dry_run`` defaults to true)

**Not here:** sending a message, following events, stopping a turn, the eligibility gate (Engineer
entitlement, consent, GitHub connected). Those are separate work packages;
nothing here runs anything.

**Off by default.** While ``AURA_CLOUD_SESSIONS_ENABLED`` is false every route answers 404, the same
as an unknown path. **Owner-scoped:** another person's session id answers exactly as a missing one
(404), and a service key has no cloud sessions.

No ``from __future__ import annotations``, like the other API modules (FastAPI reads the annotations).
"""

import logging
import uuid
from typing import Any, Callable

from ..domain.cloud_sessions import CloudSession, CloudSessionPayload, normalize_repo, turn_log_session_key
from ..domain.approvals import ApprovalStatus
from ..domain.errors import ConfirmationInvalidError, ConflictError, NotFoundError
from ..domain.identifiers import UserId

__all__ = ["register_cloud_session_ops", "register_cloud_retention_admin"]

logger = logging.getLogger(__name__)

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

    def observe(event: str, owner: str, session_id: str) -> None:
        """Log + count the record event (WP-11). Never raises; ids only, no repository or title."""
        telemetry = getattr(container, "cloud_telemetry", None)
        if telemetry is not None:
            telemetry.session_event(event, session_id=session_id, owner_id=owner)

    def owner_of(caller: Any) -> str:
        if caller.is_service:
            raise NotFoundError("a service key has no cloud sessions")
        return caller.user_id.value

    async def session_or_404(owner: str, session_id: str) -> CloudSession:
        found = await store().get(owner, session_id)
        if found is None:
            raise NotFoundError("cloud session not found", details={"session_id": session_id})
        return found

    async def current_run(owner: str, session_id: str) -> dict[str, Any] | None:
        """The turn running on this session, so a device that opens it can follow it from the start and
        stop it. ``None`` when nothing runs, or when it cannot be read (the session is still shown)."""
        runner, log = getattr(container, "turn_runner", None), getattr(container, "turn_run_log", None)
        if runner is None or log is None:
            return None
        try:
            run_id = await log.session_holder(turn_log_session_key(owner, session_id))
            meta = await runner.reconcile(owner, run_id) if run_id else None
        except Exception:  # noqa: BLE001 -- the conversation must open even while the run log is away
            logger.warning("could not read a cloud session's running turn", exc_info=True)
            return None
        return {"run_id": meta.run_id, "status": meta.status} if meta and meta.status == "running" else None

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
        observe("created" if created else "reused", owner, stored.session_id)
        return JSONResponse(status_code=201 if created else 200, content={**stored.as_dict(), "created": created})

    @router.get("/cloud/sessions")
    async def list_cloud_sessions(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        rows = await store().list(owner_of(caller), limit=MAX_LIST)
        return JSONResponse(content={"sessions": [r.as_dict() for r in rows]})

    @router.get("/cloud/sessions/{session_id}")
    async def get_cloud_session(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        await session_or_404(owner, session_id)
        # The run first, then the record: closing a run whose worker died writes its reply.
        run = await current_run(owner, session_id)
        found = await session_or_404(owner, session_id)
        return JSONResponse(content={**found.as_dict(with_payload=True), "run": run})

    def approval_ledger() -> Any:
        found = getattr(container, "approval_ledger", None)
        if found is None:
            raise NotFoundError("approvals are not recorded on this deployment")
        return found

    async def no_longer_waiting(owner: str, session_id: str) -> None:
        """The held turn was refused, so nothing waits any more: without this the session would read
        "needs your approval" until its next message. Ends the hold (which moves the status) when this
        deployment keeps holds. Never raises: the refusal itself already stands."""
        try:
            holds = getattr(container, "approval_holds", None)
            if holds is not None and await holds.cancel(owner, session_id):
                return
            found = await store().get(owner, session_id)
            if found is not None and found.status == "waiting_approval":
                await store().update(owner, session_id, at=container.clock.now(), status="stopped")
        except Exception:  # noqa: BLE001 -- bookkeeping, see above
            logger.warning("could not move a cloud session's status after a refusal", exc_info=True)

    @router.get("/cloud/sessions/{session_id}/approvals")
    async def list_cloud_session_approvals(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        """The session's held calls, newest first, one card each. ``state`` is the approval's status
        (``pending``, ``approved``, ``rejected``, ``expired``, ``superseded``); a card that is no longer
        ``pending`` was decided -- on this phone or another device -- and ``decided_via`` says where."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        await session_or_404(owner, session_id)
        now = container.clock.now()
        rows = [r for r in await approval_ledger().list(UserId(owner), now=now, limit=200) if r.session_id == session_id]
        cards = []
        for row in rows:
            card = row.as_dict(now)
            cards.append({**card, "state": card["status"], "decided": card["status"] not in ("pending", "expired")})
        return JSONResponse(content={"session_id": session_id, "approvals": cards})

    @router.post("/cloud/sessions/{session_id}/approvals/{approval_id}/reject", dependencies=idempotent)
    async def reject_cloud_session_approval(
        request: Request, session_id: str, approval_id: str, caller: Any = Depends(principal),
    ) -> Any:
        """Refuse a held call of this session. Discards the whole held turn (``api/approvals.py``).
        404 for another person's session or an approval that belongs to a different session; 409
        (``not_pending``) when it was already decided or has expired."""
        await enforce_rate_limit(request, caller, "write")
        owner = owner_of(caller)
        await session_or_404(owner, session_id)
        ledger, who = approval_ledger(), UserId(owner)
        row = await ledger.get(who, approval_id)
        if row is None or row.session_id != session_id:
            raise NotFoundError("approval not found", details={"approval_id": approval_id})
        effective = row.effective_status(container.clock.now())
        if effective is not ApprovalStatus.PENDING:
            raise ConflictError(
                f"this approval is {effective.value}", details={"reason": "not_pending", "status": effective.value},
            )
        confirmations = getattr(container, "tool_confirmations", None)
        if confirmations is None:
            raise ConflictError("approvals cannot be refused on this deployment", details={"reason": "unavailable"})
        try:
            await confirmations.reject(approval_id, user_id=owner, session_id=session_id)
        except ConfirmationInvalidError:
            raise ConflictError(
                "this approval is no longer pending", details={"reason": "no_longer_pending"},
            ) from None
        await no_longer_waiting(owner, session_id)
        after = await ledger.get(who, approval_id)
        return JSONResponse(content=(after or row).as_dict(container.clock.now()))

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
        observe("archived", owner, session_id)
        return JSONResponse(content=archived.as_dict())

    @router.delete("/cloud/sessions/{session_id}")
    async def delete_cloud_session(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        """Delete the session with its chat and turn logs. ``deleted`` is true only when the record is
        gone; if the logs or chat could not be removed the record stays and the answer is 503, so
        the person can retry (nothing is reported deleted that is not). ``workspace`` says what
        became of the checkout: ``removed``, ``kept`` (another session of theirs still uses the
        repository), ``none``, ``skipped`` or ``failed`` (the vendor refused; it is retried
        automatically and the session is already gone)."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        store()  # off means absent
        result = await container.cloud_retention.delete_session(owner, session_id)
        if result is None:
            raise NotFoundError("cloud session not found", details={"session_id": session_id})
        if not result["deleted"]:
            return JSONResponse(status_code=503, content={
                "deleted": False, "session_id": session_id, "error": result.get("error", "delete_incomplete")})
        observe("deleted", owner, session_id)
        return JSONResponse(content={"deleted": True, "session_id": session_id, "workspace": result["workspace"]})


def register_cloud_retention_admin(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable, Depends: Any,
    JSONResponse: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict

    class RunRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        #: Only ``true`` is ever honoured as a *request*; ``false`` means "as the settings say".
        dry_run: bool = True

    @router.get("/admin/cloud-retention")
    async def cloud_retention_status(caller: Any = Depends(principal)) -> Any:
        require_super_admin(caller)
        return JSONResponse(content=container.cloud_retention.status())

    @router.post("/admin/cloud-retention/run")
    async def cloud_retention_run(payload: RunRequest, caller: Any = Depends(principal)) -> Any:
        require_super_admin(caller)
        summary = await container.cloud_retention.run_once(force_dry_run=payload.dry_run)
        return JSONResponse(content=summary)
