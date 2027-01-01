"""The console's side of system care: schedule, buttons, faults, map and alerts (ADR-093).

It starts nothing itself. A button leaves a request in the store, and the runner, a process of its own, takes it.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Mapping

from ..domain.agent_schedules import ScheduleRule
from ..domain.care import (
    MAX_REASON_CHARS, CareFault, CareJob, CareRun, CareSchedule, FaultKind, FaultState, RunState, RunTrigger, Severity,
    default_schedule, new_run_id, upcoming,
)
from ..domain.errors import ConflictError, NotFoundError, ValidationError
from ..ports.care import CareStore
from .findings import RAN
from .known import describe, note_words
from .parts import MODULES

__all__ = ["ALERT_TICK_S", "CareAlerts", "CareService", "RUNNER_QUIET_AFTER", "RUNNER_KEY", "MAP_KEY",
           "RULES_KEY", "WATCHERS_KEY"]

logger = logging.getLogger("aura.care")

RUNNER_KEY, MAP_KEY, WATCHERS_KEY, RULES_KEY = "runner", "map", "watchers", "rules"
#: A runner that has not reported for this long is not running.
RUNNER_QUIET_AFTER = timedelta(minutes=5)
ALERT_TICK_S = 60.0
_MAX_WATCHERS = 20


class CareService:
    def __init__(self, store: CareStore, clock: Any, *, enabled: bool) -> None:
        self._store = store
        self._clock = clock
        self._enabled = enabled

    async def _schedule(self, job: str) -> tuple[CareSchedule, bool]:
        stored = await self._store.schedule(job)
        return (stored, True) if stored is not None else (default_schedule(job, self._clock.now()), False)

    def _job(self, job: str) -> str:
        if job not in CareJob.BUILT:
            raise ValidationError("this job is not built yet" if job in CareJob.ALL else "unknown job",
                                  details={"field": "job"})
        return job

    async def runner(self) -> dict[str, Any]:
        """``off`` (not switched on), ``never`` (no runner has reported), ``quiet`` (it stopped) or ``ok``."""
        seen = await self._store.value(RUNNER_KEY)
        at = _time(seen.get("at")) if seen else None
        if not self._enabled:
            state = "off"
        elif at is None:
            state = "never"
        else:
            state = "ok" if self._clock.now() - at <= RUNNER_QUIET_AFTER else "quiet"
        return {"state": state, "last_seen_at": at.isoformat() if at else None,
                "sources": list(seen.get("sources") or []) if seen else []}

    async def overview(self, user_id: str) -> dict[str, Any]:
        schedule, _ = await self._schedule(CareJob.ANALYSIS)
        runs = await self._store.runs(limit=20)
        open_faults = await self._store.faults(state=FaultState.OPEN, limit=500)
        now = self._clock.now()
        return {
            "runner": await self.runner(),
            "schedule": schedule_payload(schedule, now),
            "current": next((run_payload(r) for r in runs if r.state in RunState.OPEN), None),
            "last": next((run_payload(r) for r in runs if r.state not in RunState.OPEN), None),
            "open": {s: sum(f.severity == s for f in open_faults) for s in Severity.ALL},
            "alerts_on": user_id in await self._watchers(),
        }

    async def set_schedule(self, job: str, rule: ScheduleRule, timezone: str, *, by: str,
                           expected: datetime | None) -> dict[str, Any]:
        """``expected`` is the ``updated_at`` the editor saw, so two people never overwrite each other unseen."""
        current, stored = await self._schedule(self._job(job))
        now = self._clock.now()
        if stored and expected != current.updated_at:
            raise ConflictError("the schedule changed meanwhile", details={"reason": "stale"})
        changed = CareSchedule(job=job, rule=rule, timezone=timezone, updated_at=now, paused=current.paused,
                               updated_by=by).advanced(now)
        await self._store.save_schedule(changed, expected_updated_at=current.updated_at if stored else None)
        return schedule_payload(changed, now)

    async def set_paused(self, job: str, paused: bool, *, by: str) -> dict[str, Any]:
        current, stored = await self._schedule(self._job(job))
        now = self._clock.now()
        # The rule keeps counting from when it was set, so only ``updated_at`` of an interval moves with a resume.
        changed = current.with_(paused=paused, updated_by=by, updated_at=now).advanced(now)
        await self._store.save_schedule(changed, expected_updated_at=current.updated_at if stored else None)
        return schedule_payload(changed, now)

    def preview(self, rule: ScheduleRule, timezone: str) -> list[str]:
        now = self._clock.now()
        return [t.isoformat() for t in upcoming(rule, timezone, now=now, anchor=now)]

    async def start(self, job: str, *, by: str) -> tuple[dict[str, Any], bool]:
        """The button. ``False`` when a run of this job was already waiting or running."""
        self._job(job)
        state = (await self.runner())["state"]
        if state == "off":
            raise ConflictError("system care is not switched on", details={"reason": "off"})
        if state != "ok":
            # Accepting it would leave a request nobody takes, and a page that says "waiting" for ever.
            raise ConflictError("the system care runner is not running", details={"reason": "runner"})
        run, created = await self._store.request_run(CareRun(
            id=new_run_id(), job=job, trigger=RunTrigger.BUTTON, state=RunState.QUEUED,
            requested_at=self._clock.now(), requested_by=by))
        return run_payload(run), created

    async def runs(self, limit: int) -> list[dict[str, Any]]:
        return [run_payload(r) for r in await self._store.runs(limit=limit)]

    async def faults(self, state: str | None, limit: int) -> list[dict[str, Any]]:
        if state is not None and state not in FaultState.ALL:
            raise ValidationError("unknown state", details={"field": "state"})
        return [fault_payload(f) for f in await self._store.faults(state=state, limit=limit)]

    async def notes(self) -> dict[str, Any]:
        """The lines the last finished look took for harmless, with the written reason of each."""
        last = next((r for r in await self._store.runs(limit=20) if r.state == RunState.SUCCEEDED), None)
        found = []
        for note in (last.summary.get("notes") or []) if last else []:
            words = note_words(str(note.get("key")))
            if words is not None:  # an entry taken out of the code since then has nothing left to say
                found.append({"key": note["key"], "service": note["service"], "count": note["count"],
                              "name": dict(words[0]), "reason": dict(words[1])})
        return {"notes": found, "notes_at": _iso(last.finished_at) if last else None}

    async def decide(self, fault_id: str, *, aside: bool, by: str, reason: str | None) -> dict[str, Any]:
        reason = (reason or "").strip() or None
        if reason is not None and len(reason) > MAX_REASON_CHARS:
            raise ValidationError(f"a reason is at most {MAX_REASON_CHARS} characters", details={"field": "reason"})
        fault = await self._store.decide_fault(
            fault_id, state=FaultState.SET_ASIDE if aside else FaultState.OPEN, by=by,
            reason=reason if aside else None, now=self._clock.now())
        if fault is None:
            raise NotFoundError("no such fault")
        return fault_payload(fault)

    async def map(self) -> dict[str, Any]:
        """Every module and part, with what the runner last saw of its files. No part has been checked yet: that
        starts with Upgrade & Improve."""
        seen = await self._store.value(MAP_KEY) or {}
        parts: Mapping[str, Any] = seen.get("parts") or {}
        faults = await self._store.faults(state=FaultState.OPEN, limit=500)
        return {
            "commit": seen.get("commit"), "read_at": seen.get("read_at"),
            "unplaced": list(seen.get("unplaced") or []), "unplaced_count": int(seen.get("unplaced_count") or 0),
            "modules": [{
                "key": m.key, "name": {"en": m.name, "ar": m.name_ar},
                "parts": [{
                    "key": p.key, "name": {"en": p.name, "ar": p.name_ar},
                    "files": (parts.get(p.key) or {}).get("files"),
                    "changed_at": (parts.get(p.key) or {}).get("changed_at"),
                    "checked_at": None,
                    "open_faults": sum(f.part == p.key for f in faults),
                } for p in m.parts],
            } for m in MODULES],
        }

    async def _watchers(self) -> list[str]:
        return [str(u) for u in ((await self._store.value(WATCHERS_KEY)) or {}).get("users") or []]

    async def set_alerts(self, user_id: str, on: bool) -> bool:
        """Whether this SuperAdmin's phone is told about a critical fault."""
        users = [u for u in await self._watchers() if u != user_id]
        if on:
            if len(users) >= _MAX_WATCHERS:
                raise ConflictError("too many people get these alerts already")
            users.append(user_id)
        await self._store.put_value(WATCHERS_KEY, {"users": users}, self._clock.now())
        return on


