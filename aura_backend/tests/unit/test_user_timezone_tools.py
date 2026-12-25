"""The assistant's records and clock follow the user's timezone (audit AG-002).

The model writes "2026-09-01T14:30:00" meaning the user's 14:30. The store used to read a value
with no offset as UTC, so the event landed three hours early for someone in Riyadh, and the app --
which shows an instant in local time -- displayed 17:30. The reverse held for ``list_*``: it handed
the model UTC strings that it then read out as wall-clock times.

The app reports its IANA zone in ``X-Client-Timezone``. It reaches the tools through
``TurnRequest.timezone`` -> ``ToolContext.metadata["timezone"]``, and the record tools read a value
without an offset in that zone and show instants back in it. A health ``record_date`` is the one
exception: the app keys a day as that calendar date's UTC midnight (``health_day.dart``), never as
an instant, so it is left alone. With no zone (an older app, a service key) nothing changes.
"""

from __future__ import annotations

import pytest

from aura_core.adapters.memory_stores import InMemoryPersonalOsStore
from aura_core.api import Principal, build_app
from aura_core.domain import UserId
from aura_core.domain.personal_os import RecordKind
from aura_core.kernel import TurnRequest
from aura_core.ports.runtime import ToolContext
from aura_core.tools.builtin import current_datetime
from aura_core.tools.records import build_personal_os_crud_tools

USER = UserId("tz-user")
RIYADH = "Asia/Riyadh"  # UTC+3, no daylight saving: the arithmetic below never moves
NEW_YORK = "America/New_York"  # UTC-4 on 2026-09-01 (daylight saving)


def _context(timezone: str | None = None) -> ToolContext:
    metadata = {"timezone": timezone} if timezone is not None else {}
    return ToolContext(user_id=USER, correlation_id="c", deadline_s=30.0, metadata=metadata)


@pytest.fixture
def store() -> InMemoryPersonalOsStore:
    return InMemoryPersonalOsStore()


@pytest.fixture
def tools(store):
    return {t.spec.name: t for t in build_personal_os_crud_tools(store)}


async def _only_record(store, kind: RecordKind):
    records = await store.list_for_owner(USER, kind=kind, limit=10)
    assert len(records) == 1
    return records[0]


class TestZoneNames:
    def test_a_real_zone_is_kept_and_junk_is_refused(self) -> None:
        from aura_core.text.timezone import normalize_timezone, resolve_timezone

        assert normalize_timezone(" Asia/Riyadh ") == RIYADH
        for junk in (None, "", "  ", "../../etc/passwd", "localtime", "Not/AZone", 3, "A" * 80):
            assert normalize_timezone(junk) is None, junk
        assert str(resolve_timezone(None)) == "UTC"
        assert str(resolve_timezone(RIYADH)) == RIYADH

    def test_the_platform_adapters_share_the_same_validator(self) -> None:
        from aura_core.text import timezone as core
        from services import user_time

        assert user_time.normalize_timezone is core.normalize_timezone
        assert user_time.TIMEZONE_HEADER == core.TIMEZONE_HEADER == "X-Client-Timezone"


class TestToolContextCarriesTheZone:
    def test_the_context_exposes_the_zone_the_kernel_put_there(self) -> None:
        assert _context(RIYADH).timezone == RIYADH

    def test_no_zone_is_none(self) -> None:
        assert _context(None).timezone is None


