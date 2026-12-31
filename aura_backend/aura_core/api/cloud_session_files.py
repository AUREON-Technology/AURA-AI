"""A cloud session's changed files, their diffs and content, and Undo (ADR-072 decision 5, WP-08).

    GET  /cloud/sessions/{session_id}/files                 the files the session changed
    GET  /cloud/sessions/{session_id}/files/content?path=   one file's diff and content
    POST /cloud/sessions/{session_id}/files/undo            {"path": ...}  put one file back

**The ADR-006/011 exception, exactly as ADR-072 words it.** "No route reads or writes a user's files"
was about a user's own computer. A cloud session's workspace is the platform's own sandbox holding a
checkout the person put there, so these routes may read it -- and only like this:

* **Owner-scoped.** Another person's session id answers 404, the same as a missing one; a service key
  has no cloud sessions.
* **Changed files only.** The set is what git reports as changed in the session's checkout. A path that
  is not in it is 404, never a read: there is no general file browsing and no path is joined onto a
  directory and opened.
* **Secret paths refused** (``domain/workspace_changes.py``): listed and marked, never shown, never
  restored. Size caps everywhere; a cut is reported.
* **Reading never starts a workspace.** For an asleep one (released, checkpointed) the answer is the list
  as the last message left it (``domain/saved_changes.py``), with ``saved.at`` and ``saved.kept_until``. A
  session from before that was kept answers ``workspace.state = "asleep"`` and no files; the client can
  start it with the existing ``POST /engineering/workspaces/{id}/start``. No hours accrue for a look.
* **Undo is a tool call, not a file-write route.** It runs ``undo_file_change`` through the same
  ``ToolRegistry.execute`` every turn uses -- capability check, policy, the audit row written before the
  call -- and is recorded in run history with who asked. It is user-initiated, confined to the session's
  own workspace and to files the session changed, and never crosses a push (ADR-014): that is why it is
  allowed while a turn's context is quarantined. A write route that bypassed the registry would be the
  thing the ADR forbids.
* **Cloud only.** A desktop session is not a cloud session record, so its id is a 404 here; its files
  live behind ``/remote/sessions/{id}/files`` and nothing here reaches a paired computer.

Off with the rest of the cloud routes: while ``AURA_CLOUD_SESSIONS_ENABLED`` is false every one of
these answers 404. No ``from __future__ import annotations`` (FastAPI reads the annotations).
"""

import asyncio
import re
import uuid
from typing import Any, Callable

from ..domain.engineering import EngineerRun, EngineerRunStatus, WorkspaceStatus
from ..domain.errors import (
    AuthorizationError, CloudRefusedError, ConflictError, DependencyUnavailableError, NotFoundError,
    ToolExecutionError, ValidationError,
)
from ..domain.identifiers import EngineerRunId, ToolCallId
from ..domain.messages import ToolCall
from ..domain.saved_changes import SavedChanges
from ..domain.workspace_changes import is_secret_workspace_path, normalize_changed_path
from ..ports.runtime import ToolContext

__all__ = ["register_cloud_session_file_ops", "UNDO_TOOL"]

UNDO_TOOL = "undo_file_change"
#: How long an awake workspace may take before the saved list is shown instead.
LIVE_WAIT_S = 8.0
_REFUSED = re.compile(r"undo_refused:(\w+):")
#: Undo's refusals and the status each answers with. 403 is for what the person may never do here.
_UNDO_STATUS = {"secret_file": 403, "already_pushed": 409, "not_changed": 409, "invalid_path": 422,
                "no_checkout": 409, "checkout_failed": 502, "not_undone": 502}


