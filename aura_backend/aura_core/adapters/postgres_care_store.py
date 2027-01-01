"""Postgres :class:`~aura_core.ports.care.CareStore` (ADR-093).

Tables owned by Alembic revision 0074; no DDL here, and no other module names them. The gateway and the runner are
two processes that meet only in these tables: a partial unique index keeps one open run for each job, and
``FOR UPDATE SKIP LOCKED`` gives a queued run to one runner.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Mapping, Sequence

from ..domain.agent_schedules import ScheduleRule
from ..domain.care import CareFault, CareRun, CareSchedule, FaultState, SeenFault
from ..domain.errors import ConflictError
from .care_store import fresh, merged
from .postgres_store import PostgresPool

__all__ = ["PostgresCareStore"]

_SCHEDULE = "job, interval_minutes, times, weekdays, timezone, paused, next_due_at, updated_at, updated_by"
_RUN = ("id, job, run_trigger, state, requested_at, requested_by, started_at, finished_at, summary::text AS summary, "
        "reason")
_FAULT = ("id, fingerprint, kind, service, title, severity, state, seen_count, first_seen_at, last_seen_at, updated_at, "
          "samples, part, days::text AS days, came_back, reason, decided_by, decided_at, alerted_at")
_SEVERITY_ORDER = "array_position(ARRAY['critical','high','medium','low'], severity)"


def _schedule(r: Any) -> CareSchedule:
    rule = (ScheduleRule.every(r["interval_minutes"]) if r["interval_minutes"] is not None
            else ScheduleRule.calendar(r["times"], r["weekdays"]))
    return CareSchedule(job=r["job"], rule=rule, timezone=r["timezone"], paused=r["paused"],
                        next_due_at=r["next_due_at"], updated_at=r["updated_at"], updated_by=r["updated_by"])


def _run(r: Any) -> CareRun:
    return CareRun(
        id=r["id"], job=r["job"], trigger=r["run_trigger"], state=r["state"], requested_at=r["requested_at"],
        requested_by=r["requested_by"], started_at=r["started_at"], finished_at=r["finished_at"],
        summary=json.loads(r["summary"]), reason=r["reason"])


def _fault(r: Any) -> CareFault:
    return CareFault(
        id=r["id"], fingerprint=r["fingerprint"], kind=r["kind"], service=r["service"], title=r["title"],
        severity=r["severity"], state=r["state"], count=r["seen_count"], first_seen_at=r["first_seen_at"],
        last_seen_at=r["last_seen_at"], updated_at=r["updated_at"], samples=tuple(r["samples"]), part=r["part"],
        days=json.loads(r["days"]), came_back=r["came_back"], reason=r["reason"], decided_by=r["decided_by"],
        decided_at=r["decided_at"], alerted_at=r["alerted_at"])


class PostgresCareStore:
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

    async def schedule(self, job: str) -> CareSchedule | None:
        rows = await self._fetch(f"SELECT {_SCHEDULE} FROM aura_care_schedules WHERE job = $1", job)
        return _schedule(rows[0]) if rows else None

    async def save_schedule(self, schedule: CareSchedule, *, expected_updated_at: datetime | None) -> None:
        s = schedule
        values = (s.job, s.rule.interval_minutes, list(s.rule.times), list(s.rule.weekdays), s.timezone, s.paused,
                  s.next_due_at, s.updated_at, s.updated_by)
        if expected_updated_at is None:
            touched = await self._execute(
                f"INSERT INTO aura_care_schedules ({_SCHEDULE}) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9) "
                "ON CONFLICT (job) DO NOTHING", *values)
        else:
            touched = await self._execute(
                "UPDATE aura_care_schedules SET interval_minutes = $2, times = $3, weekdays = $4, timezone = $5, "
                "paused = $6, next_due_at = $7, updated_at = $8, updated_by = $9 WHERE job = $1 AND updated_at = $10",
                *values, expected_updated_at)
        if not touched:
            raise ConflictError("the schedule changed meanwhile", details={"reason": "stale"})

    async def advance_schedule(self, job: str, due_at: datetime, next_due_at: datetime | None) -> bool:
        return bool(await self._execute(
            "UPDATE aura_care_schedules SET next_due_at = $3 WHERE job = $1 AND next_due_at = $2",
            job, due_at, next_due_at))

    async def request_run(self, run: CareRun) -> tuple[CareRun, bool]:
        for _ in range(3):  # the open run may end between the insert it blocked and the read
            touched = await self._execute(
                "INSERT INTO aura_care_runs (id, job, run_trigger, state, requested_at, requested_by) "
                "VALUES ($1,$2,$3,'queued',$4,$5) ON CONFLICT (job) WHERE state IN ('queued','running') DO NOTHING",
                run.id, run.job, run.trigger, run.requested_at, run.requested_by)
            if touched:
                return run, True
            rows = await self._fetch(
                f"SELECT {_RUN} FROM aura_care_runs WHERE job = $1 AND state IN ('queued','running')", run.job)
            if rows:
                return _run(rows[0]), False
        raise ConflictError("another run is starting; try again")

    async def claim_run(self, now: datetime) -> CareRun | None:
        rows = await self._fetch(
            "UPDATE aura_care_runs SET state = 'running', started_at = $1 WHERE id = ("
            "SELECT id FROM aura_care_runs WHERE state = 'queued' ORDER BY requested_at, id LIMIT 1 "
            f"FOR UPDATE SKIP LOCKED) RETURNING {_RUN}", now)
        return _run(rows[0]) if rows else None

    async def finish_run(self, run_id: str, *, state: str, summary: Mapping[str, Any], reason: str | None,
                         now: datetime) -> bool:
        return bool(await self._execute(
            "UPDATE aura_care_runs SET state = $2, summary = $3::jsonb, reason = $4, finished_at = $5 "
            "WHERE id = $1 AND state = 'running'", run_id, state, json.dumps(dict(summary)), reason, now))

    async def close_interrupted(self, started_before: datetime, now: datetime) -> int:
        return await self._execute(
            "UPDATE aura_care_runs SET state = 'failed', reason = 'interrupted', finished_at = $2 "
            "WHERE state = 'running' AND started_at < $1", started_before, now)

    async def runs(self, *, limit: int) -> list[CareRun]:
        rows = await self._fetch(
            f"SELECT {_RUN} FROM aura_care_runs ORDER BY requested_at DESC, id DESC LIMIT $1", limit)
        return [_run(r) for r in rows]

    async def record_faults(self, seen: Sequence[SeenFault], now: datetime) -> Mapping[str, int]:
        opened = came_back = 0
        if not seen:
            return {"opened": 0, "came_back": 0}
        pool = await self._pool._get_pool()
        async with pool.acquire() as conn:
            async with conn.transaction():
                # The run and the alarm both write here; one at a time, so neither loses the other's count.
                await conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('aura-care-faults', 0))")
                rows = await conn.fetch(
                    f"SELECT {_FAULT} FROM aura_care_faults WHERE fingerprint = ANY($1::text[]) FOR UPDATE",
                    [s.fingerprint for s in seen])
                known = {r["fingerprint"]: _fault(r) for r in rows}
                for one in seen:
                    held = known.get(one.fingerprint)
                    if held is None:
                        opened += 1
                        fault = fresh(one, now)
                    else:
                        came_back += held.state == FaultState.GONE
                        fault = merged(held, one, now)
                    known[one.fingerprint] = fault
                await conn.executemany(
                    "INSERT INTO aura_care_faults (id, fingerprint, kind, service, title, severity, state, seen_count, "
                    "first_seen_at, last_seen_at, updated_at, samples, part, days, came_back, alerted_at) "
                    "VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14::jsonb,$15,$16) "
                    "ON CONFLICT (fingerprint) DO UPDATE SET title = EXCLUDED.title, severity = EXCLUDED.severity, "
                    "state = EXCLUDED.state, seen_count = EXCLUDED.seen_count, "
                    "first_seen_at = EXCLUDED.first_seen_at, last_seen_at = EXCLUDED.last_seen_at, "
                    "updated_at = EXCLUDED.updated_at, samples = EXCLUDED.samples, part = EXCLUDED.part, "
                    "days = EXCLUDED.days, came_back = EXCLUDED.came_back, alerted_at = EXCLUDED.alerted_at",
                    [(f.id, f.fingerprint, f.kind, f.service, f.title, f.severity, f.state, f.count, f.first_seen_at,
                      f.last_seen_at, f.updated_at, list(f.samples), f.part, json.dumps(dict(f.days)), f.came_back,
                      f.alerted_at) for f in (known[s.fingerprint] for s in seen)])
        return {"opened": opened, "came_back": came_back}

    async def retire_quiet(self, last_seen_before: datetime, now: datetime) -> int:
        return await self._execute(
            "UPDATE aura_care_faults SET state = 'gone', updated_at = $2 WHERE state = 'open' AND last_seen_at < $1",
            last_seen_before, now)

    async def retire_others(self, kind: str, keep: Sequence[str], now: datetime) -> int:
        return await self._execute(
            "UPDATE aura_care_faults SET state = 'gone', updated_at = $3 WHERE state = 'open' AND kind = $1 "
            "AND fingerprint <> ALL($2::text[])", kind, list(keep), now)

    async def faults(self, *, state: str | None, limit: int) -> list[CareFault]:
        rows = await self._fetch(
            f"SELECT {_FAULT} FROM aura_care_faults WHERE ($1::text IS NULL OR state = $1) "
            f"ORDER BY {_SEVERITY_ORDER}, last_seen_at DESC, id LIMIT $2", state, limit)
        return [_fault(r) for r in rows]

    async def decide_fault(self, fault_id: str, *, state: str, by: str, reason: str | None,
                           now: datetime) -> CareFault | None:
        rows = await self._fetch(
            "UPDATE aura_care_faults SET state = $2, decided_by = $3, reason = $4, decided_at = $5, updated_at = $5 "
            f"WHERE id = $1 RETURNING {_FAULT}", fault_id, state, by, reason, now)
        return _fault(rows[0]) if rows else None

    async def unalerted(self, severity: str, *, limit: int) -> list[CareFault]:
        rows = await self._fetch(
            f"SELECT {_FAULT} FROM aura_care_faults WHERE state = 'open' AND severity = $1 AND alerted_at IS NULL "
            "ORDER BY last_seen_at DESC, id LIMIT $2", severity, limit)
        return [_fault(r) for r in rows]

    async def mark_alerted(self, fault_id: str, now: datetime) -> bool:
        return bool(await self._execute(
            "UPDATE aura_care_faults SET alerted_at = $2 WHERE id = $1 AND alerted_at IS NULL", fault_id, now))

    async def value(self, key: str) -> Mapping[str, Any] | None:
        rows = await self._fetch("SELECT value::text AS value FROM aura_care_state WHERE key = $1", key)
        return json.loads(rows[0]["value"]) if rows else None

    async def put_value(self, key: str, value: Mapping[str, Any], now: datetime) -> None:
        await self._execute(
            "INSERT INTO aura_care_state (key, value, updated_at) VALUES ($1, $2::jsonb, $3) "
            "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = EXCLUDED.updated_at",
            key, json.dumps(dict(value)), now)

    async def prune(self, *, runs_before: datetime, samples_before: datetime) -> None:
        await self._execute(
            "DELETE FROM aura_care_runs WHERE state IN ('succeeded','failed') AND requested_at < $1", runs_before)
        await self._execute(
            "UPDATE aura_care_faults SET samples = '{}' WHERE last_seen_at < $1 AND samples <> '{}'", samples_before)
