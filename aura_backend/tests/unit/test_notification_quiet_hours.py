"""Quiet hours: the window, the settings route, and what an older client cannot clear."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain.errors import ValidationError
from aura_core.domain.identifiers import UserId
from aura_core.domain.notifications import KINDS, NotificationSettings, QuietHours

pytest.importorskip("fastapi")

ALICE = UserId("alice")
T0 = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 5, hour, minute, tzinfo=timezone.utc)


class TestWindow:
    def test_off_is_never_quiet(self) -> None:
        assert not QuietHours(enabled=False).contains(at(23))

    def test_a_window_inside_one_day(self) -> None:
        q = QuietHours(enabled=True, start_minute=13 * 60, end_minute=15 * 60)
        assert q.contains(at(13)) and q.contains(at(14, 59)) and not q.contains(at(15)) and not q.contains(at(12, 59))

    def test_a_window_that_crosses_midnight(self) -> None:
        q = QuietHours(enabled=True, start_minute=22 * 60, end_minute=7 * 60)
        assert q.contains(at(22)) and q.contains(at(23, 59)) and q.contains(at(0)) and q.contains(at(6, 59))
        assert not q.contains(at(7)) and not q.contains(at(12)) and not q.contains(at(21, 59))

    def test_equal_bounds_are_an_empty_window_not_a_whole_day(self) -> None:
        assert not QuietHours(enabled=True, start_minute=60, end_minute=60).contains(at(1))

    def test_the_window_is_read_in_the_persons_time_zone(self) -> None:
        # 22:00 to 07:00 in Cairo (UTC+2 in December): 21:30 UTC is 23:30 there.
        q = QuietHours(enabled=True, timezone="Africa/Cairo")
        assert q.contains(at(21, 30)) and not q.contains(at(12))

    def test_bad_values_are_refused(self) -> None:
        for bad in (dict(start_minute=-1), dict(end_minute=1440), dict(timezone="Mars/Olympus"), dict(start_minute=True)):
            with pytest.raises(ValidationError):
                QuietHours(**bad)


def test_the_new_kinds_exist() -> None:
    assert {"session_finished", "session_failed", "chat_reply"} <= set(KINDS)
    assert NotificationSettings().as_dict()["kinds"]["chat_reply"] is True


class TestRoute:
    @staticmethod
    def _client(container):
        from fastapi.testclient import TestClient
        from tests.unit.test_notifications import _app

        return TestClient(_app(container))

    @staticmethod
    def _h(user: str = "alice") -> dict:
        return {"Authorization": f"Bearer {user}"}

    def test_quiet_hours_round_trip(self, container) -> None:
        q = {"enabled": True, "start": "23:00", "end": "06:00", "timezone": "Africa/Cairo"}
        with self._client(container) as client:
            assert client.get("/api/v3/me/notification-settings", headers=self._h()).json()["quiet_hours"]["enabled"] is False
            put = client.put("/api/v3/me/notification-settings", json={"disabled_kinds": [], "quiet_hours": q}, headers=self._h())
            got = client.get("/api/v3/me/notification-settings", headers=self._h()).json()
        assert put.status_code == 200 and got["quiet_hours"] == q

    def test_an_older_client_sending_only_kinds_keeps_the_quiet_hours(self, container) -> None:
        q = {"enabled": True, "start": "23:00", "end": "06:00", "timezone": "UTC"}
        with self._client(container) as client:
            client.put("/api/v3/me/notification-settings", json={"quiet_hours": q}, headers=self._h())
            client.put("/api/v3/me/notification-settings", json={"disabled_kinds": ["run_failed"]}, headers=self._h())
            got = client.get("/api/v3/me/notification-settings", headers=self._h()).json()
        assert got["quiet_hours"] == q and got["kinds"]["run_failed"] is False

    def test_a_bad_time_zone_or_minute_is_a_422_and_changes_nothing(self, container) -> None:
        with self._client(container) as client:
            for q in ({"enabled": True, "start": "00:00", "end": "00:01", "timezone": "Mars/Olympus"},
                      {"enabled": True, "start": "25:00", "end": "00:01", "timezone": "UTC"},
                      {"enabled": True, "start": "7:00", "end": "08:00", "timezone": "UTC"}):
                r = client.put("/api/v3/me/notification-settings", json={"quiet_hours": q}, headers=self._h())
                assert r.status_code == 422, r.text
            assert client.get("/api/v3/me/notification-settings", headers=self._h()).json()["quiet_hours"]["enabled"] is False

    def test_quiet_hours_are_per_person(self, container) -> None:
        q = {"enabled": True, "start": "00:00", "end": "01:00", "timezone": "UTC"}
        with self._client(container) as client:
            client.put("/api/v3/me/notification-settings", json={"quiet_hours": q}, headers=self._h("alice"))
            assert client.get("/api/v3/me/notification-settings", headers=self._h("bob")).json()["quiet_hours"]["enabled"] is False


    def test_push_enabled_round_trips_and_is_kept_when_omitted(self, container) -> None:
        with self._client(container) as client:
            assert client.get("/api/v3/me/notification-settings", headers=self._h()).json()["push_enabled"] is True
            client.put("/api/v3/me/notification-settings", json={"push_enabled": False}, headers=self._h())
            client.put("/api/v3/me/notification-settings", json={"disabled_kinds": ["run_failed"]}, headers=self._h())
            got = client.get("/api/v3/me/notification-settings", headers=self._h()).json()
        assert got["push_enabled"] is False and got["kinds"]["run_failed"] is False


def test_clock_helpers() -> None:
    from aura_core.domain.notifications import format_clock, parse_clock

    assert format_clock(1380) == "23:00" and parse_clock("06:05") == 365
    for bad in ("6:05", "24:00", "12:60", "abc", "12-30"):
        with pytest.raises(ValidationError):
            parse_clock(bad)
