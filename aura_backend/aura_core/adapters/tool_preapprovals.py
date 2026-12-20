"""In-memory :class:`~aura_core.ports.tool_preapprovals.ToolPreapprovalStore` (the default suite's substrate)."""

from __future__ import annotations

import asyncio
from datetime import datetime
from dataclasses import replace

from ..domain.errors import ConflictError
from ..domain.tool_preapprovals import ToolPreapproval

__all__ = ["InMemoryToolPreapprovalStore"]


class InMemoryToolPreapprovalStore:
    def __init__(self) -> None:
        self._rows: list[ToolPreapproval] = []
        self._lock = asyncio.Lock()

    def _active(self, owner_id: str, agent_ref: str, tool: str) -> ToolPreapproval | None:
        return next((r for r in self._rows if r.owner_id == owner_id and r.agent_ref == agent_ref
                     and r.tool == tool and r.active), None)

    async def grant(self, preapproval: ToolPreapproval, *, limit: int) -> tuple[ToolPreapproval, bool]:
        async with self._lock:
            existing = self._active(preapproval.owner_id, preapproval.agent_ref, preapproval.tool)
            if existing is not None:
                return existing, False
            count = sum(1 for r in self._rows if r.owner_id == preapproval.owner_id
                        and r.agent_ref == preapproval.agent_ref and r.active)
            if count >= limit:
                raise ConflictError("this agent already has the most pre-approved tools it may have",
                                    details={"limit": limit})
            self._rows.append(preapproval)
            return preapproval, True

    async def revoke(self, owner_id: str, agent_ref: str, tool: str, *, at: datetime) -> bool:
        async with self._lock:
            existing = self._active(owner_id, agent_ref, tool)
            if existing is None:
                return False
            self._rows[self._rows.index(existing)] = replace(existing, revoked_at=at)
            return True

    async def active(self, owner_id: str, agent_ref: str, tool: str) -> ToolPreapproval | None:
        return self._active(owner_id, agent_ref, tool)

    async def list_for_agent(self, owner_id: str, agent_ref: str, *, include_revoked: bool = False
                             ) -> list[ToolPreapproval]:
        rows = [r for r in self._rows if r.owner_id == owner_id and r.agent_ref == agent_ref
                and (include_revoked or r.active)]
        return sorted(rows, key=lambda r: (r.approved_at, r.id), reverse=True)

    async def list_for_owner(self, owner_id: str) -> list[ToolPreapproval]:
        return sorted((r for r in self._rows if r.owner_id == owner_id),
                      key=lambda r: (r.approved_at, r.id), reverse=True)

    async def delete_all_for_owner(self, owner_id: str) -> int:
        async with self._lock:
            kept = [r for r in self._rows if r.owner_id != owner_id]
            removed = len(self._rows) - len(kept)
            self._rows = kept
            return removed
