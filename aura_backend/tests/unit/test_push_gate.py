"""Push follows the person's settings: a switched-off kind and quiet hours send nothing, and an
Engineer session's alert names only its kind."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.adapters.notifications import InMemoryNotificationSettingsStore
from aura_core.adapters.push_memory import InMemoryPushDeviceStore, RecordingPushSender
from aura_core.domain.identifiers import UserId
from aura_core.domain.notifications import NotificationSettings, QuietHours
from aura_core.push import PushNotifier

ALICE = "alice"


class _Clock:
    def __init__(self, hour: int) -> None:
        self.moment = datetime(2026, 12, 5, hour, 0, tzinfo=timezone.utc)
        self.mono = 0.0

    def now(self) -> datetime:
        return self.moment

    def tick(self) -> float:  # monotonic seconds; each call is 100 s later, past the rate limit
        self.mono += 100.0
        return self.mono


async def _setup(*, hour=12, disabled=(), quiet=None):
    sender = RecordingPushSender()
    settings = InMemoryNotificationSettingsStore()
    clock = _Clock(hour)
    notifier = PushNotifier(InMemoryPushDeviceStore(), sender, settings=settings, now=clock.now, clock=clock.tick)
    await notifier.register(ALICE, "phone", "tok", "android")
    if disabled or quiet:
        await settings.put(
            UserId(ALICE), NotificationSettings(disabled_kinds=frozenset(disabled), quiet_hours=quiet or QuietHours()),
            at=clock.moment,
        )
    return notifier, sender, clock


async def test_with_no_settings_everything_is_sent() -> None:
    notifier, sender, _ = await _setup()
    assert await notifier.notify_session_event(ALICE, kind="session_finished", session_id="s1") == 1
    assert await notifier.notify_approval_needed(ALICE, headline="rm -rf /", turn_id="t", session_id="s1") == 1
    assert len(sender.sent) == 2


async def test_a_switched_off_kind_sends_nothing_but_others_still_do() -> None:
    notifier, sender, _ = await _setup(disabled=("session_finished",))
    assert await notifier.notify_session_event(ALICE, kind="session_finished", session_id="s1") == 0
    assert await notifier.notify_session_event(ALICE, kind="session_failed", session_id="s1") == 1
    assert await notifier.notify_approval_needed(ALICE) == 1


async def test_quiet_hours_stop_every_kind_and_end_on_the_boundary() -> None:
    quiet = QuietHours(enabled=True, start_minute=22 * 60, end_minute=7 * 60)
    for hour, sent in ((23, 0), (3, 0), (7, 3), (12, 3), (21, 3)):
        notifier, sender, _ = await _setup(hour=hour, quiet=quiet)
        got = (
            await notifier.notify_session_event(ALICE, kind="session_finished", session_id="s")
            + await notifier.notify_approval_needed(ALICE)
            + await notifier.notify_task_update(ALICE, kind="plan_ready", task_id="k")
        )
        assert (got, len(sender.sent)) == (sent, sent), hour


async def test_a_push_inside_quiet_hours_does_not_use_up_the_rate_limit() -> None:
    quiet = QuietHours(enabled=True, start_minute=0, end_minute=60)
    sender = RecordingPushSender()
    settings = InMemoryNotificationSettingsStore()
    clock = _Clock(0)
    notifier = PushNotifier(InMemoryPushDeviceStore(), sender, settings=settings, now=clock.now, clock=lambda: 1.0)
    await notifier.register(ALICE, "phone", "tok", "android")
    await settings.put(UserId(ALICE), NotificationSettings(quiet_hours=quiet), at=clock.moment)
    assert await notifier.notify_approval_needed(ALICE) == 0
    clock.moment = datetime(2026, 12, 5, 2, 0, tzinfo=timezone.utc)  # quiet hours over, same monotonic second
    assert await notifier.notify_approval_needed(ALICE) == 1


async def test_a_session_alert_names_only_its_kind() -> None:
    notifier, sender, _ = await _setup()
    await notifier.notify_session_event(ALICE, kind="session_failed", session_id="s-42")
    message = sender.sent[0][1]
    assert message.data == {"type": "session_failed", "session_id": "s-42"}
    assert message.title == "AURA" and "s-42" not in message.body


async def test_the_headline_is_never_added_to_a_session_alert_even_with_detail_on() -> None:
    sender = RecordingPushSender()
    notifier = PushNotifier(InMemoryPushDeviceStore(), sender, include_detail=True)
    await notifier.register(ALICE, "phone", "tok", "android")
    await notifier.notify_session_event(ALICE, kind="session_finished", session_id="s")
    assert "headline" not in sender.sent[0][1].body.lower() and sender.sent[0][1].body == "A session has finished."


async def test_an_unknown_kind_is_not_sent() -> None:
    notifier, sender, _ = await _setup()
    assert await notifier.notify_session_event(ALICE, kind="payment_received") == 0 and not sender.sent


async def test_unreadable_settings_fail_open() -> None:
    class Broken:
        async def get(self, owner):
            raise ConnectionError("db down")

    sender = RecordingPushSender()
    notifier = PushNotifier(InMemoryPushDeviceStore(), sender, settings=Broken())
    await notifier.register(ALICE, "phone", "tok", "android")
    assert await notifier.notify_approval_needed(ALICE) == 1


async def test_push_switched_off_stops_every_kind() -> None:
    sender = RecordingPushSender()
    settings = InMemoryNotificationSettingsStore()
    notifier = PushNotifier(InMemoryPushDeviceStore(), sender, settings=settings)
    await notifier.register(ALICE, "phone", "tok", "android")
    await settings.put(UserId(ALICE), NotificationSettings(push_enabled=False), at=datetime(2026, 12, 5, tzinfo=timezone.utc))
    assert await notifier.notify_approval_needed(ALICE) == 0
    assert await notifier.notify_session_event(ALICE, kind="session_failed", session_id="s") == 0
    assert await notifier.notify_task_update(ALICE, kind="plan_ready", task_id="t") == 0 and not sender.sent
