"""A second health entry for the same day adds to it (audit AG-003).

"I drank 500 ml" after the user already logged 1,500 ml used to leave the day at 500: the store
merged the second create onto the day's row by overwriting the metrics it was given, while the
app's own ``logWater``/``logSleep``/``logExercise``/``logCalories`` add. The tool still answered
"Created health_record <id>", so the model never learned it had replaced the user's data.

Water, sleep, exercise and calories accumulate through a day; weight is a reading and is
replaced. ``update_health_record`` is the way to *set* a total. The in-memory store merges the
same way, so the default suite exercises what production does (the real-Postgres cases are in
``test_personal_os_sync_integration.py``).
"""

from __future__ import annotations

import pytest

from aura_core.adapters.memory_stores import InMemoryPersonalOsStore
from aura_core.domain import UserId
from aura_core.domain.personal_os import ADDITIVE_HEALTH_FIELDS, RecordKind
from aura_core.ports.runtime import ToolContext
from aura_core.tools.records import build_personal_os_crud_tools

USER = UserId("health-user")


def _ctx(user: UserId = USER) -> ToolContext:
    return ToolContext(user_id=user, correlation_id="c", deadline_s=30.0)


@pytest.fixture
def store() -> InMemoryPersonalOsStore:
    return InMemoryPersonalOsStore()


@pytest.fixture
def tools(store):
    return {t.spec.name: t for t in build_personal_os_crud_tools(store)}


async def _day(store, user: UserId = USER):
    records = await store.list_for_owner(user, kind=RecordKind.HEALTH_RECORD, limit=50)
    return records


class TestWhichMetricsAccumulate:
    def test_the_set_is_the_four_running_totals_and_not_weight(self) -> None:
        assert set(ADDITIVE_HEALTH_FIELDS) == {
            "water_ml", "sleep_minutes", "exercise_minutes", "calories"}


class TestASecondEntryForTheSameDayAdds:
    async def test_water_logged_twice_is_the_sum(self, tools, store) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 1500}, _ctx())
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx())

        (record,) = await _day(store)
        assert record.fields["water_ml"] == 2000

    async def test_every_running_total_adds(self, tools, store) -> None:
        first = {"record_date": "2026-09-01", "water_ml": 250, "sleep_minutes": 360,
                 "exercise_minutes": 20, "calories": 800}
        second = {"record_date": "2026-09-01", "water_ml": 250, "sleep_minutes": 60,
                  "exercise_minutes": 25, "calories": 700}
        await tools["create_health_record"].execute(first, _ctx())
        await tools["create_health_record"].execute(second, _ctx())

        (record,) = await _day(store)
        assert (record.fields["water_ml"], record.fields["sleep_minutes"],
                record.fields["exercise_minutes"], record.fields["calories"]) == (500, 420, 45, 1500)

    async def test_weight_is_a_reading_and_is_replaced(self, tools, store) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "weight_kg": 70.0}, _ctx())
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "weight_kg": 72.5}, _ctx())

        (record,) = await _day(store)
        assert record.fields["weight_kg"] == 72.5

    async def test_a_metric_not_given_the_second_time_is_kept(self, tools, store) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500, "sleep_minutes": 420}, _ctx())
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 250}, _ctx())

        (record,) = await _day(store)
        assert (record.fields["water_ml"], record.fields["sleep_minutes"]) == (750, 420)

    async def test_another_day_is_its_own_record(self, tools, store) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx())
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-02", "water_ml": 500}, _ctx())

        assert len(await _day(store)) == 2

    async def test_another_user_is_never_merged_into(self, tools, store) -> None:
        other = UserId("someone-else")
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx(other))
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx())

        assert [r.fields["water_ml"] for r in await _day(store)] == [500]
        assert [r.fields["water_ml"] for r in await _day(store, other)] == [500]

    async def test_a_date_written_as_a_datetime_is_still_that_day(self, tools, store) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx())
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01T00:00:00+00:00", "water_ml": 500}, _ctx())

        (record,) = await _day(store)
        assert record.fields["water_ml"] == 1000


class TestTheModelIsToldWhatHappened:
    async def test_a_first_entry_says_created(self, tools) -> None:
        text = await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx())
        assert text.startswith("Created health_record ")

    async def test_a_second_entry_says_it_was_added_and_gives_the_new_total(
        self, tools, store
    ) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 1500}, _ctx())
        text = await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx())

        (record,) = await _day(store)
        assert text.startswith("Added to health_record " + record.id.value)
        assert "water_ml=2000" in text
        assert "Created" not in text


class TestUpdateStillSetsAnExactValue:
    async def test_update_replaces_the_total_it_is_given(self, tools, store) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 1500}, _ctx())
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _ctx())
        (record,) = await _day(store)

        await tools["update_health_record"].execute(
            {"record_id": record.id.value, "water_ml": 300}, _ctx())

        (record,) = await _day(store)
        assert record.fields["water_ml"] == 300


class TestTheToolsSayWhichIsWhich:
    def test_create_says_it_adds_and_update_says_it_sets(self, tools) -> None:
        create = tools["create_health_record"].spec.description
        update = tools["update_health_record"].spec.description
        assert "adds to" in create and "weight" in create
        assert "replaces" in update or "sets" in update
