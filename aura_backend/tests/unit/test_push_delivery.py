"""Alerts that arrive (docs/plans/phone-alerts_plan.md): where the server's Firebase key comes from, one
more try after a passing failure, one nudge per session, a lifetime that ends with the approval, the
test alert, and an inbox row that opens the same page as the alert. Driven with the real notifier,
stores and container; the only double is a sender that delivers to a list."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from aura_core.adapters.push_memory import InMemoryPushDeviceStore, RecordingPushSender
from aura_core.api import Principal, build_app
from aura_core.config.settings import PushSettings, load_settings
from aura_core.container import Container
from aura_core.domain.errors import AuthenticationError
from aura_core.domain.identifiers import UserId
from aura_core.domain.push import PushDevice, PushMessage, PushOutcome
from aura_core.observability.metrics import Metrics
from aura_core.push import PushNotifier
from tests.unit.test_autonomy_profile import CAPS

_ACCOUNT = {"type": "service_account", "project_id": "p", "client_email": "a@p.example", "private_key": "not-a-real-key"}


@pytest.fixture(autouse=True)
def _no_credentials(monkeypatch):
    for name in (*PushSettings.CREDENTIALS_ENVS, "AURA_PUSH_ENABLED", "AURA_PUSH_FCM_CREDENTIALS_FILE"):
        monkeypatch.delenv(name, raising=False)


class ScriptedSender:
    """Answers with each outcome in turn, then delivers."""

    def __init__(self, *outcomes) -> None:
        self.outcomes = list(outcomes)
        self.sent: list[tuple[PushDevice, PushMessage]] = []

    async def send(self, device, message):
        self.sent.append((device, message))
        return self.outcomes.pop(0) if self.outcomes else PushOutcome("delivered")


def _notifier(sender, **kwargs):
    store = InMemoryPushDeviceStore()
    return PushNotifier(store, sender, retry_delay_s=0, **kwargs), store


async def _settle(notifier) -> None:
    while notifier._retries:
        await asyncio.gather(*list(notifier._retries))


class TestCredentials:
    def _container(self) -> Container:
        return Container(load_settings(refresh=True, validate=False))

    def test_the_key_sign_in_uses_is_enough_once_push_is_on(self, monkeypatch) -> None:
        monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", json.dumps(_ACCOUNT))
        assert self._container().push_notifier.delivering is False, "the switch is still the owner's"
        monkeypatch.setenv("AURA_PUSH_ENABLED", "true")
        assert self._container().push_notifier.delivering is True

    def test_a_push_only_key_wins_over_the_shared_one(self, monkeypatch) -> None:
        monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", json.dumps(_ACCOUNT))
        monkeypatch.setenv("AURA_PUSH_FCM_CREDENTIALS_JSON", json.dumps({**_ACCOUNT, "project_id": "push"}))
        assert PushSettings.from_env().credentials_info["project_id"] == "push"

    @pytest.mark.parametrize("raw", ["{not json", "[]", json.dumps({"type": "authorized_user"}),
                                     json.dumps({**_ACCOUNT, "private_key": ""})])
    def test_a_value_that_is_not_a_service_account_leaves_push_off(self, monkeypatch, raw) -> None:
        monkeypatch.setenv("AURA_PUSH_ENABLED", "true")
        monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", raw)
        assert PushSettings.from_env().credentials_info is None
        assert self._container().push_notifier.delivering is False

    def test_the_key_never_shows_in_the_settings(self, monkeypatch) -> None:
        monkeypatch.setenv("FIREBASE_CREDENTIALS_JSON", json.dumps(_ACCOUNT))
        assert "not-a-real-key" not in repr(PushSettings.from_env())


class TestRetry:
    async def test_a_passing_failure_is_tried_once_more(self) -> None:
        sender = ScriptedSender(PushOutcome("error", "UnavailableError", retryable=True))
        notifier, _ = _notifier(sender)
        await notifier.register("alice", "p", "tok", "android")
        assert await notifier.notify_approval_needed("alice") == 0
        await _settle(notifier)
        assert len(sender.sent) == 2

    async def test_only_once_more_and_never_for_a_lasting_failure(self) -> None:
        busy = PushOutcome("error", "UnavailableError", retryable=True)
        sender = ScriptedSender(busy, busy, busy)
        notifier, _ = _notifier(sender)
        await notifier.register("alice", "p", "tok", "android")
        await notifier.notify_approval_needed("alice")
        await _settle(notifier)
        assert len(sender.sent) == 2
        lasting = ScriptedSender(PushOutcome("error", "InvalidArgumentError"))
        notifier, store = _notifier(lasting)
        await notifier.register("alice", "p", "tok", "android")
        await notifier.notify_approval_needed("alice")
        await _settle(notifier)
        assert len(lasting.sent) == 1 and len(await store.for_user("alice")) == 1

    async def test_a_send_that_hangs_is_cut_off_and_tried_again(self) -> None:
        class Hangs(ScriptedSender):
            async def send(self, device, message):
                self.sent.append((device, message))
                if len(self.sent) == 1:
                    await asyncio.sleep(60)
                return PushOutcome("delivered")

        sender = Hangs()
        notifier, _ = _notifier(sender, send_timeout_s=0.02)
        await notifier.register("alice", "p", "tok", "android")
        assert await asyncio.wait_for(notifier.notify_approval_needed("alice"), 5) == 0
        await _settle(notifier)
        assert len(sender.sent) == 2

    async def test_one_unreachable_phone_does_not_stop_the_other(self) -> None:
        class OneBreaks(ScriptedSender):
            async def send(self, device, message):
                if device.token == "bad":
                    raise RuntimeError("boom")
                return await super().send(device, message)

        sender = OneBreaks()
        notifier, _ = _notifier(sender)
        await notifier.register("alice", "a", "bad", "android")
        await notifier.register("alice", "b", "good", "android")
        assert await notifier.notify_approval_needed("alice") == 1

    async def test_every_outcome_is_counted_by_kind(self) -> None:
        metrics = Metrics(enabled=True)
        sender = ScriptedSender(PushOutcome("invalid_token", "UnregisteredError"))
        notifier, _ = _notifier(sender, metrics=metrics)
        await notifier.register("alice", "p", "tok", "android")
        await notifier.notify_task_update("alice", kind="plan_ready", task_id="t")
        await notifier.register("alice", "p", "tok-2", "android")
        await notifier.notify_task_update("alice", kind="plan_ready", task_id="t")
        read = lambda outcome: metrics.push_sends.labels(kind="plan_ready", outcome=outcome)._value.get()  # noqa: E731
        assert (read("invalid_token"), read("delivered")) == (1, 1)


class TestOneNudgePerSession:
    async def test_two_sessions_waiting_at_once_are_two_alerts(self) -> None:
        sender = RecordingPushSender()
        notifier, _ = _notifier(sender, clock=lambda: 100.0)
        await notifier.register("alice", "p", "tok", "android")
        assert await notifier.notify_approval_needed("alice", session_id="s1") == 1
        assert await notifier.notify_approval_needed("alice", session_id="s1") == 0
        assert await notifier.notify_approval_needed("alice", session_id="s2") == 1
        assert await notifier.notify_approval_needed("alice", session_id="s2", task_id="t1") == 1
        keys = [m.collapse_key for _, m in sender.sent]
        assert len(set(keys)) == 3, "one must not replace another that has not been delivered yet"

    async def test_an_approval_alert_expires_with_the_approval(self) -> None:
        sender = RecordingPushSender()
        notifier, _ = _notifier(sender)
        await notifier.register("alice", "p", "tok", "android")
        await notifier.notify_approval_needed("alice", session_id="s1")
        await notifier.notify_approval_needed("alice", session_id="s2", ttl_s=86_400)
        await notifier.notify_task_update("alice", kind="task_finished", task_id="t")
        assert [m.ttl_s for _, m in sender.sent] == [3600, 86_400, None]


class TestFirebaseMessage:
    """The real SDK's message and error types; nothing is sent."""

    def test_the_message_names_the_channel_the_tag_and_the_lifetime(self) -> None:
        messaging = pytest.importorskip("firebase_admin.messaging")
        from aura_core.adapters.fcm_push import FcmPushSender

        device = PushDevice("alice", "p", "tok", "android", datetime(2026, 12, 29, tzinfo=timezone.utc))
        note = FcmPushSender.build_message(
            device, PushMessage("AURA", "Hi", data={"type": "test"}, collapse_key="k", ttl_s=60))
        wire = json.loads(str(note))  # the SDK's own encoder, which also validates the message
        assert wire["android"]["ttl"] == "60s" and wire["android"]["priority"] == "high"
        assert wire["android"]["notification"] == {"channel_id": "aura_alerts", "tag": "k"}
        assert wire["apns"]["headers"]["apns-collapse-id"] == "k" and "apns-expiration" in wire["apns"]["headers"]
        assert messaging is not None

    def test_errors_are_sorted_by_what_they_mean(self) -> None:
        messaging = pytest.importorskip("firebase_admin.messaging")
        from firebase_admin import exceptions

        from aura_core.adapters.fcm_push import _classify

        assert _classify(messaging.UnregisteredError("tok")).status == "invalid_token"
        assert _classify(messaging.SenderIdMismatchError("tok")).status == "invalid_token"
        assert _classify(exceptions.UnavailableError("tok")) == PushOutcome("error", "UnavailableError", retryable=True)
        assert _classify(messaging.QuotaExceededError("tok")).retryable is True
        for lasting in (exceptions.InvalidArgumentError("tok"), exceptions.PermissionDeniedError("tok"),
                        exceptions.UnauthenticatedError("tok"), RuntimeError("tok")):
            outcome = _classify(lasting)
            assert outcome.status == "error" and outcome.retryable is False and "tok" not in outcome.detail