class TestWritesAreReadInTheUsersZone:
    async def test_a_naive_event_time_is_the_users_wall_clock(self, tools, store) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Lunch", "start_time": "2026-09-01T14:30:00",
             "end_time": "2026-09-01T15:30:00"}, _context(RIYADH))

        fields = (await _only_record(store, RecordKind.CALENDAR_EVENT)).fields
        assert fields["start_time"] == "2026-09-01T11:30:00+00:00"
        assert fields["end_time"] == "2026-09-01T12:30:00+00:00"

    async def test_daylight_saving_is_the_zones_not_a_fixed_offset(self, tools, store) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Standup", "start_time": "2026-09-01T09:00:00",
             "end_time": "2026-09-01T09:15:00"}, _context(NEW_YORK))

        fields = (await _only_record(store, RecordKind.CALENDAR_EVENT)).fields
        assert fields["start_time"] == "2026-09-01T13:00:00+00:00"  # EDT, UTC-4

    async def test_an_explicit_offset_is_respected_whatever_the_zone(self, tools, store) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Call", "start_time": "2026-09-01T14:30:00+02:00",
             "end_time": "2026-09-01T15:00:00Z"}, _context(RIYADH))

        fields = (await _only_record(store, RecordKind.CALENDAR_EVENT)).fields
        assert fields["start_time"] == "2026-09-01T12:30:00+00:00"
        assert fields["end_time"] == "2026-09-01T15:00:00+00:00"

    async def test_a_date_only_due_date_is_local_midnight_like_the_apps_own(
        self, tools, store
    ) -> None:
        # The app sends a picked day as local midnight .toUtc(); the same instant here keeps the
        # task on the same calendar day on every device, east or west of Greenwich.
        await tools["create_task"].execute({"title": "File taxes", "due_date": "2026-09-01"},
                                           _context(NEW_YORK))
        fields = (await _only_record(store, RecordKind.TASK)).fields
        assert fields["due_date"] == "2026-09-01T04:00:00+00:00"

    async def test_a_date_only_due_date_east_of_utc_is_the_evening_before_in_utc(
        self, tools, store
    ) -> None:
        await tools["create_task"].execute({"title": "File taxes", "due_date": "2026-09-01"},
                                           _context(RIYADH))
        fields = (await _only_record(store, RecordKind.TASK)).fields
        assert fields["due_date"] == "2026-08-31T21:00:00+00:00"

    async def test_a_finance_date_and_time_follow_the_zone(self, tools, store) -> None:
        await tools["create_finance_record"].execute(
            {"type": "expense", "amount": 12.5, "occurred_at": "2026-09-01T23:30:00"},
            _context(RIYADH))
        fields = (await _only_record(store, RecordKind.FINANCE_RECORD)).fields
        assert fields["occurred_at"] == "2026-09-01T20:30:00+00:00"

    async def test_a_health_record_date_is_a_calendar_day_and_is_left_alone(
        self, tools, store
    ) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _context(NEW_YORK))
        fields = (await _only_record(store, RecordKind.HEALTH_RECORD)).fields
        assert fields["record_date"] == "2026-09-01"

    async def test_no_zone_leaves_the_value_exactly_as_written(self, tools, store) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Lunch", "start_time": "2026-09-01T14:30:00",
             "end_time": "2026-09-01T15:30:00"}, _context(None))
        fields = (await _only_record(store, RecordKind.CALENDAR_EVENT)).fields
        assert fields["start_time"] == "2026-09-01T14:30:00"

    async def test_a_junk_zone_in_the_context_is_ignored_by_the_tools(self, tools, store) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Lunch", "start_time": "2026-09-01T14:30:00",
             "end_time": "2026-09-01T15:30:00"}, _context("../../etc/passwd"))
        fields = (await _only_record(store, RecordKind.CALENDAR_EVENT)).fields
        assert fields["start_time"] == "2026-09-01T14:30:00"

    async def test_an_update_is_converted_the_same_way(self, tools, store) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Lunch", "start_time": "2026-09-01T14:30:00",
             "end_time": "2026-09-01T15:30:00"}, _context(RIYADH))
        record = await _only_record(store, RecordKind.CALENDAR_EVENT)

        await tools["update_calendar_event"].execute(
            {"record_id": record.id.value, "start_time": "2026-09-01T16:00:00",
             "end_time": "2026-09-01T17:00:00"}, _context(RIYADH))

        fields = (await _only_record(store, RecordKind.CALENDAR_EVENT)).fields
        assert fields["start_time"] == "2026-09-01T13:00:00+00:00"
        assert fields["end_time"] == "2026-09-01T14:00:00+00:00"


class TestReadsAreShownInTheUsersZone:
    async def test_list_shows_instants_with_the_users_offset(self, tools) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Lunch", "start_time": "2026-09-01T14:30:00",
             "end_time": "2026-09-01T15:30:00"}, _context(RIYADH))

        text = await tools["list_calendar_events"].execute({}, _context(RIYADH))

        assert "start_time=2026-09-01T14:30:00+03:00" in text
        assert "end_time=2026-09-01T15:30:00+03:00" in text
        assert "+00:00" not in text

    async def test_a_round_trip_reads_back_what_was_said(self, tools) -> None:
        await tools["create_task"].execute({"title": "Pay rent", "due_date": "2026-09-01"},
                                           _context(NEW_YORK))
        text = await tools["list_tasks"].execute({}, _context(NEW_YORK))
        assert "due_date=2026-09-01T00:00:00-04:00" in text

    async def test_another_zone_sees_the_same_instant_in_its_own_clock(self, tools) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Lunch", "start_time": "2026-09-01T14:30:00",
             "end_time": "2026-09-01T15:30:00"}, _context(RIYADH))
        text = await tools["list_calendar_events"].execute({}, _context(NEW_YORK))
        assert "start_time=2026-09-01T07:30:00-04:00" in text

    async def test_no_zone_lists_exactly_what_is_stored(self, tools) -> None:
        await tools["create_calendar_event"].execute(
            {"title": "Lunch", "start_time": "2026-09-01T14:30:00+00:00",
             "end_time": "2026-09-01T15:30:00+00:00"}, _context(None))
        text = await tools["list_calendar_events"].execute({}, _context(None))
        assert "start_time=2026-09-01T14:30:00+00:00" in text

    async def test_a_health_record_date_is_listed_unshifted(self, tools) -> None:
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 500}, _context(NEW_YORK))
        text = await tools["list_health_records"].execute({}, _context(NEW_YORK))
        assert "record_date=2026-09-01" in text
        assert "record_date=2026-09-01T" not in text


