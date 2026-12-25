"""Postgres :class:`~aura_core.ports.agent_schedules.AgentScheduleStore` (KAN-284).

Tables owned by Alembic revision 0070; no DDL here, and no other module names them. The primary key
``(schedule_id, due_at)`` is what lets two beats, or two gateway workers, fire one occurrence once.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..domain.agent_schedules import AgentSchedule, Occurrence, ScheduleRule
from ..domain.errors import ConflictError
from .postgres_store import PostgresPool

__all__ = ["PostgresAgentScheduleStore"]

_COLS = ("id, owner_id, agent_ref, prompt, interval_minutes, times, weekdays, timezone, state, "
         "pause_reason, consecutive_failures, next_due_at, end_at, created_at, updated_at")
_OCC = "schedule_id, owner_id, due_at, created_at, status, reason, task_id"


def _values(s: AgentSchedule) -> tuple[Any, ...]:
    return (s.id, s.owner_id, s.agent_ref, s.prompt, s.rule.interval_minutes, list(s.rule.times),
            list(s.rule.weekdays), s.timezone, s.state, s.pause_reason, s.consecutive_failures,
            s.next_due_at, s.end_at, s.created_at, s.updated_at)


def _schedule(row: Any) -> AgentSchedule:
    rule = (ScheduleRule.every(row["interval_minutes"]) if row["interval_minutes"] is not None
            else ScheduleRule.calendar(row["times"], row["weekdays"]))
    return AgentSchedule(
        id=row["id"], owner_id=row["owner_id"], agent_ref=row["agent_ref"], prompt=row["prompt"], rule=rule,
        timezone=row["timezone"], state=row["state"], pause_reason=row["pause_reason"],
        consecutive_failures=row["consecutive_failures"], next_due_at=row["next_due_at"], end_at=row["end_at"],
        created_at=row["created_at"], updated_at=row["updated_at"],
    )


def _occurrence(row: Any) -> Occurrence:
    return Occurrence(
        schedule_id=row["schedule_id"], owner_id=row["owner_id"], due_at=row["due_at"],
        created_at=row["created_at"], status=row["status"], reason=row["reason"], task_id=row["task_id"],
    )


class PostgresAgentScheduleStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def _fetch(self, sql: str, *args: Any) -> list[Any]:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            return await conn.fetch(sql, *args)

    async def _execute(self, sql: str, *args: Any) -> int:
        """The number of rows the statement touched."""
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            status = await conn.execute(sql, *args)
        return int(status.rsplit(" ", 1)[-1])

    async def create(self, schedule: AgentSchedule, *, limit: int | None = None) -> None:
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                if limit is not None:
                    # One person's creates queue here, so two cannot both slip under the limit.
                    await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended($1, 0))",
                                       f"agentsched:{schedule.owner_id}")
                    held = await conn.fetchval(
                        "SELECT count(*) FROM aura_agent_schedules WHERE owner_id = $1", schedule.owner_id)
                    if int(held) >= limit:
                        raise ConflictError("you already have the most schedules you may have",
                                            details={"limit": limit})
                await conn.execute(
                    f"INSERT INTO aura_agent_schedules ({_COLS}) "
                    "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)", *_values(schedule))

    async def get(self, owner_id: str, schedule_id: str) -> AgentSchedule | None:
        rows = await self._fetch(
            f"SELECT {_COLS} FROM aura_agent_schedules WHERE id = $1 AND owner_id = $2", schedule_id, owner_id)
        return _schedule(rows[0]) if rows else None

    async def list_for_agent(self, owner_id: str, agent_ref: str) -> list[AgentSchedule]:
        rows = await self._fetch(
            f"SELECT {_COLS} FROM aura_agent_schedules WHERE owner_id = $1 AND agent_ref = $2 "
            "ORDER BY created_at, id", owner_id, agent_ref)
        return [_schedule(r) for r in rows]

    async def list_for_owner(self, owner_id: str) -> list[AgentSchedule]:
        rows = await self._fetch(
            f"SELECT {_COLS} FROM aura_agent_schedules WHERE owner_id = $1 ORDER BY created_at, id", owner_id)
        return [_schedule(r) for r in rows]

    async def save(self, schedule: AgentSchedule, *, expected_updated_at: datetime) -> None:
        touched = await self._execute(
            "UPDATE aura_agent_schedules SET agent_ref = $3, prompt = $4, interval_minutes = $5, times = $6, "
            "weekdays = $7, timezone = $8, state = $9, pause_reason = $10, consecutive_failures = $11, "
            "next_due_at = $12, end_at = $13, created_at = $14, updated_at = $15 "
            "WHERE id = $1 AND owner_id = $2 AND updated_at = $16", *_values(schedule), expected_updated_at)
        if not touched:
            raise ConflictError("the schedule changed meanwhile", details={"reason": "stale"})

    async def delete(self, owner_id: str, schedule_id: str) -> bool:
        return bool(await self._execute(
            "DELETE FROM aura_agent_schedules WHERE id = $1 AND owner_id = $2", schedule_id, owner_id))

    async def delete_all_for_owner(self, owner_id: str) -> int:
        return await self._execute("DELETE FROM aura_agent_schedules WHERE owner_id = $1", owner_id)

    async def due(self, now: datetime, *, limit: int) -> list[AgentSchedule]:
        rows = await self._fetch(
            f"SELECT {_COLS} FROM aura_agent_schedules WHERE state = 'active' AND next_due_at <= $1 "
            "ORDER BY next_due_at, id LIMIT $2", now, limit)
        return [_schedule(r) for r in rows]

    async def claim(self, occurrence: Occurrence) -> bool:
        return bool(await self._execute(
            f"INSERT INTO aura_agent_schedule_occurrences ({_OCC}) "
            # FOR KEY SHARE: a delete in flight makes this wait, then find no row, instead of a
            # foreign-key error.
            "SELECT $1, $2, $3::timestamptz, $4::timestamptz, $5, $6, $7 FROM aura_agent_schedules "
            "WHERE id = $1 AND owner_id = $2 FOR KEY SHARE "
            "ON CONFLICT (schedule_id, due_at) DO NOTHING",
            occurrence.schedule_id, occurrence.owner_id, occurrence.due_at, occurrence.created_at,
            occurrence.status, occurrence.reason, occurrence.task_id))

    async def finish(
        self, owner_id: str, schedule_id: str, due_at: datetime, *, status: str,
        reason: str | None = None, task_id: str | None = None,
    ) -> bool:
        return bool(await self._execute(
            "UPDATE aura_agent_schedule_occurrences SET status = $4, reason = $5, task_id = $6 "
            "WHERE owner_id = $1 AND schedule_id = $2 AND due_at = $3",
            owner_id, schedule_id, due_at, status, reason, task_id))

    async def settle(
        self, owner_id: str, schedule_id: str, due_at: datetime, *, status: str, reason: str | None = None,
    ) -> bool:
        return bool(await self._execute(
            "UPDATE aura_agent_schedule_occurrences SET status = $4, reason = $5 "
            "WHERE owner_id = $1 AND schedule_id = $2 AND due_at = $3 AND status = 'claimed'",
            owner_id, schedule_id, due_at, status, reason))

    async def open_occurrences(self, *, limit: int, after: Occurrence | None = None) -> list[Occurrence]:
        past = "" if after is None else "AND (created_at, schedule_id, due_at) > ($2, $3, $4) "
        rows = await self._fetch(
            f"SELECT {_OCC} FROM aura_agent_schedule_occurrences WHERE status = 'claimed' {past}"
            "ORDER BY created_at, schedule_id, due_at LIMIT $1", limit,
            *(() if after is None else (after.created_at, after.schedule_id, after.due_at)))
        return [_occurrence(r) for r in rows]

    async def occurrences(self, owner_id: str, schedule_id: str, *, limit: int) -> list[Occurrence]:
        rows = await self._fetch(
            f"SELECT {_OCC} FROM aura_agent_schedule_occurrences WHERE owner_id = $1 AND schedule_id = $2 "
            "ORDER BY due_at DESC LIMIT $3", owner_id, schedule_id, limit)
        return [_occurrence(r) for r in rows]
