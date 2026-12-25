"""Behaviour every ``AgentScheduleStore`` adapter must have (KAN-284).

Run by ``tests/unit/test_agent_schedule_store.py`` (in memory) and
``tests/load/test_agent_schedules_postgres.py`` (a real server, opt-in), so the two cannot drift apart.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.domain.agent_schedules import (
    AgentSchedule,
    Occurrence,
    OccurrenceStatus,
    ScheduleRule,
    ScheduleState,
    new_schedule_id,
)
from aura_core.domain.errors import ConflictError

T0 = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)


def schedule(owner="u1", agent="analyst", *, due=T0, rule=None, **changes) -> AgentSchedule:
    return AgentSchedule(
        id=new_schedule_id(), owner_id=owner, agent_ref=agent, prompt="Summarise the week",
        rule=rule or ScheduleRule.every(60), timezone="Africa/Cairo", created_at=T0, updated_at=T0,
        next_due_at=due, **changes,
    )


def occurrence(of: AgentSchedule, *, due=T0, owner=None) -> Occurrence:
    return Occurrence(schedule_id=of.id, owner_id=owner or of.owner_id, due_at=due, created_at=due)


class AgentScheduleStoreCases:
    async def test_a_schedule_round_trips(self, store) -> None:
        made = schedule(rule=ScheduleRule.calendar(("09:00", "17:30"), (0, 4)), end_at=T0 + timedelta(days=30))
        await store.create(made)
        assert await store.get("u1", made.id) == made
        assert await store.list_for_agent("u1", "analyst") == [made]
        assert await store.list_for_owner("u1") == [made]

    async def test_the_limit_holds_even_when_two_creates_race(self, store) -> None:
        await store.create(schedule(), limit=2)
        made = await asyncio.gather(*(store.create(schedule(), limit=2) for _ in range(2)), return_exceptions=True)
        assert sorted(isinstance(m, ConflictError) for m in made) == [False, True]
        assert len(await store.list_for_owner("u1")) == 2

    async def test_another_owner_sees_and_changes_nothing(self, store) -> None:
        made = schedule()
        await store.create(made)
        assert await store.get("u2", made.id) is None
        assert await store.list_for_owner("u2") == []
        assert await store.delete("u2", made.id) is False
        assert await store.claim(occurrence(made, owner="u2")) is False
        with pytest.raises(ConflictError):
            await store.save(made.with_(owner_id="u2", updated_at=T0), expected_updated_at=T0)
        assert await store.get("u1", made.id) == made

    async def test_a_save_over_a_newer_version_is_refused(self, store) -> None:
        made = schedule()
        await store.create(made)
        paused = made.with_(state=ScheduleState.PAUSED, updated_at=T0 + timedelta(seconds=1))
        await store.save(paused, expected_updated_at=T0)
        with pytest.raises(ConflictError):
            await store.save(made.with_(next_due_at=T0 + timedelta(hours=1)), expected_updated_at=T0)
        assert (await store.get("u1", made.id)).state == ScheduleState.PAUSED

    async def test_only_active_schedules_that_are_due_are_listed(self, store) -> None:
        due = schedule(due=T0 - timedelta(minutes=1))
        later = schedule(due=T0 + timedelta(minutes=1))
        paused = schedule(due=T0 - timedelta(hours=1), state=ScheduleState.PAUSED)
        for made in (due, later, paused):
            await store.create(made)
        assert [s.id for s in await store.due(T0, limit=10)] == [due.id]

    async def test_one_due_time_is_claimed_once_even_when_two_race(self, store) -> None:
        made = schedule()
        await store.create(made)
        won = await asyncio.gather(*(store.claim(occurrence(made)) for _ in range(2)))
        assert sorted(won) == [False, True]
        assert await store.claim(occurrence(made)) is False
        assert await store.claim(occurrence(made, due=T0 + timedelta(hours=1))) is True

    async def test_an_outcome_is_recorded_on_its_occurrence(self, store) -> None:
        made = schedule()
        await store.create(made)
        await store.claim(occurrence(made))
        await store.claim(occurrence(made, due=T0 + timedelta(hours=1)))
        assert await store.finish(
            "u1", made.id, T0, status=OccurrenceStatus.REFUSED, reason="agent_deleted", task_id=None)
        history = await store.occurrences("u1", made.id, limit=10)
        assert [(o.due_at, o.status, o.reason) for o in history] == [
            (T0 + timedelta(hours=1), OccurrenceStatus.CLAIMED, None),
            (T0, OccurrenceStatus.REFUSED, "agent_deleted"),
        ]
        assert await store.occurrences("u2", made.id, limit=10) == []
        assert await store.finish("u2", made.id, T0, status=OccurrenceStatus.FAILED) is False

    async def test_an_open_occurrence_is_settled_once(self, store) -> None:
        first, second = schedule(), schedule(owner="u2")
        for made in (first, second):
            await store.create(made)
            assert await store.claim(occurrence(made))
        assert await store.finish("u1", first.id, T0, status=OccurrenceStatus.CLAIMED, task_id="t1")
        assert {(o.owner_id, o.task_id) for o in await store.open_occurrences(limit=10)} == {("u1", "t1"), ("u2", None)}
        assert await store.settle("u2", first.id, T0, status=OccurrenceStatus.FAILED) is False
        outcomes = await asyncio.gather(*(
            store.settle("u1", first.id, T0, status=OccurrenceStatus.FAILED, reason="boom") for _ in range(2)))
        assert sorted(outcomes) == [False, True]
        (row,) = await store.occurrences("u1", first.id, limit=5)
        assert (row.status, row.reason, row.task_id) == ("failed", "boom", "t1")
        assert [o.owner_id for o in await store.open_occurrences(limit=10)] == ["u2"]
        third = schedule(owner="u3")
        await store.create(third)
        assert await store.claim(occurrence(third, due=T0 + timedelta(hours=1)))
        (page,) = await store.open_occurrences(limit=1)
        (following,) = await store.open_occurrences(limit=1, after=page)
        assert [page.owner_id, following.owner_id] == ["u2", "u3"]
        assert await store.open_occurrences(limit=1, after=following) == []

    async def test_deleting_takes_the_history_with_it(self, store) -> None:
        made = schedule()
        other = schedule(owner="u2")
        for item in (made, other):
            await store.create(item)
            await store.claim(occurrence(item))
        assert await store.delete("u1", made.id) is True
        assert await store.occurrences("u1", made.id, limit=10) == []
        await store.create(schedule())
        assert await store.delete_all_for_owner("u1") == 1
        assert await store.list_for_owner("u1") == []
        assert len(await store.occurrences("u2", other.id, limit=10)) == 1
