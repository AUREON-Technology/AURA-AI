"""Files attached to one chat and kept in its context (ADR-082).

``/api/v3/chats/{session_id}/files``: attach (multipart), list, see what was read, remove, and copy
one to Knowledge.
``session_id`` is the chat's key, the same one ``/chat`` and ``/chat/stream`` take, so a file
attached here reaches every later turn of that chat (:func:`turn_chat_files`).

Only the text the reader gets out of a file is kept (ADR-080): the same reader the Library and the
Engineer's project attachments use (``tasks/file_reading.FileReading``, with OCR for images). The text
counts against the plan's storage like a Knowledge document. Any file can be attached (ADR-095): one
the reader got no text from is kept by its name and details when the app says it can show that
(``any_type=true``), and refused with the reason for an app that cannot.

No ``from __future__ import annotations``, like the other API modules: FastAPI reads the route
signatures, and ``Request`` here is a parameter of the registering function, not a module name.
"""


import re
import uuid
from dataclasses import replace
from typing import Any, Callable

from ..domain.caller_context import CallerContext, safe_context_source
from ..domain.chat_files import (
    STATE_FAILED, STATE_READING, STATE_READY, ChatFile, ChatFileLimit, chars_for_tokens, file_card, fit_chat_files,
)
from ..domain.errors import (
    AuthorizationError, FeatureDisabledError, NotFoundError, PayloadTooLargeError, ValidationError,
)
from ..domain.identifiers import SessionId
from ..domain.plans import PlanLimitError
from ..domain.tenancy import WorkspaceKind
from ..domain.tenancy import can as can_in_workspace
from ..observability.logging import get_logger
from ..tasks.file_reading import Ticket

logger = get_logger("api.chat_files")

__all__ = ["register_chat_file_ops", "turn_chat_files", "release_chat_files", "chat_files_capability"]

_FREE_PLAN = "free"
#: Characters of a file's text ``GET /chats/{id}/files/{file_id}`` returns at a time.
TEXT_PAGE_CHARS = 50_000


def chat_files_capability(settings: Any, *, reads_media: bool = False) -> dict[str, Any]:
    """What ``GET /capabilities`` says about chat files: whether the app should offer them, and
    the limits it can word before an upload is refused."""
    cfg = settings.chat_files
    return {
        "enabled": bool(cfg.enabled),
        "max_file_bytes": int(cfg.max_file_bytes),
        "max_files": int(cfg.max_files),
        "max_files_free": int(cfg.max_files_free),
        "keeps_image_descriptions": bool(cfg.keep_image_descriptions),
        # ADR-095: every type is accepted from an app that sends ``any_type=true``.
        "any_type": True,
        # ADR-096: recordings, film, photos from an iPhone and older Office files are read too.
        "reads_media": bool(reads_media),
    }


async def settle_chat_file(container: Any, file: ChatFile, *, wait_s: float = 0.0) -> ChatFile:
    """Collect ``file`` if it has been read by now (ADR-096); otherwise it comes back as it is, with
    how far its reading has got. Anyone may call it at any time: the store lets one caller finish a
    file, so its storage and its listening time are counted once."""
    if file.state != STATE_READING:
        return file
    ticket = Ticket.of(file.details)
    plans = getattr(container, "plans", None)
    reading = container.file_reading
    read = None
    if ticket is not None:
        looked = await reading.look(file.name, file.details, ticket, wait_s=wait_s)
        if looked.state == "reading":
            return replace(file, details={**file.details, **looked.progress})
        read = looked.read
    details = {k: v for k, v in file.details.items() if not k.startswith(("_", "progress_"))}
    if read is None:
        done = replace(file, state=STATE_FAILED, details=details)
    else:
        done = replace(file, kind=read.kind, status=read.status, text=(read.text or "").replace("\x00", ""),
                       notes=tuple(read.notes), state=STATE_READY, details=dict(read.details))
        if done.storage_workspace and plans is not None and done.stored_bytes:
            try:
                await plans.admit_storage(done.storage_workspace, done.stored_bytes)
            except PlanLimitError:
                done = replace(file, state=STATE_FAILED, details={**details, "reason": "storage"})
    finished = await container.chat_files.finish_reading(done)
    if finished is None:
        # Removed, or finished by another worker in between: give back what this one counted.
        if done.storage_workspace and plans is not None and done.stored_bytes:
            await plans.free_storage(done.storage_workspace, done.stored_bytes)
        return await container.chat_files.get(file.owner_id, file.session_id, file.id) or done
    if ticket is not None:
        await reading.close(file.owner_id, ticket, read)
    return finished


