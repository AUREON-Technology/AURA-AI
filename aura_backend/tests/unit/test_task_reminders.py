"""Task reminders and repeats (UX plan step 7, ADR-091)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from aura_core.adapters.memory_stores import InMemoryPersonalOsStore
from aura_core.adapters.push_memory import InMemoryPushDeviceStore, RecordingPushSender
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.domain.notifications import NotificationKind, NotificationSettings, QuietHours
from aura_core.domain.push import PushDevice
from aura_core.domain.reminders import DueReminder, due_alert, next_occurrence
from aura_core.notifications.task_reminders import TaskReminders
from aura_core.ports.runtime import ToolContext
from aura_core.push import PushNotifier
from aura_core.text.timezone import clock_note
from aura_core.tools.personal_os import DATED_TOOLS, personal_os_tools
from aura_core.tools.records import build_personal_os_crud_tools

UTC = timezone.utc
CAIRO = "Africa/Cairo"
_CASES = Path(__file__).resolve().parents[3] / "aura_client" / "test" / "fixtures" / "task_repeat_cases.json"


def _utc(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=UTC)


class TestNextOccurrence:
    @pytest.mark.parametrize("case", json.loads(_CASES.read_text(encoding="utf-8"))["cases"], ids=lambda c: f"{c['repeat']}-{c['after']}")
    def test_the_shared_cases(self, case) -> None:
        found = next_occurrence(_utc(case["start"]), case["repeat"], ZoneInfo("UTC"), after=_utc(case["after"]))
        assert found == (_utc(case["next"]) if case["next"] else None)

    def test_nine_stays_nine_when_the_clocks_change(self) -> None:
        zone = ZoneInfo(CAIRO)  # summer time starts on the last Friday of April
        start = datetime(2026, 4, 23, 9, 0, tzinfo=zone)
        found = next_occurrence(start, "daily", zone, after=datetime(2026, 4, 24, 9, 0, tzinfo=zone))
        assert found.astimezone(zone).isoformat() == "2026-04-25T09:00:00+03:00"
        assert start.isoformat().endswith("+02:00")


class TestDueAlert:
    now = _utc("2026-12-30T09:00:10")

    def test_one_time(self) -> None:
        at = _utc("2026-12-30T09:00:00")
        assert due_alert(at, None, ZoneInfo("UTC"), now=self.now) == (at, None)

    def test_too_late_to_be_of_use_is_not_sent(self) -> None:
        assert due_alert(self.now - timedelta(hours=13), None, ZoneInfo("UTC"), now=self.now) == (None, None)

    def test_a_series_that_missed_many_sends_the_latest_only(self) -> None:
        assert due_alert(_utc("2025-01-01T08:00:00"), "daily", ZoneInfo("UTC"), now=self.now) == (
            _utc("2026-12-30T08:00:00"), _utc("2026-12-31T08:00:00"))

    def test_a_series_whose_last_time_is_long_past_only_moves_on(self) -> None:
        assert due_alert(_utc("2026-12-28T08:00:00"), "weekly", ZoneInfo("UTC"), now=self.now) == (
            None, _utc("2027-01-04T08:00:00"))


class _Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def now(self) -> datetime:
        return self.at


class _Store:
    def __init__(self, *batches: tuple[list[DueReminder], int]) -> None:
        self.batches = list(batches)

    async def claim_due(self, now, *, limit):
        return self.batches.pop(0) if self.batches else ([], 0)


class _Inbox:
    def __init__(self) -> None:
        self.notes: list = []

    async def notify(self, owner_id, kind, params=None, *, dedupe_key=None) -> bool:
        self.notes.append((owner_id, kind, dict(params), dedupe_key))
        return True


async def _push(settings: NotificationSettings | None = None) -> tuple[PushNotifier, RecordingPushSender]:
    class Settings:
        async def get(self, owner):
            return settings

    sender, devices = RecordingPushSender(), InMemoryPushDeviceStore()
    await devices.upsert(PushDevice("u1", "phone", "tok", "android", _utc("2026-12-16T00:00:00")))
    return PushNotifier(devices, sender, settings=Settings() if settings else None,
                        wall_clock=lambda: _utc("2026-12-30T09:00:00")), sender


class TestTheLook:
    at = _utc("2026-12-30T09:00:00")

    async def test_a_due_reminder_is_a_line_in_notifications_and_an_alert(self) -> None:
        push, sender = await _push()
        inbox = _Inbox()
        sent = await TaskReminders(
            _Store(([DueReminder("u1", "t1", self.at)], 1)), inbox, push, _Clock(self.at)).tick()

        assert sent == 1
        assert inbox.notes == [(
            "u1", NotificationKind.TASK_REMINDER, {"task_id": "t1", "at": "2026-12-30T09:00:00+00:00"},
            "reminder:t1:2026-12-30T09:00:00+00:00")]
        message = sender.sent[0][1]
        assert dict(message.data) == {"type": "task_reminder", "task_id": "t1"}
        assert "t1" not in message.title + message.body

    async def test_a_full_batch_is_followed_by_another_look(self) -> None:
        push, _ = await _push()
        inbox = _Inbox()
        first = [DueReminder("u1", f"t{i}", self.at) for i in range(3)]
        store = _Store((first, 100), ([DueReminder("u1", "last", self.at)], 1))
        assert await TaskReminders(store, inbox, push, _Clock(self.at)).tick() == 4
        assert len(inbox.notes) == 4

    async def test_quiet_hours_hold_the_alert_and_keep_the_line(self) -> None:
        push, sender = await _push(NotificationSettings(
            quiet_hours=QuietHours(enabled=True, start="08:00", end="10:00", timezone="UTC")))
        inbox = _Inbox()
        await TaskReminders(_Store(([DueReminder("u1", "t1", self.at)], 1)), inbox, push, _Clock(self.at)).tick()
        assert len(inbox.notes) == 1 and sender.sent == []


def _context(zone: str | None = CAIRO) -> ToolContext:
    return ToolContext(user_id=UserId("u1"), correlation_id="c", deadline_s=30.0, metadata={"timezone": zone})


@pytest.fixture
def store() -> InMemoryPersonalOsStore:
    return InMemoryPersonalOsStore()


@pytest.fixture
def tools(store) -> dict:
    return {t.spec.name: t for t in build_personal_os_crud_tools(store)}


async def _only(store) -> dict:
    (record,) = await store.list_for_owner(UserId("u1"))
    return dict(record.fields)


def _wall(value: str) -> str:
    return datetime.fromisoformat(value).astimezone(ZoneInfo(CAIRO)).strftime("%Y-%m-%dT%H:%M")


class TestTheAgentsTools:
    """Dates are far ahead, so none of these depends on today's."""

    async def test_a_reminder_gives_its_task_the_day(self, tools, store) -> None:
        await tools["create_task"].execute({"title": "Water", "remind_at": "2036-05-01T09:00:00"}, _context())
        fields = await _only(store)
        assert _wall(fields["remind_at"]) == _wall(fields["due_date"]) == "2036-05-01T09:00"

    async def test_a_passed_reminder_is_refused_and_a_repeating_one_moves_on(self, tools, store) -> None:
        with pytest.raises(ToolExecutionError, match="passed"):
            await tools["create_task"].execute({"title": "Water", "remind_at": "2020-05-01T09:00:00"}, _context())
        await tools["create_task"].execute(
            {"title": "Water", "remind_at": "2020-05-01T09:00:00", "repeat": "daily"}, _context())
        remind = datetime.fromisoformat((await _only(store))["remind_at"])
        assert remind > datetime.now(UTC) and _wall(remind.isoformat()).endswith("T09:00")

    async def test_a_repeat_needs_a_day(self, tools) -> None:
        with pytest.raises(ToolExecutionError, match="due_date"):
            await tools["create_task"].execute({"title": "Water", "repeat": "daily"}, _context())

    @pytest.mark.parametrize("due, expected", [
        ("2036-05-03T15:00:00", "2036-05-03T14:30"),  # another time: it stays half an hour before
        ("2036-05-03", "2036-05-03T09:30"),  # another day: it keeps its own time
    ])
    async def test_moving_a_task_moves_its_reminder(self, tools, store, due, expected) -> None:
        await tools["create_task"].execute(
            {"title": "Dentist", "due_date": "2036-05-01T10:00:00", "remind_at": "2036-05-01T09:30:00"}, _context())
        (record,) = await store.list_for_owner(UserId("u1"))
        await tools["update_task"].execute({"record_id": record.id.value, "due_date": due}, _context())
        assert _wall((await _only(store))["remind_at"]) == expected

    async def test_an_empty_value_removes_the_reminder(self, tools, store) -> None:
        await tools["create_task"].execute({"title": "Water", "remind_at": "2036-05-01T09:00:00"}, _context())
        (record,) = await store.list_for_owner(UserId("u1"))
        await tools["update_task"].execute({"record_id": record.id.value, "remind_at": ""}, _context())
        assert (await _only(store))["remind_at"] == ""

    async def test_ticking_a_repeating_task_moves_it_on(self, tools, store) -> None:
        await tools["create_task"].execute(
            {"title": "Water", "remind_at": "2036-05-01T09:00:00", "repeat": "weekly"}, _context())
        (record,) = await store.list_for_owner(UserId("u1"))
        said = await tools["update_task"].execute({"record_id": record.id.value, "completed": True}, _context())
        fields = await _only(store)
        assert not fields["completed"]
        assert _wall(fields["due_date"]) == _wall(fields["remind_at"]) == "2036-05-08T09:00"
        assert "2036-05-08T09:00" in said and "repeats" in said

    async def test_ticking_an_ordinary_task_ends_it(self, tools, store) -> None:
        await tools["create_task"].execute({"title": "Water", "remind_at": "2036-05-01T09:00:00"}, _context())
        (record,) = await store.list_for_owner(UserId("u1"))
        said = await tools["update_task"].execute({"record_id": record.id.value, "completed": True}, _context())
        assert (await _only(store))["completed"] is True and said.startswith("Updated")


