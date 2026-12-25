"""Storage for recurring schedules and their occurrences (KAN-284). Stdlib only (ADR-001).

Every method that names a schedule takes ``owner_id``: another person's schedule is "not found".
``due`` is the one cross-owner read, for the beat that fires them.
"""

from __future__ import annotations

from datetime import datetime
from typing import Protocol

from ..domain.agent_schedules import AgentSchedule, Occurrence

__all__ = ["AgentScheduleStore"]


class AgentScheduleStore(Protocol):
    async def create(self, schedule: AgentSchedule, *, limit: int | None = None) -> None:
        """Raises ``ConflictError`` when the owner already has ``limit`` schedules."""
        ...

    async def get(self, owner_id: str, schedule_id: str) -> AgentSchedule | None: ...

    async def list_for_agent(self, owner_id: str, agent_ref: str) -> list[AgentSchedule]:
        """Oldest first."""
        ...

    async def list_for_owner(self, owner_id: str) -> list[AgentSchedule]:
        """Oldest first."""
        ...

    async def save(self, schedule: AgentSchedule, *, expected_updated_at: datetime) -> None:
        """Replace the stored schedule if it is still the version the caller read. Raises
        ``ConflictError`` otherwise, so a beat never undoes a pause made meanwhile."""
        ...

    async def delete(self, owner_id: str, schedule_id: str) -> bool:
        """The schedule and its occurrences."""
        ...

    async def delete_all_for_owner(self, owner_id: str) -> int:
        """Account erasure. Returns how many schedules went."""
        ...

    async def due(self, now: datetime, *, limit: int) -> list[AgentSchedule]:
        """Active schedules whose ``next_due_at`` has come, longest overdue first."""
        ...

    async def claim(self, occurrence: Occurrence) -> bool:
        """Record one due time. ``False`` when it is already recorded, or the schedule is not this
        owner's: only the caller that gets ``True`` may act on it."""
        ...

    async def finish(
        self, owner_id: str, schedule_id: str, due_at: datetime, *, status: str,
        reason: str | None = None, task_id: str | None = None,
    ) -> bool: ...

    async def settle(
        self, owner_id: str, schedule_id: str, due_at: datetime, *, status: str, reason: str | None = None,
    ) -> bool:
        """End a ``claimed`` occurrence, keeping its task id. ``False`` when it is not claimed any more,
        so only one of the processes that saw it end counts it."""
        ...

    async def open_occurrences(self, *, limit: int, after: Occurrence | None = None) -> list[Occurrence]:
        """Every owner's ``claimed`` occurrences, oldest first: the other cross-owner read. ``after`` is the
        last one of the previous page, so rows that stay open never hide the ones behind them."""
        ...

    async def occurrences(self, owner_id: str, schedule_id: str, *, limit: int) -> list[Occurrence]:
        """Newest due time first."""
        ...