async def _chat_files_now(container: Any, owner: str, session: str) -> list[ChatFile]:
    """The chat's files, with any that have been read by now collected."""
    files = await container.chat_files.list_for_session(owner, session)
    return [await settle_chat_file(container, f) if f.state == STATE_READING else f for f in files]


async def turn_chat_files(
    container: Any, caller: Any, session_id: SessionId | None, message: str,
) -> tuple[tuple[CallerContext, ...], tuple[dict[str, Any], ...], int]:
    """The chat's files fitted into this turn's room: ``(entries, report, room in tokens)``.

    Empty when the feature is off, the turn has no chat, the caller is a service key, or the chat
    has no files. A store that cannot be read costs the turn its files, never the turn itself.
    """
    cfg = container.settings.chat_files
    store = getattr(container, "chat_files", None)
    if not cfg.enabled or store is None or session_id is None or caller.is_service:
        return (), (), 0
    try:
        files = await _chat_files_now(container, caller.user_id.value, session_id.value)
    except Exception:  # noqa: BLE001 -- the turn still answers, without the files
        logger.warning("could not read this chat's files; answering without them", exc_info=True)
        return (), (), 0
    if not files:
        return (), (), 0
    fitted = fit_chat_files(files, query=message, budget_chars=chars_for_tokens(cfg.prompt_tokens))
    entries = tuple(
        CallerContext.of(id=entry_id, text=text, source=safe_context_source(source))
        for entry_id, source, text in fitted.entries
    )
    report = tuple(r.as_dict() for r in fitted.reports)
    return entries, report, int(cfg.prompt_tokens)


async def release_chat_files(container: Any, owner_id: str, session_id: str) -> int:
    """Delete every file of a chat and give its storage back (the chat was deleted). How many."""
    store = getattr(container, "chat_files", None)
    if store is None:
        return 0
    removed = await store.delete_for_session(owner_id, session_id)
    for file in removed:
        await _stop_reading(container, file)
    plans = getattr(container, "plans", None)
    if plans is not None:
        for file in removed:
            if file.storage_workspace:
                try:
                    await plans.free_storage(file.storage_workspace, file.stored_bytes)
                except Exception:  # noqa: BLE001 -- the text is gone; a meter off by a file is not
                    logger.warning("chat file deleted but its storage could not be given back", exc_info=True)
    return len(removed)


async def _stop_reading(container: Any, file: ChatFile) -> None:
    """A file was removed: what the service holds of it goes too."""
    ticket = Ticket.of(file.details) if file.state == STATE_READING else None
    if ticket is not None:
        await container.file_reading.close(file.owner_id, ticket, None)


def _stored_details(file: ChatFile) -> dict[str, Any]:
    """What the Library shows beside the copy: the same block an upload there gets."""
    from .knowledge import library_file

    return library_file(file.name, file.bytes, file.status, file.details)


