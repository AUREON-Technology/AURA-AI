"""Storage for chats shared with a team (SaaS P1-F1). Stdlib only (ADR-001)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..domain.sharing import SharedConversation

__all__ = ["SharedConversationStore"]


class SharedConversationStore(Protocol):
    async def put(self, conversation: SharedConversation) -> SharedConversation:
        """Store it, replacing the row with the same ``(workspace_id, shared_by, source_id)``
        (which keeps its id). Returns what is stored."""
        ...

    async def share(
        self, conversation: SharedConversation, *, max_active: int, now: datetime
    ) -> SharedConversation:
        """Share or re-share one chat, atomically with the member's capacity check.

        The row with the same ``(workspace_id, shared_by, source_id)`` is reused (it keeps its id), whatever
        its state; a revoked or expired one is reactivated. The write needs a free slot unless that row is
        already active (refreshing an active share uses the slot it holds). ``conversation.expires_at`` is the
        new expiry. Raises :class:`~aura_core.domain.errors.ConflictError` when there is no capacity;
        concurrent calls can never take more than ``max_active`` slots.
        """
        ...

    async def get(
        self, workspace_id: str, conversation_id: str, now: datetime | None = None
    ) -> SharedConversation | None:
        """The share if it is **active** at ``now`` (default: the store's own clock); revoked and expired
        shares are invisible."""
        ...

    async def list(self, workspace_id: str, limit: int, now: datetime | None = None) -> list[SharedConversation]:
        """Active shares, newest first; ``messages`` may be empty (a listing carries metadata only)."""
        ...

    async def revoke(self, workspace_id: str, conversation_id: str, *, reason: str, now: datetime) -> bool:
        """Hide an active share and free its slot. False when it was not active."""
        ...

    async def revoke_by_sharer(self, shared_by: str, *, reason: str, now: datetime) -> int:
        """Hide every active share this person made, in every workspace (account deletion)."""
        ...

    async def revoke_in_workspace(self, workspace_id: str, *, reason: str, now: datetime) -> int:
        """Hide every active share in a workspace (workspace archival)."""
        ...

    async def reinstate_revoked(self, *, reason: str, shared_by: str | None = None, workspace_id: str | None = None) -> int:
        """Undo only the revocations made for ``reason`` (restoration). A share someone unshared on
        purpose is never brought back by a restoration. Expired shares stay expired."""
        ...

    async def list_by_sharer(self, shared_by: str, *, limit: int, offset: int = 0) -> list[SharedConversation]:
        """Every copy ``shared_by`` shared, with its messages, oldest first (data export, KAN-229)."""
        ...

    async def delete(self, workspace_id: str, conversation_id: str) -> bool: ...

    async def find_source(self, workspace_id: str, shared_by: str, source_id: str) -> str | None:
        """The id already shared for this source in **any** state (a re-share reuses it)."""
        ...

    async def count_by(self, workspace_id: str, shared_by: str, now: datetime | None = None) -> int:
        """How many **active** shares this person has in the workspace (their quota use)."""
        ...

    async def delete_by_sharer(self, shared_by: str) -> int:
        """Delete every share this person made. Only a *permanent* erasure may use this (not enabled);
        account deletion revokes with :meth:`revoke_by_sharer`."""
        ...