class TestTestAlert:
    async def test_it_goes_to_that_device_of_that_person_only(self) -> None:
        sender = RecordingPushSender()
        notifier, _ = _notifier(sender)
        await notifier.register("alice", "phone", "tok-a", "android")
        await notifier.register("alice", "tablet", "tok-b", "android")
        await notifier.register("bob", "bobs", "tok-c", "android")
        assert await notifier.send_test("alice", "phone") == "sent"
        assert [d.token for d, _ in sender.sent] == ["tok-a"]
        assert await notifier.send_test("alice", "bobs") == "not_registered"
        assert len(sender.sent) == 1

    async def test_what_it_answers(self) -> None:
        now = [100.0]
        notifier, _ = _notifier(None)
        assert await notifier.send_test("alice", "phone") == "off"
        broken = PushOutcome("error", "InvalidArgumentError")
        notifier, store = _notifier(ScriptedSender(broken, PushOutcome("invalid_token")), clock=lambda: now[0])
        await notifier.register("alice", "phone", "tok", "android")
        assert await notifier.send_test("alice", "phone") == "failed"
        assert await notifier.send_test("alice", "phone") == "too_soon"
        now[0] += 60
        assert await notifier.send_test("alice", "phone") == "not_registered"
        assert await store.for_user("alice") == []

    async def test_it_ignores_the_persons_switches(self, container) -> None:
        from aura_core.domain.notifications import NotificationSettings

        sender = RecordingPushSender()
        notifier = container.push_notifier
        notifier._sender = sender
        await container.notification_settings.put(
            UserId("alice"), NotificationSettings(push_enabled=False), at=datetime.now(timezone.utc))
        await notifier.register("alice", "phone", "tok", "android")
        assert await notifier.notify_approval_needed("alice") == 0
        assert await notifier.send_test("alice", "phone") == "sent"

    def test_the_route_reaches_the_callers_own_device_in_their_language(self, container) -> None:
        async def authenticator(request):
            name = request.headers.get("authorization", "")[7:]
            if name not in ("alice", "bob"):
                raise AuthenticationError("unknown principal")
            return Principal(user_id=UserId(name), role="Developer", capabilities=CAPS)

        client = TestClient(build_app(container, authenticator=authenticator))
        alice, bob = {"Authorization": "Bearer alice", "X-Client-Language": "ar"}, {"Authorization": "Bearer bob"}
        body = {"device_id": "pixel", "token": "tok-1", "platform": "android"}
        assert client.post("/api/v3/push/devices", headers=alice, json=body).status_code == 200
        path = "/api/v3/push/devices/pixel/test"
        assert client.post(path, headers=alice).json() == {"status": "off"}
        container.push_notifier._sender = sender = RecordingPushSender()
        assert client.post(path, headers=bob).json() == {"status": "not_registered"}
        assert client.post(path, headers=alice).json() == {"status": "sent"}
        assert [m.body for _, m in sender.sent] == ["التنبيهات شغالة على الموبايل ده."]
        assert client.post(path).status_code in (401, 403)