class TestCurrentDatetimeDefaultsToTheUsersZone:
    async def test_it_reports_the_users_zone_and_offset(self) -> None:
        text = await current_datetime.execute({}, _context(RIYADH))
        assert RIYADH in text
        assert "+03:00" in text  # the ISO part carries the offset

    async def test_an_explicit_offset_still_wins(self) -> None:
        text = await current_datetime.execute({"timezone_offset_hours": 2}, _context(RIYADH))
        assert "UTC+2" in text
        assert RIYADH not in text

    async def test_no_zone_is_utc_as_before(self) -> None:
        text = await current_datetime.execute({}, _context(None))
        assert "UTC" in text and "+00:00" in text


_TURN = {"message": "hi", "plan": False, "use_tools": False, "use_memory": False,
         "use_knowledge": False}


@pytest.fixture
def client(container):
    from fastapi.testclient import TestClient

    async def authenticate(request) -> Principal:
        return Principal(user_id=USER, email="tz@example.com")

    with TestClient(build_app(container, authenticator=authenticate)) as test_client:
        yield test_client


@pytest.fixture
def seen_turns(container, monkeypatch) -> list[TurnRequest]:
    seen: list[TurnRequest] = []
    original = container.kernel.run

    async def recording_run(turn):
        seen.append(turn)
        return await original(turn)

    original_stream = container.kernel.stream

    async def recording_stream(turn):
        seen.append(turn)
        async for frame in original_stream(turn):
            yield frame

    monkeypatch.setattr(container.kernel, "run", recording_run)
    monkeypatch.setattr(container.kernel, "stream", recording_stream)
    return seen


class TestTheZoneReachesTheTurn:
    def test_the_header_reaches_the_turn_request(self, client, seen_turns) -> None:
        response = client.post("/api/v3/chat", json=_TURN, headers={"X-Client-Timezone": RIYADH})
        assert response.status_code == 200, response.text
        assert [turn.timezone for turn in seen_turns] == [RIYADH]

    def test_no_header_means_none_so_older_apps_are_unchanged(self, client, seen_turns) -> None:
        assert client.post("/api/v3/chat", json=_TURN).status_code == 200
        assert seen_turns[0].timezone is None

    def test_a_junk_header_is_ignored_not_rejected(self, client, seen_turns) -> None:
        response = client.post("/api/v3/chat", json=_TURN,
                               headers={"X-Client-Timezone": "../../etc/passwd"})
        assert response.status_code == 200
        assert seen_turns[0].timezone is None

    def test_the_stream_route_carries_it_too(self, client, seen_turns) -> None:
        with client.stream("POST", "/api/v3/chat/stream", json=_TURN,
                           headers={"X-Client-Timezone": NEW_YORK}) as response:
            assert response.status_code == 200
            response.read()
        assert [turn.timezone for turn in seen_turns] == [NEW_YORK]


class TestKernelPutsTheZoneInTheToolContext:
    def test_the_zone_rides_tool_context_metadata(self, container) -> None:
        request = TurnRequest(message="hi", user_id=USER, timezone=RIYADH)
        context = container.kernel._tool_context(request, tainted=False)
        assert context.metadata["timezone"] == RIYADH
        assert context.timezone == RIYADH

    def test_no_zone_is_none(self, container) -> None:
        context = container.kernel._tool_context(TurnRequest(message="hi", user_id=USER),
                                                 tainted=False)
        assert context.timezone is None


class TestBackgroundWorkKeepsTheZone:
    def test_a_queued_task_round_trips_the_zone(self) -> None:
        from aura_core.tasks.runner import spec_to_turn, turn_to_spec

        turn = TurnRequest(message="hi", user_id=USER, timezone=RIYADH)
        spec = turn_to_spec(turn)
        assert spec["timezone"] == RIYADH

        class _Task:
            id = "task-1"
            correlation_id = None
            origin = None
            approval_deadline = occurrence_at = None

        assert spec_to_turn(spec, task=_Task()).timezone == RIYADH

    def test_a_spec_stored_before_this_field_reads_as_no_zone(self) -> None:
        from aura_core.tasks.runner import spec_to_turn, turn_to_spec

        spec = turn_to_spec(TurnRequest(message="hi", user_id=USER))
        spec.pop("timezone", None)

        class _Task:
            id = "task-1"
            correlation_id = None
            origin = None
            approval_deadline = occurrence_at = None

        assert spec_to_turn(spec, task=_Task()).timezone is None


