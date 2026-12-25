"""Firing due schedules (KAN-284 8c, ADR-087 sections 1 and 2): once per occurrence, no catch-up."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from aura_core.adapters.agent_schedules import InMemoryAgentScheduleStore
from aura_core.domain.agent_schedules import AgentSchedule, ScheduleRule, ScheduleState
from aura_core.domain.errors import RateLimitedError
from aura_core.tasks.schedules import MAX_SKIPS_PER_TICK, OccurrenceRefused, ScheduleFirer


class Fired:
    def __init__(self, error: BaseException | None = None) -> None:
        self.calls: list = []
        self.error = error

    async def __call__(self, schedule, due_at) -> str:
        self.calls.append((schedule.id, due_at))
        if self.error is not None:
            raise self.error
        return f"task-{len(self.calls)}"


async def setup(clock, *, minutes: int = 120, end_at=None, fire=None):
    store = InMemoryAgentScheduleStore()
    now = clock.now()
    schedule = AgentSchedule(
        id="sch_" + "a" * 24, owner_id="u1", agent_ref="analyst", prompt="p",
        rule=ScheduleRule.every(minutes), timezone="UTC", created_at=now, updated_at=now,
        next_due_at=now + timedelta(minutes=minutes), end_at=end_at,
    )
    await store.create(schedule)
    fire = fire or Fired()
    return store, schedule, fire, ScheduleFirer(store, clock, fire)


async def history(store, schedule) -> list:
    found = await store.occurrences("u1", schedule.id, limit=1000)
    return [(o.status, o.reason, o.task_id) for o in reversed(found)]


async def test_a_due_occurrence_fires_once(clock) -> None:
    store, schedule, fire, firer = await setup(clock)
    await firer.tick()
    assert fire.calls == []
    clock.advance(timedelta(hours=2, seconds=30).total_seconds())
    await firer.tick()
    await firer.tick()
    assert fire.calls == [(schedule.id, schedule.next_due_at)]
    assert await history(store, schedule) == [("claimed", None, "task-1")]
    after = await store.get("u1", schedule.id)
    assert after.next_due_at == schedule.next_due_at + timedelta(hours=2)


async def test_two_tickers_over_one_store_make_one_task(clock) -> None:
    store, schedule, fire, firer = await setup(clock)
    stale = await store.get("u1", schedule.id)
    clock.advance(timedelta(hours=2).total_seconds())
    other = ScheduleFirer(store, clock, fire)

    async def due(now, *, limit):
        return [stale]

    await firer.tick()
    store.due = due  # the second ticker read the list before the first one saved
    await other.tick()
    assert len(fire.calls) == 1


async def test_an_outage_over_three_due_times_runs_nothing_and_records_three_skips(clock) -> None:
    store, schedule, fire, firer = await setup(clock)
    clock.advance(timedelta(hours=6, minutes=10).total_seconds())
    await firer.tick()
    assert fire.calls == []
    assert await history(store, schedule) == [("skipped", "missed", None)] * 3
    after = await store.get("u1", schedule.id)
    assert after.next_due_at == schedule.created_at + timedelta(hours=8)


async def test_the_latest_due_time_still_fires_within_five_minutes(clock) -> None:
    store, schedule, fire, firer = await setup(clock)
    clock.advance(timedelta(hours=4, minutes=4).total_seconds())
    await firer.tick()
    assert [c[1] for c in fire.calls] == [schedule.created_at + timedelta(hours=4)]
    assert await history(store, schedule) == [("skipped", "missed", None), ("claimed", None, "task-1")]


async def test_a_long_outage_records_a_bounded_number_of_skips(clock) -> None:
    store, schedule, fire, firer = await setup(clock, minutes=60)
    clock.advance(timedelta(days=60, minutes=10).total_seconds())
    await firer.tick()
    assert fire.calls == []
    assert len(await history(store, schedule)) == MAX_SKIPS_PER_TICK
    assert (await store.get("u1", schedule.id)).next_due_at > clock.now()


async def test_a_paused_schedule_fires_nothing(clock) -> None:
    store, schedule, fire, firer = await setup(clock)
    await store.save(schedule.with_(state=ScheduleState.PAUSED, updated_at=schedule.updated_at + timedelta(seconds=1)),
                     expected_updated_at=schedule.updated_at)
    clock.advance(timedelta(hours=2).total_seconds())
    await firer.tick()
    assert fire.calls == [] and await history(store, schedule) == []


async def test_a_schedule_paused_after_it_was_listed_does_not_fire(clock) -> None:
    store, schedule, fire, firer = await setup(clock)
    clock.advance(timedelta(hours=2).total_seconds())
    real_claim = store.claim

    async def claim(occurrence):
        won = await real_claim(occurrence)
        await store.save(schedule.with_(state=ScheduleState.PAUSED, next_due_at=None,
                                        updated_at=schedule.updated_at + timedelta(seconds=1)),
                         expected_updated_at=schedule.updated_at)
        return won

    store.claim = claim
    await firer.tick()
    assert fire.calls == []
    assert await history(store, schedule) == [("skipped", "paused", None)]
    assert (await store.get("u1", schedule.id)).state == ScheduleState.PAUSED


async def test_a_refused_occurrence_keeps_its_reason_and_the_schedule_moves_on(clock) -> None:
    store, schedule, fire, firer = await setup(clock, fire=Fired(OccurrenceRefused("consent_required")))
    clock.advance(timedelta(hours=2).total_seconds())
    await firer.tick()
    assert await history(store, schedule) == [("refused", "consent_required", None)]
    assert (await store.get("u1", schedule.id)).next_due_at > clock.now()


async def test_an_unexpected_error_is_a_failed_occurrence_and_does_not_stop_the_tick(clock) -> None:
    store, schedule, fire, firer = await setup(clock, fire=Fired(RuntimeError("boom")))
    clock.advance(timedelta(hours=2).total_seconds())
    await firer.tick()
    assert await history(store, schedule) == [("failed", "internal_error", None)]
    assert (await store.get("u1", schedule.id)).next_due_at > clock.now()


async def test_a_schedule_past_its_end_is_marked_ended(clock) -> None:
    store, schedule, fire, firer = await setup(clock, end_at=clock.now() + timedelta(hours=3))
    clock.advance(timedelta(hours=2).total_seconds())
    await firer.tick()
    after = await store.get("u1", schedule.id)
    assert after.state == ScheduleState.ENDED and after.next_due_at is None
    assert len(fire.calls) == 1


async def test_the_last_occurrence_survives_another_ticker_ending_the_schedule(clock) -> None:
    store, schedule, fire, firer = await setup(clock, end_at=clock.now() + timedelta(hours=3))
    clock.advance(timedelta(hours=2).total_seconds())
    real_claim = store.claim

    async def claim(occurrence):
        won = await real_claim(occurrence)
        await store.save(schedule.with_(state=ScheduleState.ENDED, next_due_at=None,
                                        updated_at=schedule.updated_at + timedelta(seconds=1)),
                         expected_updated_at=schedule.updated_at)
        return won

    store.claim = claim
    await firer.tick()
    assert len(fire.calls) == 1


async def test_a_full_queue_is_recorded_under_its_own_name(clock) -> None:
    store, schedule, fire, firer = await setup(clock, fire=Fired(RateLimitedError("the queue is full")))
    clock.advance(timedelta(hours=2).total_seconds())
    await firer.tick()
    assert await history(store, schedule) == [("failed", RateLimitedError.kind, None)]


async def test_a_shutdown_mid_firing_is_recorded_and_still_cancels(clock) -> None:
    store, schedule, fire, firer = await setup(clock, fire=Fired(asyncio.CancelledError()))
    clock.advance(timedelta(hours=2).total_seconds())
    with pytest.raises(asyncio.CancelledError):
        await firer.tick()
    assert await history(store, schedule) == [("failed", "interrupted", None)]
