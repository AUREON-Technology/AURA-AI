"""Storage for a person's saved permission rules and default mode (ADR-085). Stdlib only (ADR-001).

Every method takes ``owner_id``: another person's rule is "not found", never an error about permission.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..domain.permissions import PermissionRule

__all__ = ["PermissionRuleStore"]


class PermissionRuleStore(Protocol):
    async def add(self, rule: PermissionRule, *, limit: int) -> tuple[PermissionRule, bool]:
        """Save ``rule``. Idempotent: an active rule with the same owner, effect, tool, pattern, scope, chat
        and agent is returned unchanged with ``created=False``. Raises ``ConflictError`` when the owner
        already has ``limit`` active rules in that scope (per chat for ``chat`` rules)."""
        ...

    async def revoke(self, owner_id: str, rule_id: str, *, at: datetime) -> PermissionRule | None:
        """End the rule (the row stays). ``None`` when the owner has no such active rule."""
        ...

    async def active_for(self, owner_id: str, *, session_id: str | None, at: datetime) -> list[PermissionRule]:
        """Active, unexpired rules that apply to a turn in ``session_id``: every ``always`` rule plus that
        chat's ``chat`` rules. Newest first."""
        ...

    async def list_for_owner(self, owner_id: str, *, include_revoked: bool = False) -> list[PermissionRule]:
        """Newest first (the Settings page, and with ``include_revoked`` the data export)."""
        ...

    async def default_mode(self, owner_id: str) -> str | None: ...

    async def set_default_mode(self, owner_id: str, mode: str, *, at: datetime) -> None: ...

    async def delete_all_for_owner(self, owner_id: str) -> int:
        """Every rule and the settings row (account erasure). Returns how many rules."""
        ...
