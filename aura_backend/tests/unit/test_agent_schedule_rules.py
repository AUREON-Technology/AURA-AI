"""When a schedule fires, and which rules it may have (BR-AG-03, ADR-087 section 2, KAN-284)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from aura_core.domain.agent_schedules import ScheduleRule, next_due
from aura_core.domain.errors import ValidationError

UTC = timezone.utc


def _at(*args) -> datetime:
    return datetime(*args, tzinfo=UTC)


class TestRules:
    def test_an_hour_is_the_shortest_interval(self) -> None:
        assert ScheduleRule.every(60).interval_minutes == 60
        with pytest.raises(ValidationError):
            ScheduleRule.every(59)

    @pytest.mark.parametrize("times,weekdays", [
        (("09:00", "09:59"), range(7)),
        (("23:30", "00:15"), range(7)),       # 45 minutes across midnight
        (("23:45", "00:00"), (6, 0)),         # 15 minutes across the end of the week
    ])
    def test_a_calendar_rule_whose_shortest_gap_is_under_an_hour_is_refused(self, times, weekdays) -> None:
        with pytest.raises(ValidationError):
            ScheduleRule.calendar(times, weekdays)

    def test_times_close_on_the_clock_but_on_days_apart_are_allowed(self) -> None:
        ScheduleRule.calendar(("23:45", "00:00"), (0,))  # Monday 00:00, then Monday 23:45

    @pytest.mark.parametrize("times,weekdays", [
        ((), (0,)), (("09:00",), ()), (("9am",), (0,)), (("24:00",), (0,)), (("09:00",), (7,)),
    ])
    def test_a_malformed_calendar_rule_is_refused(self, times, weekdays) -> None:
        with pytest.raises(ValidationError):
            ScheduleRule.calendar(times, weekdays)


class TestNextDue:
    def test_an_interval_counts_from_the_anchor_and_skips_what_is_past(self) -> None:
        rule = ScheduleRule.every(90)
        anchor = _at(2026, 1, 1, 0, 0)

        assert next_due(rule, "UTC", after=anchor, anchor=anchor) == _at(2026, 1, 1, 1, 30)
        assert next_due(rule, "UTC", after=_at(2026, 1, 1, 5, 0), anchor=anchor) == _at(2026, 1, 1, 6, 0)

    def test_a_calendar_time_keeps_its_local_hour_across_a_dst_change(self) -> None:
        rule = ScheduleRule.calendar(("09:00",), range(7))

        # Europe/London moves to summer time on 29 March 2026.
        before = next_due(rule, "Europe/London", after=_at(2026, 3, 28, 0, 0), anchor=_at(2026, 1, 1))
        after = next_due(rule, "Europe/London", after=before, anchor=_at(2026, 1, 1))

        assert (before, after) == (_at(2026, 3, 28, 9, 0), _at(2026, 3, 29, 8, 0))

    def test_a_time_that_does_not_exist_on_the_spring_night_fires_once(self) -> None:
        rule = ScheduleRule.calendar(("01:30",), range(7))

        first = next_due(rule, "Europe/London", after=_at(2026, 3, 28, 2, 0), anchor=_at(2026, 1, 1))
        second = next_due(rule, "Europe/London", after=first, anchor=_at(2026, 1, 1))

        assert first == _at(2026, 3, 29, 1, 30)   # 02:30 local
        assert second == _at(2026, 3, 30, 0, 30)

    def test_a_time_that_happens_twice_in_autumn_fires_once(self) -> None:
        rule = ScheduleRule.calendar(("01:30",), range(7))

        first = next_due(rule, "Europe/London", after=_at(2026, 10, 24, 12, 0), anchor=_at(2026, 1, 1))
        second = next_due(rule, "Europe/London", after=first, anchor=_at(2026, 1, 1))

        assert (first, second) == (_at(2026, 10, 25, 0, 30), _at(2026, 10, 26, 1, 30))

    def test_the_spring_change_never_brings_two_runs_within_an_hour(self) -> None:
        rule = ScheduleRule.calendar(("00:30", "02:00"), range(7))  # 90 minutes on a normal night

        first = next_due(rule, "Europe/London", after=_at(2026, 3, 29, 0, 0), anchor=_at(2026, 1, 1))
        second = next_due(rule, "Europe/London", after=first, anchor=_at(2026, 1, 1), previous=first)

        assert first == _at(2026, 3, 29, 0, 30)   # 02:00 local is 01:00 UTC, 30 minutes later: skipped
        assert second - first >= timedelta(minutes=60)

    def test_nothing_is_due_after_the_end(self) -> None:
        rule = ScheduleRule.every(60)
        anchor = _at(2026, 1, 1)

        assert next_due(rule, "UTC", after=anchor, anchor=anchor, end_at=anchor + timedelta(minutes=59)) is None

    def test_an_unknown_time_zone_is_refused(self) -> None:
        with pytest.raises(ValidationError):
            next_due(ScheduleRule.every(60), "Mars/Base", after=_at(2026, 1, 1), anchor=_at(2026, 1, 1))
