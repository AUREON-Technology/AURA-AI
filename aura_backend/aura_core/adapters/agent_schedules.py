"""In-memory :class:`~aura_core.ports.agent_schedules.AgentScheduleStore` (KAN-284)."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from ..domain.agent_schedules import AgentSchedule, Occurrence, OccurrenceStatus, ScheduleState
from ..domain.errors import ConflictError

__all__ = ["InMemoryAgentScheduleStore"]


class InMemoryAgentScheduleStore:
    def __init__(self) -> None:
        self._schedules: dict[str, AgentSchedule] = {}
        self._occurrences: dict[tuple[str, datetime], Occurrence] = {}

    def _owned(self, owner_id: str, schedule_id: str) -> AgentSchedule | None:
        found = self._schedules.get(schedule_id)
        return found if found is not None and found.owner_id == owner_id else None

    async def create(self, schedule: AgentSchedule, *, limit: int | None = None) -> None:
        if limit is not None and len(await self.list_for_owner(schedule.owner_id)) >= limit:
            raise ConflictError("you already have the most schedules you may have", details={"limit": limit})
        self._schedules[schedule.id] = schedule

    async def get(self, owner_id: str, schedule_id: str) -> AgentSchedule | None:
        return self._owned(owner_id, schedule_id)

    async def list_for_agent(self, owner_id: str, agent_ref: str) -> list[AgentSchedule]:
        return [s for s in await self.list_for_owner(owner_id) if s.agent_ref == agent_ref]

    async def list_for_owner(self, owner_id: str) -> list[AgentSchedule]:
        mine = [s for s in self._schedules.values() if s.owner_id == owner_id]
        return sorted(mine, key=lambda s: (s.created_at, s.id))

    async def save(self, schedule: AgentSchedule, *, expected_updated_at: datetime) -> None:
        stored = self._owned(schedule.owner_id, schedule.id)
        if stored is None or stored.updated_at != expected_updated_at:
            raise ConflictError("the schedule changed meanwhile", details={"reason": "stale"})
        self._schedules[schedule.id] = schedule

    async def delete(self, owner_id: str, schedule_id: str) -> bool:
        if self._owned(owner_id, schedule_id) is None:
            return False
        del self._schedules[schedule_id]
        for key in [k for k in self._occurrences if k[0] == schedule_id]:
            del self._occurrences[key]
        return True

    async def delete_all_for_owner(self, owner_id: str) -> int:
        mine = [s.id for s in await self.list_for_owner(owner_id)]
        for schedule_id in mine:
            await self.delete(owner_id, schedule_id)
        return len(mine)

    async def due(self, now: datetime, *, limit: int) -> list[AgentSchedule]:
        found = [s for s in self._schedules.values()
                 if s.state == ScheduleState.ACTIVE and s.next_due_at is not None and s.next_due_at <= now]
        return sorted(found, key=lambda s: (s.next_due_at, s.id))[:limit]

    async def claim(self, occurrence: Occurrence) -> bool:
        key = (occurrence.schedule_id, occurrence.due_at)
        if self._owned(occurrence.owner_id, occurrence.schedule_id) is None or key in self._occurrences:
            return False
        self._occurrences[key] = occurrence
        return True

    async def finish(
        self, owner_id: str, schedule_id: str, due_at: datetime, *, status: str,
        reason: str | None = None, task_id: str | None = None,
    ) -> bool:
        found = self._occurrences.get((schedule_id, due_at))
        if found is None or found.owner_id != owner_id:
            return False
        self._occurrences[(schedule_id, due_at)] = replace(found, status=status, reason=reason, task_id=task_id)
        return True

    async def settle(
        self, owner_id: str, schedule_id: str, due_at: datetime, *, status: str, reason: str | None = None,
    ) -> bool:
        found = self._occurrences.get((schedule_id, due_at))
        if found is None or found.owner_id != owner_id or found.status != OccurrenceStatus.CLAIMED:
            return False
        self._occurrences[(schedule_id, due_at)] = replace(found, status=status, reason=reason)
        return True

    async def open_occurrences(self, *, limit: int, after: Occurrence | None = None) -> list[Occurrence]:
        def key(o: Occurrence) -> tuple:
            return (o.created_at, o.schedule_id, o.due_at)

        claimed = [o for o in self._occurrences.values()
                   if o.status == OccurrenceStatus.CLAIMED and (after is None or key(o) > key(after))]
        return sorted(claimed, key=key)[:limit]

    async def occurrences(self, owner_id: str, schedule_id: str, *, limit: int) -> list[Occurrence]:
        mine = [o for o in self._occurrences.values()
                if o.schedule_id == schedule_id and o.owner_id == owner_id]
        return sorted(mine, key=lambda o: o.due_at, reverse=True)[:limit]
