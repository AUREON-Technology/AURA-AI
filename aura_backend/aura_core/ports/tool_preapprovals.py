"""Storage for a person's standing tool approvals (WP-TL-03, ADR-077). Stdlib only (ADR-001).

Every method takes ``owner_id``: another person's pre-approval is "not found", never an error about
permission. A pre-approval is (owner, agent, tool); at most one is active at a time.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..domain.tool_preapprovals import ToolPreapproval

__all__ = ["ToolPreapprovalStore"]


class ToolPreapprovalStore(Protocol):
    async def grant(self, preapproval: ToolPreapproval, *, limit: int) -> tuple[ToolPreapproval, bool]:
        """Record the approval. Idempotent: if one is already active for this owner, agent and tool,
        that one is returned and nothing changes. Returns ``(record, created)``. Raises
        ``ConflictError`` when the agent already has ``limit`` active approvals."""
        ...

    async def revoke(self, owner_id: str, agent_ref: str, tool: str, *, at: datetime) -> bool:
        """End the active approval (the row stays, with ``revoked_at``). ``False`` when none was active."""
        ...

    async def active(self, owner_id: str, agent_ref: str, tool: str) -> ToolPreapproval | None: ...

    async def list_for_agent(
        self, owner_id: str, agent_ref: str, *, include_revoked: bool = False
    ) -> list[ToolPreapproval]:
        """Newest first."""
        ...

    async def list_for_owner(self, owner_id: str) -> list[ToolPreapproval]:
        """Every row this person has, revoked ones included, newest first (the data export)."""
        ...

    async def delete_all_for_owner(self, owner_id: str) -> int:
        """Every row this person has, revoked ones included (account erasure). Returns how many."""
        ...