class TestInboxRowOpensTheSamePage:
    async def _hold(self, store, **kwargs):
        from aura_core.execution.confirmations import PendingCall
        from aura_core.domain.identifiers import PlanId
        from aura_core.domain.planning import Goal, Plan

        return await store.issue(
            user_id="alice", agent="engineer", message="m", plan=Plan(id=PlanId.new(), goal=Goal(description="g"), steps=()), tainted=False,
            calls=[PendingCall(step_id="1", call_id="c", tool="git_push", arguments={})], **kwargs)

    async def test_a_held_call_says_which_session_and_task_it_belongs_to(self, container) -> None:
        from aura_core.domain.cloud_sessions import CloudSession, CloudSessionPayload

        at = datetime(2026, 12, 29, tzinfo=timezone.utc)
        await container.cloud_sessions.create_or_get(CloudSession(
            session_id="cs-1", owner_id="alice", repo="acme/api", status="running", created_at=at,
            updated_at=at, last_activity_at=at, payload=CloudSessionPayload(title="t").validated()))
        await self._hold(container.tool_confirmations, session_id="cs-1")
        await self._hold(container.tool_confirmations, session_id="plain", task_id="task-1")
        rows = await container.notification_store.list(UserId("alice"))
        params = {r.params["session_id"]: r.params for r in rows}
        assert params["cs-1"]["session_kind"] == "cloud" and "task_id" not in params["cs-1"]
        assert params["plain"]["session_kind"] == "local" and params["plain"]["task_id"] == "task-1"

    async def test_a_lookup_that_fails_still_stores_the_row(self, container) -> None:
        async def broken(user_id, session_id):
            raise RuntimeError("db down")

        container.tool_confirmations._resolve_session = broken
        assert await self._hold(container.tool_confirmations, session_id="s")
        (row,) = await container.notification_store.list(UserId("alice"))
        assert row.params["session_id"] == "s" and "session_kind" not in row.params


