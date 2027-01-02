"""In-memory :class:`~aura_core.ports.care.CareStore`: the same contract with real state, for the default test
suite and a local gateway. One process only, so a runner beside it would not see it."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any, Mapping, Sequence

from ..domain.care import CareFault, CareRun, CareSchedule, FaultState, RunState, SeenFault, Severity, new_fault_id
from ..domain.errors import ConflictError

__all__ = ["DAYS_KEPT", "InMemoryCareStore", "merge_days", "merged"]

#: How many days of counts a fault keeps.
DAYS_KEPT = 14
_SAMPLES = 3


def merge_days(days: Mapping[str, int], day: str, count: int, now: datetime) -> dict[str, int]:
    oldest = (now - timedelta(days=DAYS_KEPT - 1)).date().isoformat()
    added = {**days, day: int(days.get(day, 0)) + count}
    return {d: n for d, n in sorted(added.items()) if d >= oldest}


def merged(known: CareFault, seen: SeenFault, now: datetime) -> CareFault:
    """A fault seen again. Its newest samples come first; a gone one opens again and may be alerted again."""
    back = known.state == FaultState.GONE
    samples = tuple(dict.fromkeys(seen.samples + known.samples))[:_SAMPLES]
    days = merge_days(known.days, seen.last_at.date().isoformat(), seen.count, now)
    # By the rule's own level, so it rises one step in all, not one for each look.
    severity = Severity.after(seen.severity, len(days))
    return replace(
        known, title=seen.title, part=seen.part, samples=samples, count=known.count + seen.count,
        # Open, the worst it has been; back after it went, what it is now.
        severity=severity if back else Severity.worse(known.severity, severity),
        state=FaultState.OPEN if back else known.state, came_back=known.came_back or back,
        first_seen_at=min(known.first_seen_at, seen.first_at), last_seen_at=max(known.last_seen_at, seen.last_at),
        days=days,
        alerted_at=None if back or (known.severity != seen.severity == Severity.CRITICAL) else known.alerted_at,
        updated_at=now,
    )


def fresh(seen: SeenFault, now: datetime) -> CareFault:
    return CareFault(
        id=new_fault_id(), fingerprint=seen.fingerprint, kind=seen.kind, service=seen.service, title=seen.title,
        severity=seen.severity, state=FaultState.OPEN, count=seen.count, first_seen_at=seen.first_at,
        last_seen_at=seen.last_at, updated_at=now, samples=seen.samples[:_SAMPLES], part=seen.part,
        days=merge_days({}, seen.last_at.date().isoformat(), seen.count, now),
    )


class InMemoryCareStore:
    def __init__(self) -> None:
        self._schedules: dict[str, CareSchedule] = {}
        self._runs: dict[str, CareRun] = {}
        self._faults: dict[str, CareFault] = {}
        self._values: dict[str, dict[str, Any]] = {}

    async def schedule(self, job: str) -> CareSchedule | None:
        return self._schedules.get(job)

    async def save_schedule(self, schedule: CareSchedule, *, expected_updated_at: datetime | None) -> None:
        held = self._schedules.get(schedule.job)
        if (held.updated_at if held else None) != expected_updated_at:
            raise ConflictError("the schedule changed meanwhile", details={"reason": "stale"})
        self._schedules[schedule.job] = schedule

    async def advance_schedule(self, job: str, due_at: datetime, next_due_at: datetime | None) -> bool:
        held = self._schedules.get(job)
        if held is None or held.next_due_at != due_at:
            return False
        self._schedules[job] = replace(held, next_due_at=next_due_at)
        return True

    async def request_run(self, run: CareRun) -> tuple[CareRun, bool]:
        for held in self._runs.values():
            if held.job == run.job and held.state in RunState.OPEN:
                return held, False
        self._runs[run.id] = run
        return run, True

    async def claim_run(self, now: datetime) -> CareRun | None:
        queued = sorted((r for r in self._runs.values() if r.state == RunState.QUEUED), key=lambda r: r.requested_at)
        if not queued:
            return None
        run = replace(queued[0], state=RunState.RUNNING, started_at=now)
        self._runs[run.id] = run
        return run

    async def finish_run(self, run_id: str, *, state: str, summary: Mapping[str, Any], reason: str | None,
                         now: datetime) -> bool:
        held = self._runs.get(run_id)
        if held is None or held.state != RunState.RUNNING:
            return False
        self._runs[run_id] = replace(held, state=state, summary=dict(summary), reason=reason, finished_at=now)
        return True

    async def close_interrupted(self, started_before: datetime, now: datetime) -> int:
        stuck = [r for r in self._runs.values()
                 if r.state == RunState.RUNNING and r.started_at is not None and r.started_at < started_before]
        for run in stuck:
            self._runs[run.id] = replace(run, state=RunState.FAILED, reason="interrupted", finished_at=now)
        return len(stuck)

    async def runs(self, *, limit: int) -> list[CareRun]:
        return sorted(self._runs.values(), key=lambda r: (r.requested_at, r.id), reverse=True)[:limit]

    async def record_faults(self, seen: Sequence[SeenFault], now: datetime) -> Mapping[str, int]:
        opened = came_back = 0
        by_print = {f.fingerprint: f for f in self._faults.values()}
        for one in seen:
            known = by_print.get(one.fingerprint)
            if known is None:
                opened += 1
                fault = fresh(one, now)
            else:
                came_back += known.state == FaultState.GONE
                fault = merged(known, one, now)
            self._faults[fault.id] = by_print[one.fingerprint] = fault
        return {"opened": opened, "came_back": came_back}

    async def retire_quiet(self, last_seen_before: datetime, now: datetime) -> int:
        quiet = [f for f in self._faults.values() if f.state == FaultState.OPEN and f.last_seen_at < last_seen_before]
        for fault in quiet:
            self._faults[fault.id] = replace(fault, state=FaultState.GONE, updated_at=now)
        return len(quiet)

    async def retire_others(self, kind: str, keep: Sequence[str], now: datetime) -> int:
        others = [f for f in self._faults.values()
                  if f.state == FaultState.OPEN and f.kind == kind and f.fingerprint not in keep]
        for fault in others:
            self._faults[fault.id] = replace(fault, state=FaultState.GONE, updated_at=now)
        return len(others)

    async def faults(self, *, state: str | None, limit: int) -> list[CareFault]:
        rows = [f for f in self._faults.values() if state is None or f.state == state]
        rows.sort(key=lambda f: (Severity.ALL.index(f.severity), -f.last_seen_at.timestamp(), f.id))
        return rows[:limit]

    async def decide_fault(self, fault_id: str, *, state: str, by: str, reason: str | None,
                           now: datetime) -> CareFault | None:
        held = self._faults.get(fault_id)
        if held is None:
            return None
        self._faults[fault_id] = replace(held, state=state, decided_by=by, decided_at=now, reason=reason, updated_at=now)
        return self._faults[fault_id]

    async def unalerted(self, severity: str, *, limit: int) -> list[CareFault]:
        rows = await self.faults(state=FaultState.OPEN, limit=len(self._faults) or 1)
        return [f for f in rows if f.severity == severity and f.alerted_at is None][:limit]

    async def mark_alerted(self, fault_id: str, now: datetime) -> bool:
        held = self._faults.get(fault_id)
        if held is None or held.alerted_at is not None:
            return False
        self._faults[fault_id] = replace(held, alerted_at=now)
        return True

    async def value(self, key: str) -> Mapping[str, Any] | None:
        return self._values.get(key)

    async def put_value(self, key: str, value: Mapping[str, Any], now: datetime) -> None:
        self._values[key] = dict(value)

    async def prune(self, *, runs_before: datetime, samples_before: datetime) -> None:
        self._runs = {k: r for k, r in self._runs.items() if r.state in RunState.OPEN or r.requested_at >= runs_before}
        for fault in list(self._faults.values()):
            if fault.samples and fault.last_seen_at < samples_before:
                self._faults[fault.id] = replace(fault, samples=())