def register_chat_file_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
    notify_plan_limit: Callable,
) -> None:
    from fastapi import File, Query, UploadFile

    from ..tasks.intake import AttachmentRead
    from .uploads import daily_listening_s, read_upload

    settings = container.settings
    plans = getattr(container, "plans", None)

    def store() -> Any:
        if not settings.chat_files.enabled or getattr(container, "chat_files", None) is None:
            raise FeatureDisabledError("chat files are not turned on on this deployment", feature="chat_files")
        return container.chat_files

    def chat_key(caller: Any, session_id: str) -> str:
        if caller.is_service:
            raise ValidationError("a service key has no chats")
        try:
            return SessionId(session_id).value
        except ValueError as exc:
            raise ValidationError("session_id is not a valid identifier",
                                  details={"field": "session_id"}) from exc

    async def file_limit(caller: Any) -> tuple[int, str, str | None]:
        """``(files a chat may hold, plan id, metered workspace)`` -- ``max_files_free`` on the
        Free plan, ``max_files`` on any other plan and where no plan applies."""
        cfg = settings.chat_files
        if plans is None:
            return cfg.max_files, "unmetered", None
        workspace = await plans.metered_workspace(caller)
        if workspace is None:
            return cfg.max_files, "unmetered", None
        try:
            plan, _ = await plans.entitlement(workspace)
        except Exception:  # noqa: BLE001 -- a plan lookup that fails is not "unlimited"
            logger.warning("chat files: plan lookup failed; using the Free limit", exc_info=True)
            return cfg.max_files_free, "unknown", workspace
        allowed = cfg.max_files_free if plan.id == _FREE_PLAN else cfg.max_files
        return allowed, plan.id, workspace

    async def listing(owner: str, key: str) -> dict[str, Any]:
        store()
        files = await _chat_files_now(container, owner, key)
        budget = chars_for_tokens(settings.chat_files.prompt_tokens)
        fitted = fit_chat_files(files, query="", budget_chars=budget)
        modes = {r.id: r.mode for r in fitted.reports}
        return {
            "files": [f.view(mode=modes.get(f.id)) for f in files],
            "room": {"used_share": round(fitted.used_share, 3), "budget_chars": budget},
        }

    @router.post("/chats/{session_id}/files", status_code=201, dependencies=idempotent)
    async def attach_chat_file(
        session_id: str, request: Request, file: UploadFile = File(...), caller: Any = Depends(principal),
        any_type: bool = Query(default=False, description="Keep a file that cannot be read by its name and details."),
    ) -> Any:
        """Attach a file to a chat (ADR-082): ``201`` with ``{file, files, room}``. The text is
        read now and offered to every later turn of the chat. With ``any_type=true`` a file with no
        text AURA can read is kept too, by its name and details (``status: unreadable``,
        ``details.reason``); without it that is ``422 chat_file_unreadable``. ``413`` past the size
        limit, and a file that takes long to read comes back with ``state: reading``: list the files
        again until it is ``ready`` or ``failed`` (ADR-096). ``402 plan_limit`` with ``limit: chat_files`` when the chat is full or
        ``limit: storage`` when the plan's storage is."""
        files = store()
        key = chat_key(caller, session_id)
        await enforce_rate_limit(request, caller, "ingest")
        limit = settings.chat_files.max_file_bytes
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > limit + 64 * 1024:
            raise PayloadTooLargeError("the file is larger than the upload limit",
                                       details={"limit_bytes": limit, "reason": "chat_file_too_large"})
        allowed, plan_id, workspace = await file_limit(caller)
        held = await files.list_for_session(caller.user_id.value, key)
        if len(held) >= allowed:
            raise PlanLimitError(
                f"this chat already has {allowed} files; remove one to attach another",
                limit="chat_files", plan=plan_id, used=len(held), allowed=allowed,
            )
        data = await read_upload(file, limit, reason="chat_file_too_large")
        name = re.sub(r"[\\/\x00-\x1f]", "_", (file.filename or "file").rsplit("/", 1)[-1])[:200] or "file"
        ticket, failed, details = None, False, {}
        if any_type:
            begun = await container.file_reading.begin(
                name, data, owner=caller.user_id.value, daily_listen_s=await daily_listening_s(container, caller))
            read, ticket, failed, details = begun.read, begun.ticket, begun.failed, dict(begun.details)
        else:
            # An older app cannot show a file that is still being read: what it gets, it gets now.
            read = await container.file_reading.read(name, data)
        if read is None:
            read = AttachmentRead(kind=str(details.get("type") or "binary"), status="unreadable")
        else:
            details = dict(read.details)
        # Postgres text cannot hold NUL; a reader that let one through must not fail the upload.
        text = (read.text or "").replace("\x00", "")
        if not text.strip() and not any_type:
            raise ValidationError(
                "no text could be read from this file",
                details={"reason": "chat_file_unreadable", "kind": read.kind, "notes": list(read.notes),
                         "file": dict(read.details)},
            )
        record = ChatFile(
            id=str(uuid.uuid4()), owner_id=caller.user_id.value, session_id=key, name=name,
            kind=read.kind, bytes=len(data), status=read.status, text=text, notes=tuple(read.notes),
            storage_workspace=workspace, details=details,
            state=STATE_READING if ticket else STATE_FAILED if failed else STATE_READY,
        )
        if workspace is not None and plans is not None:
            try:
                await plans.admit_storage(workspace, record.stored_bytes)
            except PlanLimitError as exc:
                await _stop_reading(container, record)
                await notify_plan_limit(caller, exc)
                raise
        try:
            stored = await files.add(record, limit=allowed)
        except ChatFileLimit as exc:
            await _stop_reading(container, record)
            if workspace is not None and plans is not None:
                await plans.free_storage(workspace, record.stored_bytes)
            raise PlanLimitError(
                f"this chat already has {exc.allowed} files; remove one to attach another",
                limit="chat_files", plan=plan_id, used=exc.allowed, allowed=exc.allowed,
            ) from None
        except BaseException:
            await _stop_reading(container, record)
            if workspace is not None and plans is not None:
                await plans.free_storage(workspace, record.stored_bytes)
            raise
        if ticket is not None:
            async def settle(wait_s: float) -> bool:
                now = await files.get(stored.owner_id, key, stored.id)
                return now is None or (await settle_chat_file(container, now, wait_s=wait_s)).state != STATE_READING

            container.file_reading.follow(settle)
        body = await listing(caller.user_id.value, key)
        mine = next((f for f in body["files"] if f["id"] == stored.id), stored.view())
        return JSONResponse(status_code=201, content={"file": mine, **body, "max_files": allowed})

    @router.get("/chats/{session_id}/files")
    async def list_chat_files(session_id: str, request: Request, caller: Any = Depends(principal)) -> Any:
        """The chat's files, oldest first, each with how it would reach a turn right now
        (``mode``: ``whole``, ``parts`` or ``left_out``), and how full the room for files is."""
        store()
        key = chat_key(caller, session_id)
        await enforce_rate_limit(request, caller, "read")
        allowed, _, _ = await file_limit(caller)
        return JSONResponse(content={**await listing(caller.user_id.value, key), "max_files": allowed})

    @router.get("/chats/{session_id}/files/{file_id}")
    async def read_chat_file(
        session_id: str, file_id: str, request: Request, caller: Any = Depends(principal),
        offset: int = Query(default=0, ge=0, le=1_000_000_000, description="Character to start from."),
    ) -> Any:
        """What AURA read from one file of the chat, so the person can check it before trusting an
        answer (ADR-095): ``{file, text, offset, next_offset}``, ``next_offset`` being ``null`` at the
        end. ``404`` for a file this chat does not have."""
        files = store()
        key = chat_key(caller, session_id)
        await enforce_rate_limit(request, caller, "read")
        found = await files.get(caller.user_id.value, key, file_id)
        if found is None:
            raise NotFoundError("file not found", details={"file_id": file_id})
        found = await settle_chat_file(container, found)
        end = offset + TEXT_PAGE_CHARS
        return JSONResponse(content={
            "file": found.view(), "text": found.text[offset:end], "offset": offset,
            "next_offset": end if end < found.chars else None,
        })

    @router.delete("/chats/{session_id}/files/{file_id}")
    async def remove_chat_file(
        session_id: str, file_id: str, request: Request, caller: Any = Depends(principal),
    ) -> Any:
        """Remove one file from the chat; its text is deleted and its storage given back. A copy
        saved to Knowledge stays there. ``404`` for a file this chat does not have."""
        files = store()
        key = chat_key(caller, session_id)
        await enforce_rate_limit(request, caller, "write")
        removed = await files.delete(caller.user_id.value, key, file_id)
        if removed is None:
            raise NotFoundError("file not found", details={"file_id": file_id})
        await _stop_reading(container, removed)
        if removed.storage_workspace and plans is not None:
            await plans.free_storage(removed.storage_workspace, removed.stored_bytes)
        return JSONResponse(content={"removed": True, **await listing(caller.user_id.value, key)})

    @router.post("/chats/{session_id}/files/{file_id}/knowledge", dependencies=idempotent)
    async def save_chat_file_to_knowledge(
        session_id: str, file_id: str, request: Request, caller: Any = Depends(principal),
    ) -> Any:
        """Also save the file's text to Knowledge, so every chat can use it (decision 2: off by
        default, per file). Counted against the plan's storage like any Knowledge upload. Saving
        it again is a no-op that returns the same document."""
        files = store()
        key = chat_key(caller, session_id)
        await enforce_rate_limit(request, caller, "ingest")
        found = await files.get(caller.user_id.value, key, file_id)
        if found is None:
            raise NotFoundError("file not found", details={"file_id": file_id})
        if found.knowledge_document_id:
            return JSONResponse(content={"file": found.view(), "document_id": found.knowledge_document_id})
        if not found.text.strip():
            raise ValidationError("there is no text in this file to save",
                                  details={"reason": "chat_file_unreadable", "about": file_card(found)})
        workspace = caller.workspace
        if workspace is not None:
            if workspace.kind is WorkspaceKind.TEAM and not can_in_workspace(workspace.role, "manage_knowledge"):
                raise AuthorizationError("only a workspace owner or admin can change its knowledge")
        metered = await plans.metered_workspace(caller) if plans is not None else None
        nbytes = found.stored_bytes
        if metered is not None:
            try:
                await plans.admit_storage(metered, nbytes)
            except PlanLimitError as exc:
                await notify_plan_limit(caller, exc)
                raise
        result = None
        try:
            result = await container.knowledge.ingest(
                content=found.text, title=found.name, owner_id=caller.knowledge_owner,
                metadata={"from_chat_file": True, "file": _stored_details(found)},
            )
        finally:
            if metered is not None and (result is None or not getattr(result, "created", False)):
                await plans.free_storage(metered, nbytes)
        document_id = result.document.id.value if result.document is not None else None
        if container.cag is not None and result.document is not None:
            await container.cag.on_document_changed(result.document.id, owner_id=caller.knowledge_owner)
        updated = await files.set_knowledge_document(caller.user_id.value, key, file_id, document_id)
        return JSONResponse(content={"file": (updated or found).view(), "document_id": document_id})
