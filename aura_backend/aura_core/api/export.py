"""What a person can take out of AURA: ``GET /sessions/{id}/export`` and ``GET /me/export``.

    GET /sessions/{id}/export?format=json|markdown   one conversation, as the server holds it
    GET /me/export                                   everything the server holds about the caller

**A conversation export is partial, and says so.** The synced chat rows (``content_enc``,
``title_enc``) are ciphertext only the person's devices can open: the server never decrypts them
(ADR-032), so it cannot export "the chat" and this route does not pretend to. What the server can
read is its own working transcript of the session (``EpisodicMemory``): a running **summary** of
the older turns plus the turns not yet folded into it, kept for 30 days. That is what is exported,
with ``complete: false`` and how many earlier messages the summary stands in for. A complete copy is
the client's job, from its own decrypted database.

**The bundle is the caller's personal scope, in plain text, and nothing else** -- and since KAN-229
all of it: every owner-keyed store the server holds is either a section of the bundle or on a
written exclusion list (``aura_core/security/owner_tables.py``, enforced by
``tests/architecture/test_export_covers_owner_tables.py``). That is the account, custom agents,
model and notification settings, the notification inbox, the tool-approval ledger (kinds and
digests, no arguments), long-term memories (superseded ones too), personal knowledge documents
(title, version, status -- not their text, which the document store serves), knowledge sources, PDFs
an agent wrote (details, never the file), the synced tasks, calendar, finance, health, goals,
projects, insights, memories, conversations and messages (decrypted where the server holds the key;
a value only the person's devices can open is flagged ``*_unreadable_by_server``), skills,
Engineer workspaces and cloud sessions, consents, push devices (no token), feedback, chats shared
into a team, and team memberships. A team's knowledge, plan and billing belong to the team. Usage has
its own route (``/me/usage``). No credentials, tokens or keys are ever in it.

**Nothing is capped and nothing is built in memory.** The response is streamed: each store is read a
page at a time and written out as it arrives, so a person with 100 000 memories costs the server one
page of memory, not the whole bundle. ``GET /me/export`` is one JSON document (the shape clients have
always read); ``GET /me/export?format=ndjson`` is one JSON object per line, for tools that would
rather not parse a large document. ``truncated`` is kept for compatibility and is always ``false``.

Each section is read on its own. One store failing marks that section ``available: false`` (or, when
it fails after rows were already sent, ``complete: false``) and the rest still come back, so a person
is never told "no export" because the notification table was unwell.

Both routes are owner-scoped like every personal route: another person's session id is
indistinguishable from one that does not exist (404), and a service key has no person to export
(403). No ``from __future__ import annotations``, like the other API modules.
"""

import json
import logging
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, AsyncIterator, Awaitable, Callable, Literal

from ..domain.errors import AuthorizationError, NotFoundError, RateLimitedError, ValidationError
from ..domain.identifiers import SessionId
from ..ports.account_export import SYNCED_TABLES

logger = logging.getLogger(__name__)

__all__ = ["register_export_ops", "EXPORT_VERSION", "BUNDLE_SECTIONS"]

#: Bumped when a field of the bundle changes meaning, so a reader can tell which shape it holds.
#: 2: every owner-keyed store is a section, nothing is capped, the response is streamed.
EXPORT_VERSION = 2

#: The sections of ``/me/export``, in the order they appear. ``tests/architecture`` requires every
#: section the owner-table registry names to be here.
BUNDLE_SECTIONS = (
    "account",
    "custom_agents",
    "agent_schedules",
    "model_settings",
    "notification_settings",
    "notifications",
    "approvals",
    "memories",
    "knowledge_documents",
    "knowledge_sources",
    "generated_documents",
    "skills",
    "skill_proposals",
    "tool_preapprovals",
    "permission_rules",
    "feedback",
    "shared_chats",
    "team_memberships",
    "agent_workspaces",
    "cloud_sessions",
    "consents",
    "push_devices",
    *(f"synced_{table}" for table in SYNCED_TABLES),
)

#: Rows fetched per round trip. A page size, not a limit: every page is read until a store is empty.
_PAGE = 200
#: For a store whose own listing takes only ``limit``: its per-person population is small and bounded
#: by its own policy (agents, skills, workspaces), so "all of it" is one call with this ceiling.
_ALL = 1_000_000

#: Exports per person per minute. A person downloads their data now and then; a loop is not that.
EXPORTS_PER_MINUTE = 5


class SectionUnavailable(Exception):
    """This deployment has no store for the section (or it cannot answer): ``available: false``."""


