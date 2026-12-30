"""Remote control: a phone linked to a signed-in desktop IDE (``/api/v3/remote/*``).

The contract is ``docs/superpowers/specs/2026-12-05-ide-backend-api-contract.md``; the model is
``domain/remote.py``. In one paragraph: the **phone** makes a short key, the **desktop** redeems it,
and the pair becomes a *link*. The IDE publishes what only it can see (projects, a code session, its
events, the files it changed); the phone reads that, sends messages and stop requests back, and
approves held calls the way it always has -- ``GET /approvals`` and ``POST /chat`` with
``approval_ids`` -- so approval keeps its one-time, bound-to-the-call guarantees. Nothing here lets a
phone run anything: a link grants no power over the computer.

    PHONE   POST   /remote/pair/keys                       GET /remote/pair/keys/{pairing_id}
            GET    /remote/desktops                         DELETE /remote/desktops/{link_id}
            POST   /remote/desktops/{link_id}/reconnect
            GET    /remote/projects                         GET /remote/projects/{link_id}/{project_id}/sessions
            GET    /remote/sessions                         GET /remote/sessions/{id}/events
            GET    /remote/sessions/{id}/files              GET /remote/sessions/{id}/files/content
            POST   /remote/sessions/{id}/commands
    DESKTOP POST   /remote/pair/accept                      GET /remote/phones      DELETE /remote/phones/{link_id}
            PUT    /remote/links/{link_id}/projects/{project_id}
            PUT    /remote/links/{link_id}/sessions/{session_id}
            POST   /remote/links/{link_id}/sessions/{session_id}/events
            GET    /remote/links/{link_id}/sessions/{session_id}/commands
    EITHER  PATCH  /remote/links/{link_id}                  POST /remote/links/{link_id}/heartbeat

**Both sides are the same account.** Every statement takes the caller's user id; another person's id
answers exactly as a missing one (404), and a service key is refused. A key redeemed under another
account is "invalid", never "someone else's".

No ``from __future__ import annotations``, like the other API modules (FastAPI reads the annotations).
"""

import asyncio
import json
import re
import uuid
from datetime import timedelta
from typing import Any, Callable

from ..domain.engineer_output import is_secret_path
from ..domain.errors import AuthorizationError, ConflictError, NotFoundError, RateLimitedError, ValidationError
from ..domain.identifiers import UserId
from ..domain.notifications import NotificationKind
from ..domain.remote import (
    COMMAND_KINDS, EVENT_KINDS, KEY_TTL_S, LINK_IDLE, MAX_CONTENT_CHARS, MAX_DIFF_CHARS, MAX_TEXT_CHARS,
    SESSION_STATUSES, STEP_STATE_BLOCK, STEP_STATUSES, DeviceLink, FileChange, PairingKey, RemoteProject, RemoteSession, clip,
    format_key, generate_key, normalize_key, valid_client_id,
)
from ..domain.remote import KEY_ALPHABET  # noqa: E402  (re-exported)
from ..observability.logging import get_logger

#: A ``step`` event's id: the chat stream's step ids (``vision``, ``s1``, a uuid) fit it.
_STEP_ID = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")

logger = get_logger("api.v3.remote_control")

__all__ = ["register_remote_ops", "normalize_key", "KEY_ALPHABET"]

KEYS_PER_HOUR = 10
FAILED_ACCEPTS = 5
FAILED_ACCEPT_WINDOW = timedelta(minutes=10)
MAX_LINKS_PER_USER = 10
MAX_EVENTS_PER_CALL = 50
MAX_BLOCKS_PER_EVENT = 20
MAX_BLOCK_BYTES = 16 * 1024
#: The IDE's writes count as a heartbeat, but are only persisted this often.
TOUCH_EVERY_S = 15
MAX_WAIT_S = 25
_POLL_STEP_S = 0.5


class LinkIdleError(ConflictError):
    kind = "link_idle"


class DesktopOfflineError(ConflictError):
    kind = "desktop_offline"


