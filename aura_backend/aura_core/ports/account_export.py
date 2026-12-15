"""Reading a person's synced rows for ``GET /me/export`` (KAN-229).

The synced tables (``tasks``, ``messages``, ``goals``, ...) belong to the v2 sync surface, which
``aura_core`` may not import (ADR-002). This port is the one narrow way the export reads them:
whole rows for one person, a page at a time, with every ``*_enc`` column the server can open
already opened. A value only the person's devices can open (a legacy device-sealed ``gcm:`` value)
is reported as such, never returned as ciphertext and never dropped without a trace.
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence

__all__ = ["SyncedAccountReader", "SYNCED_TABLES"]

#: The synced tables the export covers, by table name (the same names the sync surface uses).
SYNCED_TABLES: tuple[str, ...] = (
    "tasks", "calendar_events", "finance_records", "health_records", "memories", "insights",
    "messages", "conversations", "projects", "goals",
)


class SyncedAccountReader(Protocol):
    async def read_page(
        self, owner_subject: str, table: str, *, after: str | None, limit: int,
    ) -> tuple[Sequence[Mapping[str, Any]], str | None]:
        """Up to ``limit`` live (not deleted) rows of ``table`` for the person, in id order after
        the keyset cursor ``after``, and the cursor for the next page (``None`` when there is none).
        ``user_id`` and sync bookkeeping are omitted; ``*_enc`` columns appear without the suffix,
        decrypted, or as ``None`` with ``"<name>_unreadable_by_server": true``."""
        ...

    async def account(self, owner_subject: str) -> Mapping[str, Any] | None:
        """The ``users`` row (email, display name, role, created) or ``None`` for a subject that
        never synced."""
        ...
