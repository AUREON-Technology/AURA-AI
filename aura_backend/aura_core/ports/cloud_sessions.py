"""Port for cloud session records (``domain/cloud_sessions.py``, ADR-072).

Every method takes the owner's id and filters on it: another person's session is simply not found.
"""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Protocol, Sequence, runtime_checkable

from ..domain.cloud_sessions import CloudSession, CloudSessionPayload, CloudSessionRef

__all__ = ["CloudSessionStore"]


@runtime_checkable
class CloudSessionStore(Protocol):
    async def create_or_get(self, session: CloudSession) -> tuple[CloudSession, bool]:
        """Store ``session`` unless the owner already has an open one for the same repository.

        Returns ``(stored, created)``: the winner and whether it is ``session``. Atomic -- two
        concurrent creates for one (owner, repository) yield one row, and both callers get it."""

    async def get(self, owner_id: str, session_id: str) -> CloudSession | None: ...

    async def list(self, owner_id: str, *, include_archived: bool = False, limit: int = 100) -> Sequence[CloudSession]:
        """Most recently active first."""

    async def update(
        self, owner_id: str, session_id: str, *, at: datetime, status: str | None = None,
        payload: CloudSessionPayload | None = None, if_updated_at: datetime | None = None,
    ) -> CloudSession | None:
        """Change status and/or replace the payload, and move ``last_activity_at`` to ``at``;
        ``None`` when the session is not the owner's.

        ``if_updated_at`` makes it a compare-and-set: nothing is written, and the answer is ``None``,
        when the row changed since the caller read that ``updated_at``. The gateway runs several
        worker processes, so a payload that was read, changed and written back needs it."""

    async def edit_payload(
        self, owner_id: str, session_id: str, edit: Callable[[CloudSessionPayload], CloudSessionPayload], *,
        at: datetime,
    ) -> CloudSession | None:
        """Replace the payload with ``edit(current)``, read and written under one lock on the row, and move
        ``last_activity_at`` to ``at``. For a caller that changes one part (the clone's progress, the
        conversation) while another may be changing a different one: :meth:`update` with a payload read
        earlier would put the other's part back. ``edit`` must be quick and free of side effects.
        ``None`` when the session is not the owner's."""

    async def archive(self, owner_id: str, session_id: str, at: datetime) -> CloudSession | None:
        """Free the repository slot; the record stays. Idempotent."""

    async def delete(self, owner_id: str, session_id: str) -> bool:
        """Remove the record. ``False`` when it was not the owner's."""

    async def list_refs(
        self, *, owner_id: str | None = None, session_id: str | None = None,
        inactive_before: datetime | None = None, limit: int = 100,
    ) -> Sequence[CloudSessionRef]:
        """Metadata only (no payload, no decryption), archived rows included, oldest activity first.

        **Not for routes.** This is the one method that is not owner-scoped by construction: with
        ``owner_id`` unset it spans owners, for retention and erasure only. ``inactive_before``
        keeps rows whose ``last_activity_at`` is at or before it. Routes use the owner-scoped
        methods above."""