class TestProposals:
    async def test_the_app_is_sent_the_reminder_and_the_repeat(self) -> None:
        propose = next(t for t in personal_os_tools() if t.spec.name == "propose_task")
        raw = await propose.execute(
            {"title": "Water", "remind_at": "2036-05-01T09:00:00", "repeat": "daily"}, _context())
        params = json.loads(raw)["params"]
        assert params["remindAt"] == params["dueDate"] == "2036-05-01T09:00:00"
        assert params["repeat"] == "daily"

    async def test_a_repeat_with_no_day_is_refused(self) -> None:
        propose = next(t for t in personal_os_tools() if t.spec.name == "propose_task")
        with pytest.raises(ToolExecutionError):
            await propose.execute({"title": "Water", "repeat": "daily"}, _context())


class TestThePlannerKnowsTheDay:
    """"Remind me tomorrow at 9" is only a date to a planner that was told today's."""

    def test_the_note_says_the_persons_own_day_and_time(self) -> None:
        note = clock_note(_utc("2026-12-30T22:30:00"), CAIRO)
        assert "Thursday 2026-12-31T00:30 (Africa/Cairo)" in note

    def test_every_dated_tool_exists(self, tools) -> None:
        assert DATED_TOOLS <= set(tools) | {t.spec.name for t in personal_os_tools()}

    def test_it_reaches_the_planner_and_survives_a_replan(self) -> None:
        from aura_core.domain.planning import Goal
        from aura_core.planning.engine import _goal_text

        goal = Goal(description="Remind me tomorrow", success_criteria=("saved",), clock="It is Wednesday.")
        assert _goal_text(goal).endswith("It is Wednesday.") and "- saved" in _goal_text(goal)
        assert "Wednesday" not in _goal_text(Goal(description="Remind me tomorrow"))
