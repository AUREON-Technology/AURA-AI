"""What every system care store must do, run against the in-memory one (default suite) and Postgres (``-m load``)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.domain.agent_schedules import ScheduleRule
from aura_core.domain.care import (
    CareJob, CareRun, CareSchedule, FaultKind, FaultState, RunState, RunTrigger, SeenFault, Severity, new_run_id,
)
from aura_core.domain.errors import ConflictError

NOW = datetime(2027, 1, 1, 8, 0, tzinfo=timezone.utc)
HOUR = timedelta(hours=1)


def a_run(at: datetime = NOW, job: str = CareJob.ANALYSIS) -> CareRun:
    return CareRun(id=new_run_id(), job=job, trigger=RunTrigger.BUTTON, state=RunState.QUEUED, requested_at=at,
                   requested_by="root")


def a_fault(print_: str = "f1", *, at: datetime = NOW, count: int = 3, severity: str = Severity.MEDIUM,
            samples: tuple[str, ...] = ("one",), title: str = "it failed") -> SeenFault:
    return SeenFault(fingerprint=print_, kind=FaultKind.LOG, service="AURA-AI", title=title, severity=severity,
                     count=count, first_at=at, last_at=at, samples=samples, part="chat.chat")


class CareStoreCases:
    async def test_a_schedule_is_kept_as_it_was_saved(self, store) -> None:
        assert await store.schedule(CareJob.ANALYSIS) is None
        made = CareSchedule(job=CareJob.ANALYSIS, rule=ScheduleRule.calendar(["09:30", "18:00"], [0, 3]),
                            timezone="Africa/Cairo", updated_at=NOW, updated_by="root").advanced(NOW)
        await store.save_schedule(made, expected_updated_at=None)
        assert await store.schedule(CareJob.ANALYSIS) == made
        hourly = made.with_(rule=ScheduleRule.every(60), updated_at=NOW + HOUR, paused=True)
        await store.save_schedule(hourly, expected_updated_at=NOW)
        assert await store.schedule(CareJob.ANALYSIS) == hourly

    async def test_an_edit_made_on_an_old_copy_is_refused(self, store) -> None:
        made = CareSchedule(job=CareJob.ANALYSIS, rule=ScheduleRule.every(60), timezone="UTC", updated_at=NOW)
        await store.save_schedule(made, expected_updated_at=None)
        for expected in (None, NOW - HOUR):
            with pytest.raises(ConflictError):
                await store.save_schedule(made.with_(updated_at=NOW + HOUR), expected_updated_at=expected)
        assert await store.schedule(CareJob.ANALYSIS) == made

    async def test_one_due_time_is_moved_on_once(self, store) -> None:
        made = CareSchedule(job=CareJob.ANALYSIS, rule=ScheduleRule.every(60), timezone="UTC", updated_at=NOW,
                            next_due_at=NOW + HOUR)
        await store.save_schedule(made, expected_updated_at=None)
        moved = await asyncio.gather(*(
            store.advance_schedule(CareJob.ANALYSIS, NOW + HOUR, NOW + 2 * HOUR) for _ in range(5)))
        assert sorted(moved) == [False] * 4 + [True]
        assert (await store.schedule(CareJob.ANALYSIS)).next_due_at == NOW + 2 * HOUR

    async def test_a_second_request_gets_the_run_that_is_open(self, store) -> None:
        asked = await asyncio.gather(*(store.request_run(a_run()) for _ in range(6)))
        assert [created for _, created in asked].count(True) == 1
        assert len({run.id for run, _ in asked}) == 1
        running = await store.claim_run(NOW)
        again, created = await store.request_run(a_run())
        assert (again.id, created) == (running.id, False)
        assert await store.finish_run(running.id, state=RunState.SUCCEEDED, summary={"read": ["logs"]}, reason=None,
                                      now=NOW + HOUR)
        assert (await store.request_run(a_run(NOW + HOUR)))[1] is True

    async def test_a_queued_run_goes_to_one_runner(self, store) -> None:
        run, _ = await store.request_run(a_run())
        claimed = [c for c in await asyncio.gather(*(store.claim_run(NOW) for _ in range(5))) if c is not None]
        assert [c.id for c in claimed] == [run.id]
        assert (claimed[0].state, claimed[0].started_at) == (RunState.RUNNING, NOW)
        assert await store.claim_run(NOW) is None

    async def test_a_run_whose_runner_died_is_closed_and_stays_closed(self, store) -> None:
        run, _ = await store.request_run(a_run())
        await store.claim_run(NOW)
        assert await store.close_interrupted(NOW - HOUR, NOW) == 0
        assert await store.close_interrupted(NOW + HOUR, NOW + HOUR) == 1
        assert await store.finish_run(run.id, state=RunState.SUCCEEDED, summary={}, reason=None, now=NOW) is False
        (held,) = await store.runs(limit=5)
        assert (held.state, held.reason, held.finished_at) == (RunState.FAILED, "interrupted", NOW + HOUR)

    async def test_the_same_fault_is_counted_not_repeated(self, store) -> None:
        assert await store.record_faults([a_fault(count=3)], NOW) == {"opened": 1, "came_back": 0}
        later = NOW + 24 * HOUR
        again = a_fault(at=later, count=2, severity=Severity.HIGH, samples=("two", "one"))
        assert await store.record_faults([again], later) == {"opened": 0, "came_back": 0}
        (fault,) = await store.faults(state=FaultState.OPEN, limit=10)
        assert (fault.count, fault.severity, fault.samples) == (5, Severity.HIGH, ("two", "one"))
        assert (fault.first_seen_at, fault.last_seen_at) == (NOW, later)
        assert dict(fault.days) == {"2027-01-01": 3, "2027-01-02": 2}

    async def test_two_writers_at_once_lose_no_count(self, store) -> None:
        await asyncio.gather(*(store.record_faults([a_fault(count=1), a_fault("f2", count=1)], NOW) for _ in range(8)))
        assert sorted(f.count for f in await store.faults(state=None, limit=10)) == [8, 8]

    async def test_most_serious_first_then_newest(self, store) -> None:
        await store.record_faults([
            a_fault("low", severity=Severity.LOW), a_fault("old", severity=Severity.HIGH),
            a_fault("new", severity=Severity.HIGH, at=NOW + HOUR), a_fault("worst", severity=Severity.CRITICAL)], NOW)
        found = await store.faults(state=FaultState.OPEN, limit=10)
        assert [f.fingerprint for f in found] == ["worst", "new", "old", "low"]
        assert len(await store.faults(state=None, limit=2)) == 2

    async def test_a_fault_set_aside_stays_aside_when_it_is_seen_again(self, store) -> None:
        await store.record_faults([a_fault()], NOW)
        (fault,) = await store.faults(state=None, limit=1)
        aside = await store.decide_fault(fault.id, state=FaultState.SET_ASIDE, by="root", reason="on purpose", now=NOW)
        assert (aside.state, aside.reason, aside.decided_by) == (FaultState.SET_ASIDE, "on purpose", "root")
        assert await store.record_faults([a_fault(at=NOW + HOUR)], NOW + HOUR) == {"opened": 0, "came_back": 0}
        (held,) = await store.faults(state=FaultState.SET_ASIDE, limit=5)
        assert (held.count, held.reason, held.decided_by) == (6, "on purpose", "root")
        assert await store.decide_fault("flt_none", state=FaultState.OPEN, by="root", reason=None, now=NOW) is None

    async def test_a_quiet_fault_goes_and_comes_back(self, store) -> None:
        await store.record_faults([a_fault(severity=Severity.CRITICAL), a_fault("aside")], NOW)
        aside = next(f for f in await store.faults(state=None, limit=5) if f.fingerprint == "aside")
        await store.decide_fault(aside.id, state=FaultState.SET_ASIDE, by="root", reason=None, now=NOW)
        assert await store.retire_quiet(NOW, NOW + HOUR) == 0
        assert await store.retire_quiet(NOW + HOUR, NOW + HOUR) == 1
        assert await store.faults(state=FaultState.OPEN, limit=5) == []
        late = NOW + 240 * HOUR
        assert await store.record_faults([a_fault(at=late)], late) == {"opened": 0, "came_back": 1}
        (back,) = await store.faults(state=FaultState.OPEN, limit=5)
        assert (back.came_back, back.severity, back.count) == (True, Severity.MEDIUM, 6)

    async def test_each_critical_fault_is_told_once(self, store) -> None:
        await store.record_faults([a_fault("a", severity=Severity.CRITICAL), a_fault("b", severity=Severity.HIGH)], NOW)
        (fault,) = await store.unalerted(Severity.CRITICAL, limit=5)
        assert sorted(await asyncio.gather(*(store.mark_alerted(fault.id, NOW) for _ in range(4)))) == [False] * 3 + [True]
        assert await store.unalerted(Severity.CRITICAL, limit=5) == []
        # Seen again it is not told again; gone and back, it is.
        await store.record_faults([a_fault("a", severity=Severity.CRITICAL, at=NOW + HOUR)], NOW + HOUR)
        assert await store.unalerted(Severity.CRITICAL, limit=5) == []
        await store.retire_quiet(NOW + 5 * HOUR, NOW + 5 * HOUR)
        await store.record_faults([a_fault("a", severity=Severity.CRITICAL, at=NOW + 6 * HOUR)], NOW + 6 * HOUR)
        assert len(await store.unalerted(Severity.CRITICAL, limit=5)) == 1

    async def test_a_fault_that_becomes_critical_is_told(self, store) -> None:
        await store.record_faults([a_fault(severity=Severity.HIGH)], NOW)
        await store.record_faults([a_fault(severity=Severity.CRITICAL)], NOW)
        assert len(await store.unalerted(Severity.CRITICAL, limit=5)) == 1

    async def test_small_values(self, store) -> None:
        assert await store.value("runner") is None
        await store.put_value("runner", {"at": "x", "n": [1]}, NOW)
        await store.put_value("runner", {"at": "y"}, NOW)
        assert await store.value("runner") == {"at": "y"}

    async def test_old_runs_and_old_sample_lines_are_deleted(self, store) -> None:
        old, _ = await store.request_run(a_run())
        await store.claim_run(NOW)
        await store.finish_run(old.id, state=RunState.FAILED, summary={}, reason="error", now=NOW)
        waiting, _ = await store.request_run(a_run())
        await store.record_faults([a_fault()], NOW)
        await store.prune(runs_before=NOW, samples_before=NOW)
        assert len(await store.runs(limit=5)) == 2
        await store.prune(runs_before=NOW + HOUR, samples_before=NOW + HOUR)
        assert [r.id for r in await store.runs(limit=5)] == [waiting.id]
        (fault,) = await store.faults(state=None, limit=5)
        assert (fault.samples, fault.title) == ((), "it failed")

    async def test_a_fault_that_comes_on_three_days_rises_one_step(self, store) -> None:
        async def on(day: int, severity: str, print_: str) -> str:
            at = NOW + timedelta(days=day)
            await store.record_faults([a_fault(print_, at=at, severity=severity)], at)
            return next(f.severity for f in await store.faults(state=None, limit=9) if f.fingerprint == print_)

        assert [await on(d, Severity.LOW, "a") for d in (0, 0, 1, 2, 3, 4)] == ["low"] * 3 + ["medium"] * 3
        assert [await on(d, Severity.MEDIUM, "b") for d in (0, 1, 2, 3)] == ["medium"] * 2 + ["high"] * 2
        assert [await on(d, Severity.HIGH, "c") for d in (0, 1, 2, 3)] == ["high"] * 4

    async def test_rows_of_old_rules_go_and_decisions_stay(self, store) -> None:
        await store.record_faults([a_fault("old"), a_fault("kept"), a_fault("aside")], NOW)
        aside = next(f for f in await store.faults(state=None, limit=9) if f.fingerprint == "aside")
        await store.decide_fault(aside.id, state=FaultState.SET_ASIDE, by="root", reason=None, now=NOW)
        assert await store.retire_others(FaultKind.REQUEST, [], NOW) == 0
        assert await store.retire_others(FaultKind.LOG, ["kept"], NOW) == 1
        assert {f.fingerprint: f.state for f in await store.faults(state=None, limit=9)} == {
            "old": "gone", "kept": "open", "aside": "set_aside"}
        assert await store.retire_others(FaultKind.LOG, [], NOW) == 1
