"""Auto-pause after three failed or refused occurrences (KAN-284 8d, ADR-087 section 4)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from aura_core.adapters.agent_schedules import InMemoryAgentScheduleStore
from aura_core.domain.agent_schedules import (
    PLAN_ALLOWANCE,
    AgentSchedule,
    Occurrence,
    OccurrenceStatus,
    ScheduleRule,
    ScheduleState,
)
from aura_core.adapters.runtime import FrozenClock
from aura_core.tasks import TaskStatus
from aura_core.tasks.schedules import OccurrenceRefused, ScheduleFirer

HOUR = 3600


class World:
    """A store, a firer and the tasks it created, ended by the test."""

    def __init__(self, clock) -> None:
        self.clock, self.store = clock, InMemoryAgentScheduleStore()
        self.tasks: dict[str, SimpleNamespace] = {}
        self.refusal: str | None = None
        self.paused: list[str] = []
        self.firer = ScheduleFirer(self.store, clock, self.fire, read_task=self.read, on_auto_pause=self.on_pause)

    async def add(self) -> AgentSchedule:
        now = self.clock.now()
        self.schedule = AgentSchedule(
            id="sch_" + "a" * 24, owner_id="u1", agent_ref="analyst", prompt="p",
            rule=ScheduleRule.every(60), timezone="UTC", created_at=now, updated_at=now,
            next_due_at=now + timedelta(hours=1))
        await self.store.create(self.schedule)
        return self.schedule

    async def fire(self, schedule, due_at) -> str:
        if self.refusal:
            raise OccurrenceRefused(self.refusal)
        task_id = f"task-{len(self.tasks) + 1}"
        self.tasks[task_id] = SimpleNamespace(status=TaskStatus.RUNNING, error=None)
        return task_id

    async def read(self, owner, task_id):
        return self.tasks.get(task_id)

    async def on_pause(self, schedule) -> None:
        self.paused.append(schedule.id)

    async def run(self, *outcomes: str) -> None:
        """One hourly occurrence per outcome: fire it, end its task that way, settle it."""
        for outcome in outcomes:
            self.clock.advance(HOUR)
            self.refusal = outcome.removeprefix("refused:") if outcome.startswith("refused:") else None
            await self.firer.tick()
            if not self.refusal:
                task = self.tasks[f"task-{len(self.tasks)}"]
                task.status, task.error = outcome, {"kind": "boom"} if outcome == TaskStatus.FAILED else None
            await self.firer.tick()

    async def current(self) -> AgentSchedule:
        return await self.store.get("u1", self.schedule.id)


F, S, C = TaskStatus.FAILED, TaskStatus.SUCCEEDED, TaskStatus.CANCELLED


async def test_three_failures_pause_the_schedule_and_tell_the_owner_once(clock) -> None:
    world = World(clock)
    await world.add()
    await world.run(F, F)
    assert (await world.current()).state == ScheduleState.ACTIVE and world.paused == []
    await world.run(F)
    after = await world.current()
    assert (after.state, after.pause_reason, after.consecutive_failures) == (
        ScheduleState.AUTO_PAUSED, "consecutive_failures", 3)
    clock.advance(HOUR)
    await world.firer.tick()
    assert len(world.tasks) == 3 and world.paused == [world.schedule.id]


async def test_a_success_resets_the_count_and_a_cancel_neither_counts_nor_resets(clock) -> None:
    world = World(clock)
    await world.add()
    await world.run(F, F, S, F, F, C)
    after = await world.current()
    assert (after.state, after.consecutive_failures) == (ScheduleState.ACTIVE, 2)


async def test_refusals_count_but_a_used_up_allowance_does_not(clock) -> None:
    world = World(clock)
    await world.add()
    await world.run(*[f"refused:{PLAN_ALLOWANCE}"] * 3)
    assert (await world.current()).consecutive_failures == 0
    await world.run(*["refused:plan_limit"] * 3)
    assert (await world.current()).state == ScheduleState.AUTO_PAUSED


async def test_the_occurrence_records_how_its_task_ended(clock) -> None:
    world = World(clock)
    schedule = await world.add()
    await world.run(S, F)
    found = await world.store.occurrences("u1", schedule.id, limit=10)
    assert [(o.status, o.reason) for o in reversed(found)] == [("succeeded", None), ("failed", "boom")]


async def test_two_processes_settling_one_occurrence_count_it_once(clock) -> None:
    world = World(clock)
    await world.add()
    clock.advance(HOUR)
    await world.firer.tick()
    world.tasks["task-1"].status = F
    stale = await world.store.open_occurrences(limit=10)
    await world.firer.tick()

    async def open_occurrences(*, limit):
        return stale

    world.store.open_occurrences = open_occurrences
    await ScheduleFirer(world.store, clock, world.fire, read_task=world.read).tick()
    assert (await world.current()).consecutive_failures == 1


async def test_a_claim_left_by_a_crash_is_settled_as_interrupted(clock) -> None:
    from aura_core.domain.agent_schedules import Occurrence

    world = World(clock)
    schedule = await world.add()
    await world.store.claim(Occurrence(schedule.id, "u1", clock.now(), clock.now()))
    clock.advance(60)
    await world.firer.tick()
    assert (await world.store.occurrences("u1", schedule.id, limit=1))[0].status == "claimed"
    clock.advance(600)
    await world.firer.tick()
    found = (await world.store.occurrences("u1", schedule.id, limit=1))[0]
    assert (found.status, found.reason) == ("failed", "interrupted")
    assert (await world.current()).consecutive_failures == 1


async def test_occurrences_that_stay_open_do_not_hide_the_ones_behind_them(monkeypatch) -> None:
    monkeypatch.setattr("aura_core.tasks.schedules._OPEN_LIMIT", 2)
    store = InMemoryAgentScheduleStore()
    clock = FrozenClock(datetime(2026, 12, 25, 9, tzinfo=timezone.utc))
    made = []
    for index in range(5):
        one = AgentSchedule(id=f"sch_{index:024d}", owner_id="u1", agent_ref="analyst", prompt="p",
                            rule=ScheduleRule.every(60), timezone="UTC", created_at=clock.now(),
                            updated_at=clock.now(), next_due_at=None)
        await store.create(one)
        await store.claim(Occurrence(schedule_id=one.id, owner_id="u1", due_at=clock.now(),
                                     created_at=clock.now() + timedelta(seconds=index)))
        await store.finish("u1", one.id, clock.now(), status=OccurrenceStatus.CLAIMED, task_id=f"t{index}")
        made.append(one)

    async def read_task(owner, task_id):
        status = TaskStatus.SUCCEEDED if task_id == "t4" else TaskStatus.AWAITING_APPROVAL
        return SimpleNamespace(status=status, error=None)

    async def never(schedule, due):
        raise AssertionError("nothing is due")

    await ScheduleFirer(store, clock, never, read_task=read_task).reconcile()
    (last,) = await store.occurrences("u1", made[4].id, limit=1)
    assert last.status == "succeeded"


@pytest.mark.parametrize("acted_on", [TaskStatus.PLAN_APPROVED, TaskStatus.PLAN_REVISED, TaskStatus.PLAN_REJECTED])
async def test_a_plan_someone_already_acted_on_still_counts_as_done(acted_on) -> None:
    from aura_core.tasks.schedules import _ENDED_AS

    assert _ENDED_AS[acted_on] == OccurrenceStatus.SUCCEEDED