class TestHealthDayDefaultsToTheUsersToday:
    """AG-018: a health record with no ``record_date`` is keyed to the day the *app* calls today.

    The stores defaulted it to the UTC date, so at 01:00 in Riyadh (22:00 UTC the day before) the
    agent's "log 500 ml" landed on yesterday's row while the app's own logging used today's.
    """

    @staticmethod
    def _at(monkeypatch, instant) -> None:
        import aura_core.tools.records as records

        class _Clock(records.datetime):
            @classmethod
            def now(cls, tz=None):
                return instant.astimezone(tz) if tz else instant.replace(tzinfo=None)

        monkeypatch.setattr(records, "datetime", _Clock)

    async def test_no_date_is_the_users_local_day_not_the_utc_one(
        self, tools, store, monkeypatch
    ) -> None:
        from datetime import datetime, timezone

        self._at(monkeypatch, datetime(2026, 9, 1, 22, 0, tzinfo=timezone.utc))  # 01:00 Sep 2, Riyadh
        await tools["create_health_record"].execute({"water_ml": 500}, _context(RIYADH))
        record = await _only_record(store, RecordKind.HEALTH_RECORD)
        assert str(record.fields["record_date"])[:10] == "2026-09-02"

    async def test_west_of_utc_the_day_is_still_yesterday(self, tools, store, monkeypatch) -> None:
        from datetime import datetime, timezone

        self._at(monkeypatch, datetime(2026, 9, 2, 2, 0, tzinfo=timezone.utc))  # 22:00 Sep 1, NY
        await tools["create_health_record"].execute({"water_ml": 500}, _context(NEW_YORK))
        record = await _only_record(store, RecordKind.HEALTH_RECORD)
        assert str(record.fields["record_date"])[:10] == "2026-09-01"

    async def test_two_logs_in_one_local_day_merge_into_one_row(
        self, tools, store, monkeypatch
    ) -> None:
        from datetime import datetime, timezone

        self._at(monkeypatch, datetime(2026, 9, 1, 22, 0, tzinfo=timezone.utc))
        await tools["create_health_record"].execute({"water_ml": 500}, _context(RIYADH))
        self._at(monkeypatch, datetime(2026, 9, 2, 8, 0, tzinfo=timezone.utc))  # same Riyadh day
        await tools["create_health_record"].execute({"water_ml": 250}, _context(RIYADH))
        record = await _only_record(store, RecordKind.HEALTH_RECORD)
        assert record.fields["water_ml"] == 750

    async def test_no_zone_keeps_the_utc_day_as_before(self, tools, store, monkeypatch) -> None:
        from datetime import datetime, timezone

        self._at(monkeypatch, datetime(2026, 9, 1, 22, 0, tzinfo=timezone.utc))
        await tools["create_health_record"].execute({"water_ml": 500}, _context(None))
        record = await _only_record(store, RecordKind.HEALTH_RECORD)
        assert "record_date" not in record.fields  # the store defaults it, in UTC

    async def test_an_explicit_date_is_never_replaced(self, tools, store, monkeypatch) -> None:
        from datetime import datetime, timezone

        self._at(monkeypatch, datetime(2026, 9, 1, 22, 0, tzinfo=timezone.utc))
        await tools["create_health_record"].execute(
            {"water_ml": 500, "record_date": "2026-08-30"}, _context(RIYADH)
        )
        record = await _only_record(store, RecordKind.HEALTH_RECORD)
        assert str(record.fields["record_date"])[:10] == "2026-08-30"

    async def test_a_date_with_a_time_and_offset_is_filed_under_its_written_calendar_day(
        self, tools, store
    ) -> None:
        """``record_date`` is a timestamptz natural key in Postgres: an instant at 23:00-05:00
        would be a different key from that day's UTC midnight and never merge, while the in-memory
        store sliced the text. The tool stores the calendar day so both stores see the same key."""
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01T23:00:00-05:00", "water_ml": 100}, _context(NEW_YORK))
        await tools["create_health_record"].execute(
            {"record_date": "2026-09-01", "water_ml": 50}, _context(NEW_YORK))
        record = await _only_record(store, RecordKind.HEALTH_RECORD)
        assert record.fields["record_date"] == "2026-09-01"
        assert record.fields["water_ml"] == 150