class CareAlerts:
    """Tells the SuperAdmins who asked for it that a critical fault opened.

    Runs in the gateway, like the task reminders, because the gateway holds the key that sends to phones. When the
    gateway itself is down nothing can be sent from here; the platform's own uptime alert covers that.
    """

    def __init__(self, store: CareStore, push: Any, clock: Any) -> None:
        self._store = store
        self._push = push
        self._clock = clock

    async def tick(self) -> int:
        sent = 0
        for fault in await self._store.unalerted(Severity.CRITICAL, limit=20):
            users = [str(u) for u in ((await self._store.value(WATCHERS_KEY)) or {}).get("users") or []]
            if not users:
                return sent
            if await self._store.mark_alerted(fault.id, self._clock.now()):
                await asyncio.gather(*(self._push.notify_care_critical(u, fault_id=fault.id) for u in users))
                sent += 1
        return sent

    async def run(self, interval_s: float = ALERT_TICK_S) -> None:
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 -- the store may be briefly unavailable
                logger.warning("the look for critical faults failed", exc_info=True)
            await asyncio.sleep(interval_s)


def _time(value: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def schedule_payload(s: CareSchedule, now: datetime) -> dict[str, Any]:
    return {
        "job": s.job, "interval_minutes": s.rule.interval_minutes, "times": list(s.rule.times),
        "weekdays": list(s.rule.weekdays), "timezone": s.timezone, "paused": s.paused,
        "next_runs": [] if s.paused else [
            t.isoformat() for t in upcoming(s.rule, s.timezone, now=now, anchor=s.updated_at)],
        "updated_at": s.updated_at.isoformat(), "updated_by": s.updated_by,
    }


def run_payload(r: CareRun) -> dict[str, Any]:
    return {
        "id": r.id, "job": r.job, "trigger": r.trigger, "state": r.state, "requested_at": r.requested_at.isoformat(),
        "requested_by": r.requested_by, "started_at": _iso(r.started_at), "finished_at": _iso(r.finished_at),
        "summary": dict(r.summary), "reason": r.reason,
    }


def fault_payload(f: CareFault) -> dict[str, Any]:
    known = describe(f)
    ran = next((s[len(RAN):] for s in f.samples if s.startswith(RAN)), None) if f.kind == FaultKind.CHECK else None
    return {
        "name": dict(known[0]) if known else None, "meaning": dict(known[1]) if known and known[1] else None,
        "ran_at": ran,
        "id": f.id, "kind": f.kind, "service": f.service, "title": f.title, "severity": f.severity, "state": f.state,
        "count": f.count, "first_seen_at": f.first_seen_at.isoformat(), "last_seen_at": f.last_seen_at.isoformat(),
        "samples": [] if f.kind == FaultKind.CHECK else list(f.samples), "part": f.part, "days": dict(f.days), "came_back": f.came_back,
        "reason": f.reason, "decided_by": f.decided_by, "decided_at": _iso(f.decided_at),
    }