class RemoteControlDisabledError(ConflictError):
    """That computer's "allow control from my phone and the web" switch is off, or could not be read."""

    kind = "remote_control_disabled"


def register_remote_ops(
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
    from fastapi import HTTPException, Query
    from pydantic import BaseModel, Field

    class AcceptRequest(BaseModel):
        key: str = Field(min_length=1, max_length=32)
        device_name: str = Field(min_length=1, max_length=100)
        platform: str | None = Field(default=None, max_length=32)
        daemon_device_id: str | None = Field(default=None, max_length=128)
        idle_timeout_minutes: int | None = Field(default=None, ge=1, le=1440)

    class CreateKeyRequest(BaseModel):
        phone_name: str | None = Field(default=None, max_length=100)

    class PatchLinkRequest(BaseModel):
        idle_timeout_minutes: int | None = Field(default=None, ge=1, le=1440)

    class HeartbeatRequest(BaseModel):
        side: str = Field(pattern="^(desktop|phone)$")

    class ProjectRequest(BaseModel):
        name: str = Field(min_length=1, max_length=200)
        file_count: int | None = Field(default=None, ge=0)
        branch: str | None = Field(default=None, max_length=200)

    class SessionRequest(BaseModel):
        project_id: str = Field(min_length=1, max_length=64)
        title: str = Field(default="", max_length=300)
        status: str = Field(default="running", max_length=32)

    class EventIn(BaseModel):
        kind: str = Field(max_length=32)
        role: str | None = Field(default=None, max_length=16)
        text: str = Field(default="", max_length=MAX_TEXT_CHARS * 4)
        blocks: list[dict[str, Any]] = Field(default_factory=list, max_length=MAX_BLOCKS_PER_EVENT * 4)
        file: dict[str, Any] | None = None
        #: ``step`` events only: which step this is (a later event with the same id updates it) and
        #: its status. Both optional, so an IDE that sends neither keeps working.
        step_id: str | None = Field(default=None, max_length=64)
        status: str | None = Field(default=None, max_length=16)

    class EventsRequest(BaseModel):
        events: list[EventIn] = Field(min_length=1, max_length=MAX_EVENTS_PER_CALL)

    class CommandRequest(BaseModel):
        kind: str = Field(max_length=16)
        text: str = Field(default="", max_length=MAX_TEXT_CHARS * 4)

    # -- helpers -------------------------------------------------------------------------

    def store() -> Any:
        found = getattr(container, "remote_control", None)
        if found is None:
            raise NotFoundError("remote control is not available on this deployment")
        return found

    def owner_of(caller: Any) -> str:
        if caller.is_service:
            raise NotFoundError("a service key has no linked devices")
        return caller.user_id.value

    def now() -> Any:
        return container.clock.now()

    def iso(value: Any) -> str | None:
        return value.isoformat() if value is not None else None

    async def link_or_404(owner: str, link_id: str) -> DeviceLink:
        found = await store().get_link(owner, link_id)
        if found is None:
            raise NotFoundError("link not found", details={"link_id": link_id})
        return found

    async def session_or_404(owner: str, session_id: str) -> RemoteSession:
        found = await store().get_session(owner, session_id)
        if found is None:
            raise NotFoundError("session not found", details={"session_id": session_id})
        return found

    async def daemon_session(link: DeviceLink) -> Any:
        """That computer's live daemon session (its own when the IDE gave its daemon id, else the
        account's most recent one), or ``None``."""
        registry = getattr(container, "host_agent_registry", None)
        if registry is None:
            return None
        try:
            uid = UserId(link.owner_id)
            return await registry.resolve(uid, link.daemon_device_id) if link.daemon_device_id else await registry.resolve(uid)
        except Exception:  # noqa: BLE001 -- "unknown" must read as "not connected", never as a 500
            return None

    async def remote_control_of(session: Any) -> bool | None:
        """The daemon's own "allow control from my phone and the web" switch: ``None`` when it can't be read."""
        try:
            result = await session.call("list_roots", {}, timeout_s=3.0)
        except Exception:  # noqa: BLE001 -- an older daemon, or one that went away mid-call
            return None
        if not isinstance(result, dict):
            return None
        value = result.get("remote_control", False)
        # Only a real boolean counts: "yes" or 1 is a switch we can't read, so it fails closed.
        return value if isinstance(value, bool) else None

    async def link_view(link: DeviceLink, *, probe_daemon: bool = True) -> dict[str, Any]:
        at = now()
        session = await daemon_session(link)
        remote_control = await remote_control_of(session) if session is not None and probe_daemon else None
        return {
            "link_id": link.link_id,
            "device_name": link.device_name,
            "platform": link.platform,
            "linked_at": iso(link.created_at),
            "online": session is not None or link.desktop_alive(at),
            "daemon_connected": session is not None,
            "remote_control": remote_control,
            "last_active_at": iso(link.last_active_at()),
            "status": link.status(at),
            "idle_timeout_minutes": link.idle_timeout_minutes,
        }

    async def desktop_is_online(link: DeviceLink) -> bool:
        return link.desktop_alive(now()) or await daemon_session(link) is not None

    async def touch(link: DeviceLink, *, side: str, force: bool = False) -> DeviceLink:
        """Record that ``side`` was just seen. The desktop's writes are frequent, so they are
        persisted at most every ``TOUCH_EVERY_S``."""
        at = now()
        field = "desktop_seen_at" if side == "desktop" else "phone_seen_at"
        last = getattr(link, field)
        if not force and last is not None and (at - last).total_seconds() < TOUCH_EVERY_S:
            return link
        from dataclasses import replace

        updated = replace(link, **{field: at})
        await store().save_link(updated)
        return updated

    async def note_computer(caller: Any, link: DeviceLink) -> None:
        """Tell the device registry that the desktop app making this call is ``link``'s computer.
        The device id is a signed claim of its own token, so nothing in the request names it. Only
        a label for the person's list of computers: a failure is never the caller's problem."""
        noter = getattr(container, "device_link_noter", None)
        device_id = getattr(caller, "device_id", None)
        if noter is None or not device_id or getattr(caller, "origin", None) != "desktop":
            return
        try:
            # The registry's Redis client is synchronous.
            await asyncio.to_thread(noter, owner_of(caller), device_id, link.link_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning("could not note a computer's remote-control link", extra={"error": type(exc).__name__})

    async def require_phone_active(link: DeviceLink) -> None:
        if link.status(now()) == LINK_IDLE:
            raise LinkIdleError("this link went idle; reconnect it to continue", details={"link_id": link.link_id})

    def project_view(p: RemoteProject, link: DeviceLink, session_count: int, last_activity: Any, online: bool) -> dict[str, Any]:
        return {
            "project_id": p.project_id, "link_id": p.link_id, "desktop_name": link.device_name, "name": p.name,
            "file_count": p.file_count, "branch": p.branch, "session_count": session_count,
            "last_activity_at": iso(last_activity), "online": online,
        }

    async def session_view(s: RemoteSession) -> dict[str, Any]:
        stats = await store().session_stats(s.owner_id, s.session_id)
        return {
            "session_id": s.session_id, "link_id": s.link_id, "project_id": s.project_id, "title": s.title,
            "status": s.status, "created_at": iso(s.created_at), "updated_at": iso(s.updated_at),
            "last_seq": stats["last_seq"], "files_changed": stats["files_changed"],
            "added": stats["added"], "removed": stats["removed"],
        }

    # -- phone: pairing keys -------------------------------------------------------------

    @router.post("/remote/pair/keys", status_code=201)
    async def create_key(request: Request, payload: CreateKeyRequest | None = None, caller: Any = Depends(principal)) -> Any:
        """Make a pairing key: twelve characters shown ``XXXX-XXXX-XXXX``, ten minutes, single use. Cancels the
        account's older pending key. Ten a hour."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        at = now()
        if await store().keys_created_since(owner, at - timedelta(hours=1)) >= KEYS_PER_HOUR:
            raise RateLimitedError("too many pairing keys; try again later", retry_after=600)
        key = PairingKey(
            pairing_id=uuid.uuid4().hex, owner_id=owner, key=generate_key(), created_at=at,
            expires_at=at + timedelta(seconds=KEY_TTL_S), phone_name=(payload.phone_name if payload else None),
        )
        await store().create_key(key)
        return JSONResponse(status_code=201, content={
            "pairing_id": key.pairing_id, "key": format_key(key.key), "expires_in": KEY_TTL_S,
            "expires_at": key.expires_at.isoformat(),
        })

    @router.get("/remote/pair/keys/{pairing_id}")
    async def poll_key(request: Request, pairing_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        key = await store().get_key(owner, pairing_id)
        if key is None:
            raise NotFoundError("pairing key not found", details={"pairing_id": pairing_id})
        state = key.state(now())
        desktop = None
        if state == "linked" and key.link_id:
            link = await store().get_link(owner, key.link_id)
            if link is not None:
                desktop = {"link_id": link.link_id, "device_name": link.device_name, "platform": link.platform}
            else:
                state = "expired"  # linked, then revoked before the phone looked
        return JSONResponse(content={"status": state, "desktop": desktop})

    # -- desktop: redeem -----------------------------------------------------------------

    @router.post("/remote/pair/accept")
    async def accept_key(request: Request, payload: AcceptRequest, caller: Any = Depends(principal)) -> Any:
        """Redeem a phone's key. A wrong, expired, used or foreign key is one answer (400) that never
        says which; five wrong ones in ten minutes is a 429. The same phone and computer pairing again
        get the link they already have, so one computer is never listed twice."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        at = now()
        if await store().failed_accepts_since(owner, at - FAILED_ACCEPT_WINDOW) >= FAILED_ACCEPTS:
            raise RateLimitedError("too many wrong keys; try again in a few minutes", retry_after=600)
        normalized = normalize_key(payload.key)
        link = None
        if normalized is not None:
            link = await store().link_with_key(owner, normalized, DeviceLink(
                link_id=uuid.uuid4().hex, owner_id=owner, device_name=payload.device_name.strip() or "Desktop",
                platform=payload.platform, created_at=at, daemon_device_id=payload.daemon_device_id,
                desktop_seen_at=at, idle_timeout_minutes=payload.idle_timeout_minutes,
            ), at, max_links=MAX_LINKS_PER_USER)
        if link is None:
            await store().note_failed_accept(owner, at)
            raise HTTPException(status_code=400, detail="Key is invalid, expired, or already used.")
        await note_computer(caller, link)
        return JSONResponse(content={"link_id": link.link_id, "phone_name": link.phone_name})

    # -- links ---------------------------------------------------------------------------

    @router.get("/remote/desktops")
    async def list_desktops(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        links = await store().list_links(owner_of(caller))
        return JSONResponse(content={"desktops": list(await asyncio.gather(*(link_view(l) for l in links)))})

    @router.delete("/remote/desktops/{link_id}")
    async def revoke_desktop(request: Request, link_id: str, caller: Any = Depends(principal)) -> Any:
        """Revoke a link: it, and everything the IDE published under it, is gone. Idempotent."""
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content={"removed": await store().delete_link(owner_of(caller), link_id) or True})

    @router.post("/remote/desktops/{link_id}/reconnect")
    async def reconnect_desktop(request: Request, link_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        link = await link_or_404(owner_of(caller), link_id)
        link = await touch(link, side="phone", force=True)
        return JSONResponse(content={"status": link.status(now())})

    @router.get("/remote/phones")
    async def list_phones(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        at = now()
        links = await store().list_links(owner_of(caller))
        return JSONResponse(content={"phones": [
            {"link_id": l.link_id, "phone_name": l.phone_name, "linked_at": iso(l.created_at),
             "last_seen_at": iso(l.phone_seen_at), "status": l.status(at),
             "idle_timeout_minutes": l.idle_timeout_minutes}
            for l in links
        ]})

    @router.delete("/remote/phones/{link_id}")
    async def unlink_phone(request: Request, link_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content={"removed": await store().delete_link(owner_of(caller), link_id) or True})

    @router.patch("/remote/links/{link_id}")
    async def patch_link(request: Request, link_id: str, payload: PatchLinkRequest, caller: Any = Depends(principal)) -> Any:
        """Set how long the phone may stay silent before the link goes idle (``null`` = never)."""
        await enforce_rate_limit(request, caller, "read")
        from dataclasses import replace

        link = await link_or_404(owner_of(caller), link_id)
        link = replace(link, idle_timeout_minutes=payload.idle_timeout_minutes)
        await store().save_link(link)
        return JSONResponse(content=await link_view(link))

    @router.post("/remote/links/{link_id}/heartbeat")
    async def heartbeat(request: Request, link_id: str, payload: HeartbeatRequest, caller: Any = Depends(principal)) -> Any:
        """``desktop`` from the open IDE every 30 s; ``phone`` while the Engineer tab is in the
        foreground. A phone heartbeat does not revive an idle link (``reconnect`` does)."""
        await enforce_rate_limit(request, caller, "read")
        link = await link_or_404(owner_of(caller), link_id)
        if payload.side == "phone" and link.status(now()) == LINK_IDLE:
            return JSONResponse(content={"status": LINK_IDLE, "idle_timeout_minutes": link.idle_timeout_minutes})
        if payload.side == "desktop":
            await note_computer(caller, link)
        link = await touch(link, side=payload.side)
        return JSONResponse(content={"status": link.status(now()), "idle_timeout_minutes": link.idle_timeout_minutes})

    # -- IDE: publish projects and sessions ----------------------------------------------

    @router.put("/remote/links/{link_id}/projects/{project_id}")
    async def put_project(
        request: Request, link_id: str, project_id: str, payload: ProjectRequest, caller: Any = Depends(principal),
    ) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        valid_client_id(project_id, "project_id")
        link = await link_or_404(owner, link_id)
        project = RemoteProject(
            owner_id=owner, link_id=link_id, project_id=project_id, name=payload.name.strip(),
            updated_at=now(), file_count=payload.file_count, branch=payload.branch,
        )
        await store().upsert_project(project)
        await touch(link, side="desktop")
        return JSONResponse(content=project_view(project, link, 0, project.updated_at, True))

    @router.put("/remote/links/{link_id}/sessions/{session_id}")
    async def put_session(
        request: Request, link_id: str, session_id: str, payload: SessionRequest, caller: Any = Depends(principal),
    ) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        valid_client_id(session_id, "session_id")
        valid_client_id(payload.project_id, "project_id")
        if payload.status not in SESSION_STATUSES:
            raise ValidationError(f"status must be one of {', '.join(SESSION_STATUSES)}", details={"field": "status"})
        link = await link_or_404(owner, link_id)
        existing = await store().get_session(owner, session_id)
        if existing is not None and existing.link_id != link_id:
            raise NotFoundError("session not found", details={"session_id": session_id})
        at = now()
        stored = await store().upsert_session(RemoteSession(
            owner_id=owner, link_id=link_id, session_id=session_id, project_id=payload.project_id,
            title=payload.title.strip(), status=payload.status, created_at=at, updated_at=at,
        ))
        await touch(link, side="desktop")
        return JSONResponse(content=await session_view(stored))

    # -- phone: read projects and sessions -----------------------------------------------

    @router.get("/remote/projects")
    async def list_projects(request: Request, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        links = {l.link_id: l for l in await store().list_links(owner)}
        sessions = await store().list_sessions(owner, limit=500)
        counts: dict[tuple[str, str], int] = {}
        latest: dict[tuple[str, str], Any] = {}
        for s in sessions:
            key = (s.link_id, s.project_id)
            counts[key] = counts.get(key, 0) + 1
            latest[key] = max(latest.get(key, s.updated_at), s.updated_at)
        online = {lid: await desktop_is_online(l) for lid, l in links.items()}
        out = []
        for p in await store().list_projects(owner):
            link = links.get(p.link_id)
            if link is None:
                continue
            key = (p.link_id, p.project_id)
            out.append(project_view(p, link, counts.get(key, 0), max(latest.get(key, p.updated_at), p.updated_at), online[p.link_id]))
        out.sort(key=lambda v: v["last_activity_at"] or "", reverse=True)
        return JSONResponse(content={"projects": out})

    @router.get("/remote/projects/{link_id}/{project_id}/sessions")
    async def project_sessions(request: Request, link_id: str, project_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        await link_or_404(owner, link_id)
        rows = await store().list_sessions(owner, link_id=link_id, project_id=project_id, limit=100)
        return JSONResponse(content={"sessions": [await session_view(s) for s in rows]})

    @router.get("/remote/sessions")
    async def list_sessions(
        request: Request, caller: Any = Depends(principal),
        link_id: str | None = Query(default=None, max_length=100),
        project_id: str | None = Query(default=None, max_length=64),
        status: str | None = Query(default=None, max_length=32),
    ) -> Any:
        await enforce_rate_limit(request, caller, "read")
        if status is not None and status not in SESSION_STATUSES:
            raise ValidationError(f"status must be one of {', '.join(SESSION_STATUSES)}", details={"field": "status"})
        rows = await store().list_sessions(owner_of(caller), link_id=link_id, project_id=project_id, status=status, limit=100)
        return JSONResponse(content={"sessions": [await session_view(s) for s in rows]})

    @router.get("/remote/sessions/{session_id}")
    async def get_session(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        return JSONResponse(content=await session_view(await session_or_404(owner_of(caller), session_id)))

    # -- IDE: events ---------------------------------------------------------------------

    def clean_event(raw: Any) -> tuple[dict[str, Any], FileChange | None]:
        if raw.kind not in EVENT_KINDS:
            raise ValidationError(f"kind must be one of {', '.join(EVENT_KINDS)}", details={"field": "events.kind"})
        if raw.role not in (None, "user", "assistant"):
            raise ValidationError("role must be user or assistant", details={"field": "events.role"})
        text, _ = clip(raw.text, MAX_TEXT_CHARS)
        blocks = []
        for block in raw.blocks[:MAX_BLOCKS_PER_EVENT]:
            encoded = json.dumps(block, default=str)
            if len(encoded) > MAX_BLOCK_BYTES:
                block = {"type": str(block.get("type") or "output"), "truncated": True,
                         "text": encoded[: MAX_BLOCK_BYTES // 2]}
            blocks.append(block)
        if raw.kind == "step":
            # The state replaces any blocks the IDE sent with the step: a step has no output of its own.
            blocks = []
            if raw.status is not None and raw.status not in STEP_STATUSES:
                raise ValidationError(f"status must be one of {', '.join(STEP_STATUSES)}", details={"field": "events.status"})
            if raw.step_id is not None and not _STEP_ID.fullmatch(raw.step_id):
                raise ValidationError("step_id must be 1-64 letters, digits, '.', '_', ':' or '-'", details={"field": "events.step_id"})
            if raw.step_id is not None or raw.status is not None:
                blocks.append({"type": STEP_STATE_BLOCK, "step_id": raw.step_id, "status": raw.status})
        file_change: FileChange | None = None
        file_ref = None
        if raw.kind == "file_change":
            f = raw.file or {}
            path = str(f.get("path") or "").strip()
            if not path or len(path) > 1024:
                raise ValidationError("file_change needs a file.path of at most 1024 characters", details={"field": "events.file.path"})
            diff, diff_cut = clip(f.get("diff"), MAX_DIFF_CHARS)
            content, content_cut = clip(f.get("content"), MAX_CONTENT_CHARS) if f.get("content") is not None else (None, False)
            added, removed = int(f.get("added") or 0), int(f.get("removed") or 0)
            if added < 0 or removed < 0:
                raise ValidationError("added and removed must not be negative", details={"field": "events.file"})
            file_change = FileChange(path=path, added=added, removed=removed, diff=diff, changed_at=now(),
                                     content=content, truncated=diff_cut or content_cut)
            file_ref = {"path": path, "added": added, "removed": removed}
        return {"kind": raw.kind, "role": raw.role, "text": text, "blocks": blocks, "file": file_ref}, file_change

    @router.post("/remote/links/{link_id}/sessions/{session_id}/events")
    async def post_events(
        request: Request, link_id: str, session_id: str, payload: EventsRequest, caller: Any = Depends(principal),
    ) -> Any:
        """The IDE appends its session's events (messages, steps, output, file changes, status). An
        assistant message also raises a ``chat_reply`` notification and push, subject to the person's
        settings."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        link = await link_or_404(owner, link_id)
        session = await session_or_404(owner, session_id)
        if session.link_id != link_id:
            raise NotFoundError("session not found", details={"session_id": session_id})
        cleaned = [clean_event(e) for e in payload.events]
        at = now()
        for _, change in cleaned:
            if change is not None:
                await store().save_file(owner, session_id, change)
        last_seq = await store().append_events(owner, session_id, [c[0] for c in cleaned], at)
        new_status = next((e["text"] for e, _ in reversed(cleaned) if e["kind"] == "status" and e["text"] in SESSION_STATUSES), None)
        from dataclasses import replace

        await store().upsert_session(replace(session, updated_at=at, status=new_status or session.status))
        await touch(link, side="desktop")
        if any(e["kind"] == "message" and e["role"] == "assistant" for e, _ in cleaned):
            await _announce_reply(owner, link_id, session_id, last_seq)
        if new_status in ("done", "failed") and session.status != new_status:
            await _announce_end(owner, link_id, session_id, new_status)
        return JSONResponse(content={"last_seq": last_seq})

    async def _announce_reply(owner: str, link_id: str, session_id: str, seq: int) -> None:
        """Inbox row and push for an assistant reply. Both honour the person's settings and neither can
        fail the request (the producers never raise)."""
        inbox = getattr(container, "inbox", None)
        if inbox is not None:
            await inbox.notify(
                owner, NotificationKind.CHAT_REPLY, {"session_id": session_id, "link_id": link_id},
                dedupe_key=f"reply:{session_id}:{seq}",
            )
        notifier = getattr(container, "push_notifier", None)
        if notifier is not None and hasattr(notifier, "notify_chat_reply"):
            await notifier.notify_chat_reply(owner, session_id=session_id, link_id=link_id)

    async def _announce_end(owner: str, link_id: str, session_id: str, status: str) -> None:
        kind = NotificationKind.SESSION_FINISHED if status == "done" else NotificationKind.SESSION_FAILED
        inbox = getattr(container, "inbox", None)
        if inbox is not None:
            await inbox.notify(owner, kind, {"session_id": session_id, "link_id": link_id},
                               dedupe_key=f"session:{session_id}:{status}")
        notifier = getattr(container, "push_notifier", None)
        if notifier is not None and hasattr(notifier, "notify_session_event"):
            await notifier.notify_session_event(owner, kind=kind, session_id=session_id, link_id=link_id)

    async def long_poll(fetch: Callable, wait_s: int) -> Any:
        """``fetch()`` now; if empty and ``wait_s`` > 0, again every half second until it has rows or
        the time is up. The wait is capped, so a held request cannot outlive a proxy's patience."""
        rows = await fetch()
        deadline = min(max(wait_s, 0), MAX_WAIT_S)
        waited = 0.0
        while not rows and waited < deadline:
            await asyncio.sleep(_POLL_STEP_S)
            waited += _POLL_STEP_S
            rows = await fetch()
        return rows

    @router.get("/remote/sessions/{session_id}/events")
    async def list_events(
        request: Request, session_id: str, caller: Any = Depends(principal),
        after: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=200),
        wait_s: int = Query(default=0, ge=0, le=MAX_WAIT_S),
    ) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        await session_or_404(owner, session_id)
        rows = await long_poll(lambda: store().list_events(owner, session_id, after=after, limit=limit), wait_s)
        stats = await store().session_stats(owner, session_id)
        return JSONResponse(content={"events": [e.as_dict() for e in rows], "last_seq": stats["last_seq"]})

    # -- phone: files and diffs ----------------------------------------------------------

    @router.get("/remote/sessions/{session_id}/files")
    async def list_files(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        await session_or_404(owner, session_id)
        files = await store().list_files(owner, session_id)
        return JSONResponse(content={"files": [
            {"path": f.path, "added": f.added, "removed": f.removed, "changed_at": iso(f.changed_at)} for f in files
        ]})

    @router.get("/remote/sessions/{session_id}/files/content")
    async def file_content(
        request: Request, session_id: str, caller: Any = Depends(principal),
        path: str = Query(min_length=1, max_length=1024),
    ) -> Any:
        """A file the IDE reported, with its diff and (when the IDE sent it) its content."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        await session_or_404(owner, session_id)
        found = await store().get_file(owner, session_id, path)
        if found is None:
            raise NotFoundError("file not found in this session", details={"path": path})
        if is_secret_path(found.path):
            raise AuthorizationError("this file is not shown", details={"reason": "secret_file"})
        return JSONResponse(content={
            "path": found.path, "added": found.added, "removed": found.removed, "diff": found.diff,
            "content": found.content, "truncated": found.truncated,
        })

    # -- phone -> IDE: commands ----------------------------------------------------------

    @router.post("/remote/sessions/{session_id}/commands", status_code=201)
    async def send_command(
        request: Request, session_id: str, payload: CommandRequest, caller: Any = Depends(principal),
    ) -> Any:
        """The phone's message or stop request, queued for the IDE. Refused when the link is idle, the
        desktop is offline, or (for a message) that computer's Remote Control switch is not on. Approving
        is not a command: use ``/approvals`` and ``POST /chat``."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        if payload.kind not in COMMAND_KINDS:
            raise ValidationError(f"kind must be one of {', '.join(COMMAND_KINDS)}", details={"field": "kind"})
        text, _ = clip(payload.text.strip(), MAX_TEXT_CHARS)
        if payload.kind == "message" and not text:
            raise ValidationError("a message command needs text", details={"field": "text"})
        session = await session_or_404(owner, session_id)
        link = await link_or_404(owner, session.link_id)
        await require_phone_active(link)
        if not await desktop_is_online(link):
            raise DesktopOfflineError("the desktop is not online", details={"link_id": link.link_id})
        if payload.kind == "message":
            # A message makes that computer act, so it needs the computer's own Remote Control switch
            # on. Fail closed: a switch that is off, or that can't be read, refuses it. A stop only ends
            # work and is always allowed.
            session_live = await daemon_session(link)
            if session_live is None or await remote_control_of(session_live) is not True:
                raise RemoteControlDisabledError(
                    "remote control is off on that computer", details={"link_id": link.link_id},
                )
        await touch(link, side="phone", force=True)
        command = await store().add_command(owner, session_id, uuid.uuid4().hex, payload.kind, text, now())
        return JSONResponse(status_code=201, content={"command_id": command.command_id, "seq": command.seq})

    @router.get("/remote/links/{link_id}/sessions/{session_id}/commands")
    async def list_commands(
        request: Request, link_id: str, session_id: str, caller: Any = Depends(principal),
        after: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100),
        wait_s: int = Query(default=0, ge=0, le=MAX_WAIT_S),
    ) -> Any:
        """The IDE reads what the phone sent; it advances ``after`` and acknowledges nothing."""
        await enforce_rate_limit(request, caller, "read")
        owner = owner_of(caller)
        link = await link_or_404(owner, link_id)
        session = await session_or_404(owner, session_id)
        if session.link_id != link_id:
            raise NotFoundError("session not found", details={"session_id": session_id})
        await touch(link, side="desktop")
        rows = await long_poll(lambda: store().list_commands(owner, session_id, after=after, limit=limit), wait_s)
        return JSONResponse(content={"commands": [c.as_dict() for c in rows]})
