"""In-memory :class:`~aura_core.ports.sharing.SharedConversationStore` (SaaS P1-F1).

Every method is a single synchronous block between awaits, so :meth:`share` is atomic the way the Postgres
store's advisory lock makes it.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone

from ..domain.errors import ConflictError
from ..domain.sharing import SharedConversation

__all__ = ["InMemorySharedConversationStore"]


def _now(now: datetime | None) -> datetime:
    return now if now is not None else datetime.now(timezone.utc)


class InMemorySharedConversationStore:
    def __init__(self) -> None:
        self._rows: dict[str, SharedConversation] = {}

    def _same_source(self, c: SharedConversation) -> SharedConversation | None:
        return next((r for r in self._rows.values()
                     if (r.workspace_id, r.shared_by, r.source_id) == (c.workspace_id, c.shared_by, c.source_id)), None)

    async def put(self, conversation: SharedConversation) -> SharedConversation:
        existing = self._same_source(conversation)
        if existing is not None:
            conversation = replace(conversation, id=existing.id)
        self._rows[conversation.id] = conversation
        return conversation

    async def share(self, conversation: SharedConversation, *, max_active: int, now: datetime) -> SharedConversation:
        existing = self._same_source(conversation)
        already_active = existing is not None and existing.is_active(now)
        if not already_active:
            used = sum(1 for r in self._rows.values()
                       if (r.workspace_id, r.shared_by) == (conversation.workspace_id, conversation.shared_by)
                       and r.is_active(now))
            if used >= max_active:
                raise ConflictError(f"you can share at most {max_active} chats with a team; unshare one first")
        stored = replace(conversation, id=existing.id if existing else conversation.id,
                         revoked_at=None, revoked_reason=None)
        self._rows[stored.id] = stored
        return stored

    async def get(self, workspace_id: str, conversation_id: str, now: datetime | None = None) -> SharedConversation | None:
        row = self._rows.get(conversation_id)
        if row is None or row.workspace_id != workspace_id or not row.is_active(_now(now)):
            return None
        return row

    async def list(self, workspace_id: str, limit: int, now: datetime | None = None) -> list[SharedConversation]:
        at = _now(now)
        rows = [r for r in self._rows.values() if r.workspace_id == workspace_id and r.is_active(at)]
        rows.sort(key=lambda r: r.created_at, reverse=True)
        return [replace(r, messages=()) for r in rows[:limit]]

    async def find_source(self, workspace_id: str, shared_by: str, source_id: str) -> str | None:
        return next((r.id for r in self._rows.values()
                     if (r.workspace_id, r.shared_by, r.source_id) == (workspace_id, shared_by, source_id)), None)

    async def count_by(self, workspace_id: str, shared_by: str, now: datetime | None = None) -> int:
        at = _now(now)
        return sum(1 for r in self._rows.values()
                   if (r.workspace_id, r.shared_by) == (workspace_id, shared_by) and r.is_active(at))

    def _revoke_where(self, predicate, reason: str, now: datetime) -> int:
        n = 0
        for key, r in list(self._rows.items()):
            if predicate(r) and r.is_active(now):
                self._rows[key] = replace(r, revoked_at=now, revoked_reason=reason)
                n += 1
        return n

    async def revoke(self, workspace_id: str, conversation_id: str, *, reason: str, now: datetime) -> bool:
        return self._revoke_where(lambda r: r.id == conversation_id and r.workspace_id == workspace_id, reason, now) > 0

    async def revoke_by_sharer(self, shared_by: str, *, reason: str, now: datetime) -> int:
        return self._revoke_where(lambda r: r.shared_by == shared_by, reason, now)

    async def revoke_in_workspace(self, workspace_id: str, *, reason: str, now: datetime) -> int:
        return self._revoke_where(lambda r: r.workspace_id == workspace_id, reason, now)

    async def reinstate_revoked(self, *, reason: str, shared_by: str | None = None, workspace_id: str | None = None) -> int:
        n = 0
        for key, r in list(self._rows.items()):
            if r.revoked_reason != reason:
                continue
            if shared_by is not None and r.shared_by != shared_by:
                continue
            if workspace_id is not None and r.workspace_id != workspace_id:
                continue
            self._rows[key] = replace(r, revoked_at=None, revoked_reason=None)
            n += 1
        return n

    async def list_by_sharer(self, shared_by: str, *, limit: int, offset: int = 0) -> list:
        mine = sorted((r for r in self._rows.values() if r.shared_by == shared_by),
                      key=lambda r: (r.created_at, r.id))
        return mine[offset:offset + limit]

    async def delete_by_sharer(self, shared_by: str) -> int:
        doomed = [k for k, r in self._rows.items() if r.shared_by == shared_by]
        for key in doomed:
            del self._rows[key]
        return len(doomed)

    async def delete(self, workspace_id: str, conversation_id: str) -> bool:
        row = self._rows.get(conversation_id)
        if row is None or row.workspace_id != workspace_id:
            return False
        del self._rows[conversation_id]
        return True