def _safe_name(value: str) -> str:
    """A file name part that cannot carry a path, a quote or a newline into a header."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)[:64] or "conversation"


def _iso(value: Any) -> Any:
    return value.isoformat() if hasattr(value, "isoformat") else value


async def paged(fetch: Callable[..., Awaitable[Any]]) -> AsyncIterator[Any]:
    """Every row of a store that pages by ``fetch(limit=, offset=)``, one page at a time."""
    offset = 0
    while True:
        page = list(await fetch(limit=_PAGE, offset=offset))
        for row in page:
            yield row
        if len(page) < _PAGE:
            return
        offset += len(page)


def conversation_markdown(session_id: str, summary: str, messages: list[dict[str, str]], note: str) -> str:
    """The transcript as a Markdown document: the summary of earlier turns, then each message."""
    lines = [f"# Conversation {session_id}", "", f"> {note}", ""]
    if summary:
        lines += ["## Summary of earlier turns", "", summary, ""]
    for message in messages:
        speaker = "You" if message["role"] == "user" else "AURA"
        lines += [f"## {speaker}", "", message["content"], ""]
    return "\n".join(lines).rstrip() + "\n"


def _log_section_failure(name: str, exc: Exception) -> None:
    if isinstance(exc, SectionUnavailable):  # not configured here: expected, not an incident
        logger.info("export section not available on this deployment", extra={"section": name})
    else:
        logger.warning("export section could not be read", exc_info=True, extra={"section": name})


def _dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":"))


@dataclass(frozen=True)
class _Section:
    name: str
    #: ``items(owner)`` yields one dict per row; ``value(owner)`` returns the one object of a
    #: single-object section. Exactly one is set.
    items: Callable[[Any], AsyncIterator[dict[str, Any]]] | None = None
    value: Callable[[Any], Awaitable[dict[str, Any]]] | None = None
    note: str | None = None


def register_export_ops(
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
    from fastapi.responses import Response, StreamingResponse

    from ..security.rate_limit import SlidingWindowRateLimiter

    limiter = SlidingWindowRateLimiter(container.state_backend, policies=(), metrics=getattr(container, "metrics", None))

    def now() -> datetime:
        clock = getattr(container, "clock", None)
        return clock.now() if clock is not None else datetime.now(timezone.utc)

    def person(caller: Any) -> Any:
        if caller.is_service:
            raise AuthorizationError("a service key has no data of its own to export")
        return caller.user_id

    async def export_budget(caller: Any) -> None:
        decision = await limiter.check_limit(key=str(caller.user_id), scope="data_export", limit=EXPORTS_PER_MINUTE)
        if not decision.allowed:
            raise RateLimitedError("too many exports; try again in a minute", retry_after=decision.retry_after_s)

    # -- one conversation ------------------------------------------------------------------

    @router.get("/sessions/{session_id}/export")
    async def export_session(
        request: Request,
        session_id: str,
        caller: Any = Depends(principal),
        format: Literal["json", "markdown"] = Query(default="json"),
    ) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = person(caller)
        await export_budget(caller)
        try:
            session = SessionId(session_id)
        except ValueError as exc:
            raise ValidationError("session id is not a valid identifier") from exc
        state = await container.episodic.load(session, owner)
        # A session the caller does not own loads as a fresh, empty one: it is answered exactly as
        # one that never existed.
        if not state.messages and not state.summary:
            raise NotFoundError("no transcript of this session is held", details={"session_id": session_id})
        messages = [
            {"role": str(m.role), "content": m.content}
            for m in state.messages
            if str(m.role) in ("user", "assistant")
        ]
        note = (
            "Partial: this is the server's working transcript of the conversation -- a summary of "
            "older turns plus the turns not yet summarised, kept for 30 days. The full chat is encrypted at rest and is in "
            "the synced_conversations / synced_messages sections of GET /me/export."
        )
        if format == "markdown":
            body = conversation_markdown(session.value, state.summary, messages, note)
            return Response(
                content=body,
                media_type="text/markdown; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="aura-chat-{_safe_name(session.value)}.md"'},
            )
        return JSONResponse(content={
            "version": EXPORT_VERSION,
            "session_id": session.value,
            "complete": False,
            "note": note,
            "summary": state.summary,
            "earlier_messages_summarised": state.folded,
            "turn_count": state.turn_count,
            "messages": messages,
        })

    # -- the sections of the bundle --------------------------------------------------------

    def need(name: str) -> Any:
        store = getattr(container, name, None)
        if store is None:
            raise SectionUnavailable(name)
        return store

    async def account(owner: Any) -> dict[str, Any]:
        found = await need("account_export_reader").account(owner.value)
        return {"user_id": owner.value, "profile": dict(found) if found else None}

    async def custom_agents(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for agent in await need("custom_agents").list_for_owner(owner):
            yield agent.as_dict()

    async def agent_schedules(owner: Any) -> AsyncIterator[dict[str, Any]]:
        """Recurring schedules on the person's agents, each with its latest occurrences (KAN-284)."""
        store = need("agent_schedules")
        for s in await store.list_for_owner(owner.value):
            history = await store.occurrences(owner.value, s.id, limit=_PAGE)
            yield {
                "id": s.id, "agent": s.agent_ref, "prompt": s.prompt, "interval_minutes": s.rule.interval_minutes,
                "times": list(s.rule.times), "weekdays": list(s.rule.weekdays), "timezone": s.timezone,
                "state": s.state, "pause_reason": s.pause_reason, "next_due_at": _iso(s.next_due_at),
                "end_at": _iso(s.end_at), "created_at": s.created_at.isoformat(),
                "occurrences": [{"due_at": o.due_at.isoformat(), "status": o.status, "reason": o.reason,
                                 "task_id": o.task_id} for o in history],
            }

    async def model_settings(owner: Any) -> dict[str, Any]:
        found = await need("model_settings").get(owner)
        return {"settings": found.as_dict() if found is not None else None}

    async def notification_settings(owner: Any) -> dict[str, Any]:
        found = await need("notification_settings").get(owner)
        return {"disabled_kinds": sorted(found.disabled_kinds) if found is not None else []}

    async def notifications(owner: Any) -> AsyncIterator[dict[str, Any]]:
        from ..ports.notifications import MAX_PER_OWNER

        for n in await need("notification_store").list(owner, limit=MAX_PER_OWNER):
            yield n.as_dict()

    async def approvals(owner: Any) -> AsyncIterator[dict[str, Any]]:
        at = now()
        for a in await need("approval_ledger").list(owner, now=at, limit=_ALL):
            yield a.as_dict(at)

    async def memories(owner: Any) -> AsyncIterator[dict[str, Any]]:
        store = need("memory_store")
        if getattr(container, "memory", None) is None:
            raise SectionUnavailable("memory")
        async for r in paged(lambda **p: store.list_for_owner(owner, include_superseded=True, **p)):
            yield {
                "id": r.id.value, "kind": str(r.kind), "subject": r.subject, "content": r.content,
                "confidence": round(r.confidence, 3), "created_at": r.created_at.isoformat(),
                "active": r.is_active, "superseded_by": r.superseded_by.value if r.superseded_by else None,
                "source": r.provenance.source,
            }

    async def documents(owner: Any) -> AsyncIterator[dict[str, Any]]:
        store = need("documents")
        async for d in paged(lambda **p: store.list_active(owner_id=owner, **p)):
            yield {
                "document_id": d.id.value, "title": d.title, "version": d.version,
                "status": str(d.status), "cag_pinned": d.cag_pinned, "created_at": d.created_at.isoformat(),
            }

    async def knowledge_sources(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for source in await need("sources").list_all():
            if source.owner_id is not None and source.owner_id.value == owner.value:
                yield {"id": source.id, "type": str(source.type), "uri": source.uri,
                       "enabled": source.enabled, "last_success_at": _iso(source.last_success_at)}

    async def generated_documents(owner: Any) -> AsyncIterator[dict[str, Any]]:
        """The agent-written PDF library (ADR-074): what each is, never its bytes. Keyset-paged."""
        store = need("generated_documents")
        before = None
        while True:
            page = list(await store.list(owner.value, _PAGE, before))
            for d in page:
                yield {
                    "document_id": d.id, "title": d.title, "media_type": d.media_type, "language": d.language,
                    "page_count": d.page_count, "size_bytes": d.size_bytes, "source_kind": d.source_kind,
                    "source_id": d.source_id, "created_at": d.created_at.isoformat(),
                }
            if len(page) < _PAGE:
                return
            before = (page[-1].created_at, page[-1].id)

    async def skills(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for skill in await need("skills_store").list_skills(owner):
            yield {**skill.as_dict(), "body": skill.body}

    async def skill_proposals(owner: Any) -> AsyncIterator[dict[str, Any]]:
        from ..domain.skills import PROPOSAL_STATUSES

        store = need("skills_store")
        for status in PROPOSAL_STATUSES:
            for proposal in await store.list_proposals(owner, status=status):
                yield proposal.as_dict()

    async def tool_preapprovals(owner: Any) -> AsyncIterator[dict[str, Any]]:
        """The person's standing tool approvals per agent (WP-TL-03, DATA-TL-03), revoked ones included."""
        for p in await need("tool_preapprovals").list_for_owner(owner.value):
            yield {"id": p.id, "agent": p.agent_ref, "tool": p.tool, "approved_by": p.approved_by,
                   "approved_at": p.approved_at.isoformat(), "revoked_at": _iso(p.revoked_at)}

    async def permission_rules(owner: Any) -> AsyncIterator[dict[str, Any]]:
        """The person's saved permission rules and default mode (ADR-085), revoked rules included."""
        store = need("permission_rules")
        mode = await store.default_mode(owner.value)
        if mode:
            yield {"default_mode": mode}
        for r in await store.list_for_owner(owner.value, include_revoked=True):
            yield {"id": r.id, "effect": r.effect, "tool": r.tool, "pattern": r.pattern, "scope": r.scope,
                   "session_id": r.session_id, "agent": r.agent_ref, "runs": r.runs, "source": r.source,
                   "created_at": r.created_at.isoformat(), "expires_at": _iso(r.expires_at),
                   "revoked_at": _iso(r.revoked_at)}

    async def feedback(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for f in await need("feedback").list_for_owner(owner, limit=_ALL):
            yield {"id": f.id, "rating": f.rating, "prompt": f.prompt, "response": f.response,
                   "correction": f.correction, "model": f.model, "agent": f.agent,
                   "created_at": _iso(f.created_at)}

    async def shared_chats(owner: Any) -> AsyncIterator[dict[str, Any]]:
        store = need("sharing").store
        async for c in paged(lambda **p: store.list_by_sharer(owner.value, **p)):
            yield {"id": c.id, "workspace_id": c.workspace_id, "source_id": c.source_id, "title": c.title,
                   "created_at": c.created_at.isoformat(),
                   "messages": [{"role": m.role, "text": m.text} for m in c.messages]}

    async def team_memberships(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for workspace, membership in await need("tenancy").store.memberships_of(owner.value):
            yield {"workspace_id": workspace.id, "name": workspace.name, "kind": workspace.kind.value,
                   "role": membership.role.value, "joined_at": membership.joined_at.isoformat(),
                   "email": membership.email}

    async def agent_workspaces(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for w in await need("workspaces").list_for_user(owner):
            yield {"id": w.id.value, "repo": w.repo, "status": str(w.status), "branch": w.branch,
                   "provider": w.provider, "created_at": _iso(w.created_at),
                   "last_active_at": _iso(w.last_active_at)}

    async def cloud_sessions(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for session in await need("cloud_sessions").list(owner.value, include_archived=True, limit=_ALL):
            yield session.as_dict()

    async def consents(owner: Any) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for label, name in (("engineer", "engineer_consent"), ("cloud", "cloud_consent")):
            store = getattr(container, name, None)
            found = await store.get(owner) if store is not None else None
            out[label] = None if found is None else {
                "notice_version": found.notice_version, "accepted_at": _iso(found.accepted_at),
                "withdrawn_at": _iso(found.withdrawn_at)}
        return out

    async def push_devices(owner: Any) -> AsyncIterator[dict[str, Any]]:
        for d in await need("push_notifier").devices_of(owner.value):  # never the token itself
            yield {"device_id": d.device_id, "platform": d.platform, "updated_at": _iso(d.updated_at)}

    def synced(table: str) -> Callable[[Any], AsyncIterator[dict[str, Any]]]:
        async def rows(owner: Any) -> AsyncIterator[dict[str, Any]]:
            reader, after = need("account_export_reader"), None
            while True:
                page, after = await reader.read_page(owner.value, table, after=after, limit=_PAGE)
                for row in page:
                    yield dict(row)
                if after is None:
                    return
        return rows

    sections: dict[str, _Section] = {s.name: s for s in (
        _Section("account", value=account),
        _Section("custom_agents", items=custom_agents),
        _Section("agent_schedules", items=agent_schedules,
                 note=f"each schedule carries its latest {_PAGE} occurrences"),
        _Section("model_settings", value=model_settings),
        _Section("notification_settings", value=notification_settings),
        _Section("notifications", items=notifications),
        _Section("approvals", items=approvals),
        _Section("memories", items=memories),
        _Section("knowledge_documents", items=documents,
                 note="titles and status only; document text is served by /knowledge/documents/{id}"),
        _Section("knowledge_sources", items=knowledge_sources),
        _Section("generated_documents", items=generated_documents,
                 note="details only; the PDF files are not in this bundle"),
        _Section("skills", items=skills),
        _Section("skill_proposals", items=skill_proposals),
        _Section("tool_preapprovals", items=tool_preapprovals,
                 note="which tools you approved for which of your agents, including ones you later revoked"),
        _Section("permission_rules", items=permission_rules,
                 note="the allow, ask and deny rules you saved, including ones you later revoked, and your default mode"),
        _Section("feedback", items=feedback),
        _Section("shared_chats", items=shared_chats),
        _Section("team_memberships", items=team_memberships),
        _Section("agent_workspaces", items=agent_workspaces),
        _Section("cloud_sessions", items=cloud_sessions),
        _Section("consents", value=consents),
        _Section("push_devices", items=push_devices, note="device ids and platforms; the push tokens are not exported"),
        *(_Section(f"synced_{t}", items=synced(t),
                   note="a value only your devices can open is flagged <field>_unreadable_by_server")
          for t in SYNCED_TABLES),
    )}
    assert tuple(sections) == BUNDLE_SECTIONS

    NOT_INCLUDED = [
        "team knowledge, plan and billing (they belong to the team)",
        "usage (GET /me/usage)",
        "secrets: pairing keys, OAuth tokens, push tokens and the keys that seal your data",
        "security audit events and operational counters (see the exclusion list in the data-map)",
    ]

    # -- streaming -------------------------------------------------------------------------

    async def stream_json(owner: Any, at: datetime) -> AsyncIterator[bytes]:
        """One JSON document, written as it is read. Valid whatever happens mid-way: a section that
        fails after rows were sent is closed with ``complete: false``."""
        header = {"version": EXPORT_VERSION, "exported_at": at.isoformat(), "user_id": str(owner),
                  "scope": "personal", "not_included": NOT_INCLUDED}
        yield (_dump(header)[:-1]).encode()
        for name, spec in sections.items():
            yield f',{_dump(name)}:'.encode()
            note = f',"note":{_dump(spec.note)}' if spec.note else ""
            if spec.value is not None:
                try:
                    body = await spec.value(owner)
                except Exception as exc:
                    _log_section_failure(name, exc)
                    yield b'{"available":false}'
                    continue
                yield _dump({"available": True, **body}).encode()
                continue
            count, opened = 0, False
            try:
                async for item in spec.items(owner):
                    yield ((b',' if opened else b'{"available":true,"items":[') + _dump(item).encode())
                    opened = True
                    count += 1
            except Exception as exc:
                _log_section_failure(name, exc)
                if not opened:
                    yield b'{"available":false}'
                else:
                    yield f'],"truncated":false,"complete":false,"count":{count}{note}}}'.encode()
                continue
            if not opened:
                yield f'{{"available":true,"items":[],"truncated":false,"count":0{note}}}'.encode()
            else:
                yield f'],"truncated":false,"complete":true,"count":{count}{note}}}'.encode()
        yield b"}"

    async def stream_ndjson(owner: Any, at: datetime) -> AsyncIterator[bytes]:
        def line(obj: Any) -> bytes:
            return (_dump(obj) + "\n").encode()

        yield line({"export": {"version": EXPORT_VERSION, "exported_at": at.isoformat(),
                               "user_id": str(owner), "scope": "personal", "not_included": NOT_INCLUDED,
                               "sections": list(sections)}})
        for name, spec in sections.items():
            count = 0
            try:
                if spec.value is not None:
                    yield line({"section": name, "object": await spec.value(owner)})
                    count = 1
                else:
                    async for item in spec.items(owner):
                        yield line({"section": name, "item": item})
                        count += 1
            except Exception as exc:
                _log_section_failure(name, exc)
                yield line({"section": name, "end": True, "complete": False, "count": count,
                            "available": count > 0})
                continue
            yield line({"section": name, "end": True, "complete": True, "count": count})
        yield line({"end": True})

    @router.get("/me/export")
    async def export_my_data(
        request: Request, caller: Any = Depends(principal),
        format: Literal["json", "ndjson"] = Query(default="json"),
    ) -> Any:
        await enforce_rate_limit(request, caller, "read")
        owner = person(caller)
        await export_budget(caller)
        at = now()
        stem = f"aura-data-{at.date().isoformat()}"
        if format == "ndjson":
            return StreamingResponse(
                stream_ndjson(owner, at), media_type="application/x-ndjson",
                headers={"Content-Disposition": f'attachment; filename="{stem}.ndjson"',
                         "Cache-Control": "no-store"},
            )
        return StreamingResponse(
            stream_json(owner, at), media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{stem}.json"', "Cache-Control": "no-store"},
        )