class TestCloudSessionEnds:
    async def test_the_inbox_and_the_phone_name_the_cloud_session(self, container) -> None:
        container.push_notifier._sender = sender = RecordingPushSender()
        await container.push_notifier.register("alice", "p", "tok", "android")
        await container._announce_cloud_session_end("alice", "cs-1", "done")
        await container._announce_cloud_session_end("alice", "cs-1", "failed")
        await asyncio.gather(*list(container._alert_tasks))
        assert [m.data for _, m in sender.sent] == [
            {"type": kind, "session_id": "cs-1", "session_kind": "cloud"} for kind in ("session_finished", "session_failed")]
        rows = await container.notification_store.list(UserId("alice"))
        assert {(r.kind, r.params["session_kind"]) for r in rows} == {
            ("session_finished", "cloud"), ("session_failed", "cloud")}


def test_the_app_makes_the_channel_the_server_names() -> None:
    from pathlib import Path

    from aura_core.adapters.fcm_push import ANDROID_CHANNEL_ID

    kotlin = Path(__file__).resolve().parents[3] / "aura_client/android/app/src/main/kotlin/com/auraai/aura_client/AlertChannel.kt"
    assert f'const val ID = "{ANDROID_CHANNEL_ID}"' in kotlin.read_text(encoding="utf-8")
