"""Per-person, per-tool, per-day call counts (FR-TL-02, DATA-TL-02). Stdlib only (ADR-001).

One method decides and counts in a single step, so two calls racing for the last unit of an allowance
cannot both win and a refused call is never counted.
"""

from __future__ import annotations

from typing import Protocol

__all__ = ["ToolUsageCounter"]


class ToolUsageCounter(Protocol):
    async def admit(self, owner_key: str, tool: str, day: str, cap: int) -> tuple[bool, int]:
        """Count one call if the day's total is still under ``cap``. Returns ``(admitted, used)``:
        ``used`` is the day's total after the call (or, when refused, the total already spent, ``cap``)."""
        ...

    async def used(self, owner_key: str, tool: str, day: str) -> int:
        """How many calls were admitted that day."""
        ...

    async def delete_all_for_owner(self, owner_key: str) -> int:
        """Every counter row for this person (account erasure). Returns how many."""
        ...