def register_cloud_session_file_ops(
    router: Any,
    container: Any,
    *,
    principal: Callable,
    idempotent: list,
    Depends: Any,
    JSONResponse: Any,
    enforce_rate_limit: Callable,
    Request: Any,
    Query: Any,
    engineer_granted: Callable,
    require_cloud: Callable,
    capabilities_for: Callable,
) -> None:
    from pydantic import BaseModel, Field

    class UndoRequest(BaseModel):
        path: str = Field(min_length=1, max_length=1024)

    def sessions() -> Any:
        found = getattr(container, "cloud_sessions", None)
        if found is None or not container.settings.cloud_sessions.enabled:
            raise NotFoundError("not found")  # off means absent, not forbidden
        return found

    async def own_session(caller: Any, session_id: str) -> Any:
        if caller.is_service:
            raise NotFoundError("a service key has no cloud sessions")
        found = await sessions().get(caller.user_id.value, session_id)
        if found is None:
            raise NotFoundError("cloud session not found", details={"session_id": session_id})
        return found

    async def eligible(caller: Any) -> None:
        # The same two checks every other sandbox route makes: the Engineer (role or plan), then the
        # whole cloud rule. A person who lost either stops reaching the workspace at once.
        if not await engineer_granted(caller):
            raise AuthorizationError("the Engineer is not available to this account")
        await require_cloud(caller)

    def manager() -> Any:
        found = getattr(container, "workspace_manager", None)
        if found is None:
            raise CloudRefusedError("cloud_unavailable", "Cloud sessions are not available right now.")
        return found

    def view_of(session: Any, state: str, workspace: Any) -> dict[str, Any]:
        return {
            "session_id": session.session_id, "repo": session.repo,
            "workspace": {"state": state, "id": workspace.id.value if workspace is not None else None},
        }

    async def open_if_awake(caller: Any, session: Any) -> tuple[str, Any, Any]:
        """``(state, workspace_record, opened)``. Only a running workspace is opened; nothing here
        starts one."""
        found = await manager().get(caller.user_id, session.repo)
        if found is None:
            return "no_workspace", None, None
        if found.status != WorkspaceStatus.HOT:
            return "asleep", found, None
        return "ready", found, await manager().open(caller.user_id, session.repo)

    def saved_of(session: Any, state: str) -> SavedChanges | None:
        """The list as the last message left it, while its workspace is kept. Not for a session whose
        workspace is gone: what it changed is gone too."""
        saved = SavedChanges.from_mapping(session.payload.changes) if state != "no_workspace" else None
        return saved if saved is not None and saved.is_kept(container.clock.now()) else None

    def when(saved: SavedChanges) -> dict[str, str]:
        return {"at": saved.at.isoformat(), "kept_until": saved.kept_until.isoformat()}

    async def sooner(read: Callable, saved: SavedChanges | None) -> Any:
        """What the workspace says now, or ``None`` where the saved list is to be shown: a workspace that is
        still starting, or busy, takes longer than a person waits for a page."""
        if saved is None:
            return await read()
        try:
            return await asyncio.wait_for(read(), LIVE_WAIT_S)
        except NotFoundError:
            raise
        except Exception:  # noqa: BLE001 -- not ready, busy or just gone: the saved list is still true
            return None

    @router.get("/cloud/sessions/{session_id}/files")
    async def list_changed_files(request: Request, session_id: str, caller: Any = Depends(principal)) -> Any:
        """The files this session changed: path, status, line counts, how far each change has travelled
        (``uncommitted`` | ``committed`` | ``pushed``) and whether Undo can take it back. Capped; ``truncated``
        and ``omitted`` say so. ``workspace.state`` is ``ready``, ``asleep`` or ``no_workspace``. ``saved``
        is there when the list is the one kept from the last message and not read just now."""
        await enforce_rate_limit(request, caller, "read")
        session = await own_session(caller, session_id)
        await eligible(caller)
        state, record, opened = await open_if_awake(caller, session)
        body = view_of(session, state, record)
        saved = saved_of(session, state)
        if opened is None and saved is None:
            return JSONResponse(content={**body, "files": [], "truncated": False, "omitted": 0, "pushed": None})
        from ..tools.workspace_changes import list_changes, locate_checkout

        async def now() -> tuple[str, Any]:
            runner = manager().runner
            checkout = await locate_checkout(runner, opened.handle, session.repo)
            return checkout, await list_changes(runner, opened.handle, checkout)

        try:
            live = await sooner(now, saved) if opened is not None else None
        except NotFoundError:
            # Awake but nothing cloned yet: honest and empty, not an error.
            return JSONResponse(content={**body, "files": [], "truncated": False, "omitted": 0, "pushed": None,
                                         "checkout": None})
        if live is None:
            return JSONResponse(content={
                **body, "files": saved.rows(), "truncated": saved.truncated, "omitted": saved.omitted,
                "pushed": saved.pushed, "checkout": saved.checkout, "saved": when(saved),
            })
        checkout, found = live
        return JSONResponse(content={
            **body, "files": [f.as_dict() for f in found.files], "truncated": found.truncated,
            "omitted": found.omitted, "pushed": found.pushed, "checkout": checkout,
        })

    @router.get("/cloud/sessions/{session_id}/files/content")
    async def changed_file_content(
        request: Request, session_id: str, caller: Any = Depends(principal),
        path: str = Query(min_length=1, max_length=1024),
    ) -> Any:
        """One changed file: its unified ``diff`` and full ``content``, each size-capped. ``withheld`` says
        why there is none (``binary``, ``symlink``, ``too_large``, ``deleted``). 403 for a secret path, 404
        for a file the session did not change."""
        await enforce_rate_limit(request, caller, "read")
        session = await own_session(caller, session_id)
        clean = normalize_changed_path(path)
        if is_secret_workspace_path(clean):
            raise AuthorizationError("this file is not shown", details={"reason": "secret_file"})
        await eligible(caller)
        state, record, opened = await open_if_awake(caller, session)
        saved = saved_of(session, state)
        if opened is None and saved is None:
            return JSONResponse(content={**view_of(session, state, record), "file": None})
        from ..tools.workspace_changes import list_changes, locate_checkout, view_file

        async def now() -> Any:
            runner = manager().runner
            checkout = await locate_checkout(runner, opened.handle, session.repo)
            changes = await list_changes(runner, opened.handle, checkout)
            return await view_file(runner, opened.handle, changes, clean)

        shown = await sooner(now, saved) if opened is not None else None
        if shown is None:
            row = saved.find(clean)
            if row is None:
                raise NotFoundError("this file was not changed in the session", details={"path": clean})
            return JSONResponse(content={**view_of(session, state, record), "saved": when(saved), "file": {
                "path": clean, "status": row.get("status"), "state": row.get("state"), "added": row.get("added"),
                "removed": row.get("removed"), "diff": row.get("diff"),
                # The whole file is not kept, only what changed in it.
                "content": None, "truncated": False, "withheld": row.get("withheld"),
                "undoable": bool(row.get("undoable")),
            }})
        return JSONResponse(content={**view_of(session, state, record), "file": {
            "path": shown.path, "status": shown.status, "state": shown.state, "added": shown.added,
            "removed": shown.removed, "diff": shown.diff, "content": shown.content,
            "truncated": shown.truncated, "withheld": shown.withheld,
            "undoable": shown.state != "pushed" and not shown.secret,
        }})

    @router.post("/cloud/sessions/{session_id}/files/undo", dependencies=idempotent)
    async def undo_changed_file(
        request: Request, session_id: str, payload: UndoRequest, caller: Any = Depends(principal),
    ) -> Any:
        """Put one changed file back (``undo_file_change`` through the tool registry). 409 with ``code``
        ``already_pushed`` / ``not_changed`` / ``no_checkout``; 403 for a secret path; 409
        ``workspace_missing`` when the session has no workspace yet. An asleep workspace is woken (restored from
        its checkpoint) by the same call a turn would make; that is the one place a request here can start one."""
        await enforce_rate_limit(request, caller, "search")
        session = await own_session(caller, session_id)
        clean = normalize_changed_path(payload.path)
        if is_secret_workspace_path(clean):
            raise AuthorizationError("this file is not shown and is not undone here", details={"reason": "secret_file"})
        await eligible(caller)
        record = await manager().get(caller.user_id, session.repo)
        if record is None:
            # Never create one: Undo restores what a session changed, and a session with no workspace changed nothing.
            raise ConflictError("this session has no workspace yet", details={"code": "workspace_missing"})
        registry = getattr(container, "tools", None)
        if registry is None or UNDO_TOOL not in registry:
            raise DependencyUnavailableError("undo is not available", dependency="tools")
        caps = tuple(await capabilities_for(caller))
        call_id = uuid.uuid4().hex
        correlation = f"cloud-undo-{call_id}"
        context = ToolContext(
            user_id=caller.user_id, correlation_id=correlation, deadline_s=120.0,
            capabilities=caps, session_id=session.session_id,
            # Who asked and from where: the person, by tapping Undo -- not a model's choice. Read by
            # nothing that decides; it is context for whoever reads the run.
            metadata={"origin": "cloud_session_undo", "session_id": session.session_id, "requested_by": "user"},
        )
        call = ToolCall(ToolCallId(call_id), UNDO_TOOL, {"path": clean, "repo": session.repo})
        result, report = await registry.execute(call, context, capabilities=caps)
        await record_run(caller, session, correlation, call_id, clean, result)
        if result.ok:
            import json

            try:
                done = json.loads(result.content)
            except ValueError:
                done = {"path": clean}
            await sessions().update(caller.user_id.value, session.session_id, at=container.clock.now())
            return JSONResponse(content={"undone": True, **done})
        if not result.metadata.get("allowed", True):
            raise AuthorizationError(
                "undo is not permitted", details={"reason": result.metadata.get("policy_reason") or "policy_denied"})
        if result.error_kind == "confirmation_required":
            raise ConflictError("undo needs confirmation under this review profile",
                                details={"code": "confirmation_required"})
        match = _REFUSED.search(result.content or "")
        code = match.group(1) if match else None
        if code is not None:
            status = _UNDO_STATUS.get(code, 409)
            message = (result.content or "").split(":", 2)[-1].strip().strip("'.") or "undo refused"
            if status == 403:
                raise AuthorizationError("this file is not shown and is not undone here", details={"reason": code})
            if status == 422:
                raise ValidationError(message, details={"field": "path", "code": code})
            if status == 409:
                raise ConflictError(message, details={"code": code, "path": clean})
            raise ToolExecutionError(message, tool=UNDO_TOOL, details={"code": code, "path": clean})
        raise ToolExecutionError("undo failed", tool=UNDO_TOOL, details={"error_kind": result.error_kind})

    async def record_run(caller: Any, session: Any, correlation: str, call_id: str, path: str, result: Any) -> None:
        """One run-history row per Undo, with who asked (``user_id``) and for which session. History
        must never block the answer, so a store that fails is logged, not raised."""
        store = getattr(container, "engineer_runs", None)
        if store is None:
            return
        now = container.clock.now()
        try:
            await store.record(EngineerRun(
                id=EngineerRunId.new(), user_id=caller.user_id, turn_id=session.session_id,
                correlation_id=correlation, persona="user", tool=UNDO_TOOL, call_id=call_id,
                status=EngineerRunStatus.SUCCEEDED if result.ok else EngineerRunStatus.FAILED,
                created_at=now, updated_at=now, path=path,
                sandbox_transcript=f"Undo requested by the person for {path} in cloud session "
                                   f"{session.session_id}: {'done' if result.ok else 'refused'}.",
            ))
        except Exception:  # noqa: BLE001 -- history is a courtesy to the reader, never a gate
            from ..observability.logging import get_logger

            get_logger("api.cloud_session_files").warning("could not record an undo", exc_info=True)
