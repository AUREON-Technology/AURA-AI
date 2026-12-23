"""In-memory :class:`~aura_core.ports.permission_rules.PermissionRuleStore` (the default suite's substrate)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime

from ..domain.errors import ConflictError
from ..domain.permissions import PermissionRule

__all__ = ["InMemoryPermissionRuleStore", "same_rule"]


def same_rule(a: PermissionRule, b: PermissionRule) -> bool:
    return (a.owner_id, a.effect, a.tool, a.pattern, a.scope, a.session_id, a.agent_ref, a.runs) == \
        (b.owner_id, b.effect, b.tool, b.pattern, b.scope, b.session_id, b.agent_ref, b.runs)


class InMemoryPermissionRuleStore:
    def __init__(self) -> None:
        self._rows: list[PermissionRule] = []
        self._modes: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def add(self, rule: PermissionRule, *, limit: int) -> tuple[PermissionRule, bool]:
        async with self._lock:
            now = rule.created_at
            for row in self._rows:
                if row.active_at(now) and same_rule(row, rule):
                    return row, False
            count = sum(1 for r in self._rows if r.owner_id == rule.owner_id and r.scope == rule.scope
                        and r.active_at(now) and (rule.scope != "chat" or r.session_id == rule.session_id))
            if count >= limit:
                raise ConflictError("you already have the most rules allowed here", details={"limit": limit})
            self._rows.append(rule)
            return rule, True

    async def revoke(self, owner_id: str, rule_id: str, *, at: datetime) -> PermissionRule | None:
        async with self._lock:
            for i, row in enumerate(self._rows):
                if row.id == rule_id and row.owner_id == owner_id and row.revoked_at is None:
                    self._rows[i] = replace(row, revoked_at=at)
                    return self._rows[i]
        return None

    async def active_for(self, owner_id: str, *, session_id: str | None, at: datetime) -> list[PermissionRule]:
        rows = [r for r in self._rows if r.owner_id == owner_id and r.active_at(at)
                and (r.scope == "always" or (session_id is not None and r.session_id == session_id))]
        return sorted(rows, key=lambda r: r.created_at, reverse=True)

    async def list_for_owner(self, owner_id: str, *, include_revoked: bool = False) -> list[PermissionRule]:
        rows = [r for r in self._rows if r.owner_id == owner_id and (include_revoked or r.revoked_at is None)]
        return sorted(rows, key=lambda r: r.created_at, reverse=True)

    async def default_mode(self, owner_id: str) -> str | None:
        return self._modes.get(owner_id)

    async def set_default_mode(self, owner_id: str, mode: str, *, at: datetime) -> None:
        self._modes[owner_id] = mode

    async def delete_all_for_owner(self, owner_id: str) -> int:
        async with self._lock:
            before = len(self._rows)
            self._rows = [r for r in self._rows if r.owner_id != owner_id]
            self._modes.pop(owner_id, None)
            return before - len(self._rows)
