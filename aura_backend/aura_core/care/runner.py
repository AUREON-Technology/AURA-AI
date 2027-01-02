"""The process that looks (ADR-093): ``care_service.py`` runs it beside the gateway, as a service of its own.

Each beat it reports that it is alive, starts what is due or was asked for, one look at a time, and every five
minutes asks whether AURA answers. It reads and it writes its own four tables. It has no model, no tool, no kernel
and no key that could change anything in AURA.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Mapping, Sequence

from ..domain.care import (
    CareJob, CareRun, CareSchedule, FaultKind, FaultState, Observation, RunState, RunTrigger, SeenFault, Severity,
    default_schedule, new_run_id,
)
from ..domain.errors import ConflictError
from ..ports.care import CareSource, CareStore
from .findings import RULES, find, find_faults
from .parts import snapshot
from .service import MAP_KEY, RULES_KEY, RUNNER_KEY
from .words import Vocabulary

__all__ = ["CareRunner"]

logger = logging.getLogger("aura.care.runner")

TICK_S = 30.0
ALARM_EVERY = timedelta(minutes=5)
RUN_TIMEOUT_S = 900.0
#: A first look, or one after a long pause, goes back at most this far.
FIRST_WINDOW = timedelta(hours=24)
LONGEST_WINDOW = timedelta(days=7)
#: An open fault not seen for this long has gone. Longer than the longest usual gap between looks.
GONE_AFTER = timedelta(days=7)
RUNS_KEPT = timedelta(days=180)
SAMPLES_KEPT = timedelta(days=30)
_CURSOR = "cursor:"
_LOGS = "logs"


class CareRunner:
    def __init__(
        self, store: CareStore, sources: Sequence[CareSource], vocabulary: Vocabulary, clock: Any, *,
        probe: Any = None, tree: Any = None, commit: str = "", timeout_s: float = RUN_TIMEOUT_S,
    ) -> None:
        self._store = store
        self._sources = tuple(sources)
        self._words = vocabulary
        self._clock = clock
        #: Answers ``alive()``: the free alarm asks it twice before it believes the server is down.
        self._probe = probe
        self._tree = tree
        self._commit = commit
        self._timeout_s = timeout_s
        self._next_alarm: datetime | None = None
        self._down = 0

    async def beat(self) -> None:
        now = self._clock.now()
        await self._store.put_value(
            RUNNER_KEY, {"at": now.isoformat(), "commit": self._commit, "sources": [s.name for s in self._sources]}, now)

    async def tick(self) -> CareRun | None:
        """One turn. Returns the run it made, if any."""
        await self.beat()
        now = self._clock.now()
        await self._store.close_interrupted(now - timedelta(seconds=self._timeout_s * 2), now)
        await self._queue_due(now)
        if self._next_alarm is None or now >= self._next_alarm:
            self._next_alarm = now + ALARM_EVERY
            await self._alarm(now)
        run = await self._store.claim_run(now)
        if run is not None:
            await self._carry_out(run)
        return run

    async def _queue_due(self, now: datetime) -> None:
        schedule = await self._store.schedule(CareJob.ANALYSIS)
        if schedule is None:
            schedule = default_schedule(CareJob.ANALYSIS, now)
            try:
                await self._store.save_schedule(schedule, expected_updated_at=None)
            except ConflictError:  # the console saved one a moment ago; the next beat reads it
                return
        if schedule.paused or schedule.next_due_at is None or schedule.next_due_at > now:
            return
        if await self._moved(schedule, now):
            # When a run is already waiting or running this adds nothing: that run covers the same time.
            await self._store.request_run(CareRun(
                id=new_run_id(), job=schedule.job, trigger=RunTrigger.SCHEDULE, state=RunState.QUEUED, requested_at=now))

    async def _moved(self, schedule: CareSchedule, now: datetime) -> bool:
        assert schedule.next_due_at is not None
        return await self._store.advance_schedule(
            schedule.job, schedule.next_due_at, schedule.advanced(now).next_due_at)

    async def _alarm(self, now: datetime) -> None:
        """Free, and on whatever the schedule says: is AURA answering at all? Two looks in a row must say no."""
        if self._probe is None:
            return
        self._down = 0 if await self._probe.alive() else self._down + 1
        if self._down == 2:
            reading = await self._probe.read(now, now)
            critical = [f for f in find_faults(reading.observations, self._words) if f.severity == Severity.CRITICAL]
            await self._store.record_faults(critical, now)

    async def _carry_out(self, run: CareRun) -> None:
        state, reason, summary = RunState.FAILED, "error", {}
        try:
            summary = await asyncio.wait_for(self._look(), self._timeout_s)
            state, reason = (RunState.SUCCEEDED, None) if summary["read"] else (RunState.FAILED, "no_source")
        except asyncio.TimeoutError:
            reason = "too_long"
        except Exception as exc:  # noqa: BLE001 -- a run must end, and its error must not name what it read
            logger.error("a system care run failed", extra={"run": run.id, "error": type(exc).__name__})
        await self._store.finish_run(run.id, state=state, summary=summary, reason=reason, now=self._clock.now())
        logger.info("a system care run ended", extra={"run": run.id, "state": state, "reason": reason})

    async def _since(self, source: str, until: datetime) -> datetime:
        held = await self._store.value(_CURSOR + source)
        try:
            last = datetime.fromisoformat(str((held or {})["until"]))
        except (KeyError, ValueError):
            return until - FIRST_WINDOW
        return max(last, until - LONGEST_WINDOW)

    async def _look(self) -> dict[str, Any]:
        until = self._clock.now()
        seen: list[Observation] = []
        read, unread, partial = [], [], []
        new_rules = (await self._store.value(RULES_KEY) or {}).get("version") != RULES
        logs_since = until
        for source in self._sources:
            try:
                since = await self._since(source.name, until)
                if source.name == _LOGS:
                    logs_since = since
                    if new_rules:
                        since = min(since, until - FIRST_WINDOW)
                reading = await source.read(since, until)
            except Exception as exc:  # noqa: BLE001 -- one source that is away must not lose the others
                logger.warning("system care could not read a source",
                               extra={"source": source.name, "error": type(exc).__name__})
                unread.append(source.name)
                continue
            read.append(source.name)
            if not reading.complete:
                partial.append(source.name)
            seen.extend(reading.observations)
        # In a thread: cleaning some thousands of lines takes seconds, and the beat must go on meanwhile.
        findings = await asyncio.to_thread(find, seen, self._words)
        faults, cleared = findings.faults, 0
        if new_rules and _LOGS in read:
            faults = await self._not_counted_yet(faults, seen, logs_since)
        recorded: Mapping[str, int] = await self._store.record_faults(faults, until)
        if new_rules and _LOGS in read:
            # Rows made by the old rules would stand beside their new ones for a week.
            cleared = await self._store.retire_others(
                FaultKind.LOG, [f.fingerprint for f in findings.faults], until)
            await self._store.put_value(RULES_KEY, {"version": RULES}, until)
        # Only now: a look that failed above reads the same time again.
        for name in read:
            await self._store.put_value(_CURSOR + name, {"until": until.isoformat()}, until)
        mapped = await self._read_map(until)
        gone = await self._store.retire_quiet(until - GONE_AFTER, until) if not unread else 0
        await self._store.prune(runs_before=until - RUNS_KEPT, samples_before=until - SAMPLES_KEPT)
        still_open = await self._store.faults(state=FaultState.OPEN, limit=500)
        return {
            "read": read, "unread": unread, "partial": partial, "seen": len(seen), "faults": len(faults), **recorded,
            "gone": gone + cleared, "map": mapped,
            "notes": [{"key": key, "service": service, "count": count}
                      for (key, service), count in sorted(findings.notes.items(), key=lambda n: (-n[1], n[0]))],
            "open": {s: sum(f.severity == s for f in still_open) for s in Severity.ALL},
        }

    async def _not_counted_yet(
        self, faults: list[SeenFault], seen: list[Observation], logs_since: datetime,
    ) -> list[SeenFault]:
        """After a change of rules the last day is read again. A row the list already had counted that day, so of it
        only what came since the last look is added."""
        had = {f.fingerprint for f in await self._store.faults(state=None, limit=10_000)}
        since = [o for o in seen if o.kind != FaultKind.LOG or o.at > logs_since]
        new = {f.fingerprint: f for f in await asyncio.to_thread(find_faults, since, self._words)}
        return [f for f in (new.get(f.fingerprint) if f.fingerprint in had else f for f in faults) if f is not None]

    async def _read_map(self, now: datetime) -> bool:
        """Which files each part is made of at the commit this process runs, and when a part last changed."""
        if self._tree is None or not self._commit:
            return False
        before = await self._store.value(MAP_KEY) or {}
        if before.get("commit") == self._commit:
            return True
        try:
            new = snapshot(await self._tree.files(self._commit))
        except Exception as exc:  # noqa: BLE001 -- the map waits for the next look
            logger.warning("system care could not read the code map", extra={"error": type(exc).__name__})
            return False
        old = before.get("parts") or {}
        for key, part in new["parts"].items():  # type: ignore[attr-defined]
            held = old.get(key) or {}
            same = held.get("fingerprint") == part["fingerprint"]
            # The first map has nothing to compare with, so it says nothing about when a part changed.
            part["changed_at"] = held.get("changed_at") if same or not old else now.isoformat()
        await self._store.put_value(MAP_KEY, {**new, "commit": self._commit, "read_at": now.isoformat()}, now)
        return True

    async def run(self, interval_s: float = TICK_S) -> None:
        """Beat until cancelled. While a long look goes on, the beats beside it keep saying the runner is alive."""
        async def beats() -> None:
            while True:
                await asyncio.sleep(interval_s)
                try:
                    await self.beat()
                except Exception:  # noqa: BLE001 -- the store may be briefly unavailable
                    logger.warning("system care could not report that it is running", exc_info=True)

        beside = asyncio.create_task(beats(), name="care-beats")
        try:
            while True:
                try:
                    await self.tick()
                except Exception:  # noqa: BLE001
                    logger.warning("a system care turn failed", exc_info=True)
                await asyncio.sleep(interval_s)
        finally:
            beside.cancel()
            await asyncio.gather(beside, return_exceptions=True)
