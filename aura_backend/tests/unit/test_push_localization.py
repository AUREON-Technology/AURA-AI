"""Push titles and bodies in Arabic and English, with a safe English fallback (KAN-335).

Driven through the real ``PushNotifier`` and a recording sender. The routing fields (``type``,
``session_kind``, ``link_id`` ...) must not change with the language: only the words do.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.adapters.push_memory import InMemoryPushDeviceStore, RecordingPushSender
from aura_core.config.settings import AuraSettings
from aura_core.domain.notifications import NotificationKind
from aura_core.domain.push import PushDevice
from aura_core.push import PushNotifier
from aura_core.push.copy import _COPY, push_language, push_text

_USER = "alice"
_HEADLINE = "run `rm -rf build` in /srv/secret-project"


async def _notifier(*, include_detail: bool = False, resolver=None) -> tuple[PushNotifier, RecordingPushSender]:
    sender, store = RecordingPushSender(), InMemoryPushDeviceStore()
    await store.upsert(PushDevice(_USER, "phone", "tok", "android", datetime(2026, 12, 21, tzinfo=timezone.utc)))
    ticks = iter(range(10_000, 10**6, 100))  # each push is past the per-user rate limit
    return PushNotifier(store, sender, include_detail=include_detail, session_resolver=resolver,
                        clock=lambda: float(next(ticks))), sender


def _last(sender: RecordingPushSender):
    return sender.sent[-1][1]


class TestCatalogue:
    def test_every_message_has_both_languages(self) -> None:
        for key, languages in _COPY.items():
            assert set(languages) == {"ar", "en"}, key
            for title, body in languages.values():
                assert title.strip() and body.strip(), key

    @pytest.mark.parametrize("value", [None, "", "fr", "zz-ZZ", "klingon", 7, "x" * 80])
    def test_anything_unsupported_falls_back_to_english(self, value) -> None:
        assert push_language(value) == "en"
        assert push_text("chat_reply", value) == push_text("chat_reply", "en")

    @pytest.mark.parametrize("value", ["ar", "AR", "ar-EG", "ar_SA"])
    def test_regional_arabic_tags_are_arabic(self, value) -> None:
        assert push_language(value) == "ar"

    def test_no_arabic_copy_is_the_english_copy(self) -> None:
        for key, languages in _COPY.items():
            assert languages["ar"][1] != languages["en"][1], key


class TestApproval:
    async def test_english_is_the_default_and_unchanged(self) -> None:
        notifier, sender = await _notifier()
        await notifier.notify_approval_needed(_USER, turn_id="t", session_id="s")
        assert (_last(sender).title, _last(sender).body) == ("AURA needs you", "A step is waiting for your approval.")

    async def test_arabic_words_keep_the_same_routing_fields(self) -> None:
        notifier, sender = await _notifier()
        await notifier.notify_approval_needed(_USER, turn_id="t", session_id="s")
        english = dict(_last(sender).data)
        await notifier.notify_approval_needed(_USER, turn_id="t", session_id="s", language="ar")
        arabic = _last(sender)
        assert arabic.title == "AURA محتاجك" and arabic.body == "في خطوة مستنية موافقتك."
        assert dict(arabic.data) == english, "the language must never change what the tap opens"

    @pytest.mark.parametrize("language", ["ar", "en", None, "fr"])
    async def test_generic_text_never_carries_the_held_action(self, language) -> None:
        notifier, sender = await _notifier(include_detail=False)
        await notifier.notify_approval_needed(_USER, headline=_HEADLINE, session_id="s", language=language)
        message = _last(sender)
        assert "secret-project" not in message.body and "rm -rf" not in message.body
        assert message.body == push_text("approval_needed", language)[1]

    async def test_detail_is_added_untranslated_only_when_enabled(self) -> None:
        notifier, sender = await _notifier(include_detail=True)
        await notifier.notify_approval_needed(_USER, headline=_HEADLINE, session_id="s", language="ar")
        assert _last(sender).body == _HEADLINE and _last(sender).title == "AURA محتاجك"

    @pytest.mark.parametrize(
        ("session_kind", "link_id", "extra"),
        [("ide", "link-1", {}), ("cloud", "", {}), ("local", "", {"task_id": "task-1"}),
         ("agent_run", "", {"run_id": "run-1", "agent_id": "agent-1"})],
    )
    async def test_session_kind_and_link_id_survive_in_arabic(self, session_kind, link_id, extra) -> None:
        sessions = {"s-1": (session_kind, link_id)}

        async def resolver(user_id: str, session_id: str) -> tuple[str, str]:
            return sessions[session_id]

        notifier, sender = await _notifier(resolver=resolver)
        kwargs = dict(extra)
        if session_kind == "agent_run":
            kwargs["session_kind"] = "agent_run"
        else:
            kwargs["session_id"] = "s-1"
        await notifier.notify_approval_needed(_USER, turn_id="t", language="ar", **kwargs)
        data = dict(_last(sender).data)
        assert data["session_kind"] == session_kind
        assert data.get("link_id", "") == link_id
        for key, value in extra.items():
            assert data[key] == value


class TestOtherKinds:
    async def test_each_kind_has_arabic_and_english_words_and_the_same_data(self) -> None:
        notifier, sender = await _notifier()
        calls = {
            "plan_ready": lambda lang: notifier.notify_task_update(_USER, kind="plan_ready", task_id="k", language=lang),
            "task_finished": lambda lang: notifier.notify_task_update(_USER, kind="task_finished", task_id="k", language=lang),
            "chat_reply": lambda lang: notifier.notify_chat_reply(_USER, session_id="s", link_id="l", language=lang),
            "session_finished": lambda lang: notifier.notify_session_event(
                _USER, kind=NotificationKind.SESSION_FINISHED, session_id="s", link_id="l", language=lang),
            "session_failed": lambda lang: notifier.notify_session_event(
                _USER, kind=NotificationKind.SESSION_FAILED, session_id="s", link_id="l", language=lang),
            "task_reminder": lambda lang: notifier.notify_task_reminder(_USER, task_id="k", language=lang),
            "agent_paused": lambda lang: notifier.notify_agent_paused(_USER, agent_id="a", language=lang),
        }
        for key, send in calls.items():
            assert await send("en") == 1, key
            english = _last(sender)
            assert (english.title, english.body) == push_text(key, "en"), key
            assert await send("ar") == 1, key
            arabic = _last(sender)
            assert (arabic.title, arabic.body) == push_text(key, "ar"), key
            assert dict(arabic.data) == dict(english.data), key
            assert arabic.collapse_key == english.collapse_key, key
        assert dict(_last(sender).data) == {"type": "agent_paused", "agent_id": "a"}

    async def test_session_events_keep_link_id_and_the_ide_kind(self) -> None:
        notifier, sender = await _notifier()
        await notifier.notify_chat_reply(_USER, session_id="s", link_id="link-7", language="ar")
        assert dict(_last(sender).data) == {
            "type": "chat_reply", "session_id": "s", "link_id": "link-7", "session_kind": "ide"}


class TestKernelPassesTheTurnsLanguage:
    async def test_an_arabic_message_gives_an_arabic_push(self, container) -> None:
        from aura_core.domain.identifiers import SessionId, TurnId, UserId
        from aura_core.kernel.kernel import TurnRequest

        sender, store = RecordingPushSender(), InMemoryPushDeviceStore()
        await store.upsert(PushDevice("u1", "phone", "tok", "android", datetime(2026, 12, 21, tzinfo=timezone.utc)))
        notifier = PushNotifier(store, sender)
        kernel = container.kernel
        original = kernel._deps.push_notifier
        kernel._deps.push_notifier = notifier
        try:
            request = TurnRequest(user_id=UserId("u1"), session_id=SessionId("s1"), message="اعمل الخطوة دي",
                                  preferred_language="en")
            kernel._push_approval_needed(request, TurnId("t1"), [{"headline": "x"}])
            import asyncio
            await asyncio.gather(*list(kernel._lesson_tasks))
        finally:
            kernel._deps.push_notifier = original
        assert _last(sender).body == push_text("approval_needed", "ar")[1]


class TestRememberedLanguage:
    """No stored profile and no database: the app's last ``X-Client-Language`` is kept in the cache."""

    async def _with_cache(self):
        from aura_core.llm.cache import InMemoryCache

        sender, store, cache = RecordingPushSender(), InMemoryPushDeviceStore(), InMemoryCache(max_entries=64)
        await store.upsert(PushDevice(_USER, "phone", "tok", "android", datetime(2026, 12, 21, tzinfo=timezone.utc)))
        ticks = iter(range(10_000, 10**6, 100))
        return PushNotifier(store, sender, language_cache=cache, clock=lambda: float(next(ticks))), sender, cache

    async def test_a_push_with_no_request_uses_the_last_seen_language(self) -> None:
        notifier, sender, _ = await self._with_cache()
        await notifier.remember_language(_USER, "ar-EG")
        await notifier.notify_task_update(_USER, kind="plan_ready", task_id="k")
        assert (_last(sender).title, _last(sender).body) == push_text("plan_ready", "ar")
        await notifier.notify_chat_reply(_USER, session_id="s", link_id="l")
        assert _last(sender).body == push_text("chat_reply", "ar")[1]

    async def test_an_explicit_language_beats_the_remembered_one(self) -> None:
        notifier, sender, _ = await self._with_cache()
        await notifier.remember_language(_USER, "ar")
        await notifier.notify_task_update(_USER, kind="task_finished", task_id="k", language="en")
        assert _last(sender).body == push_text("task_finished", "en")[1]

    async def test_nothing_remembered_means_english(self) -> None:
        notifier, sender, _ = await self._with_cache()
        await notifier.notify_task_update(_USER, kind="plan_ready", task_id="k")
        assert _last(sender).body == push_text("plan_ready", "en")[1]

    async def test_the_latest_value_wins_and_junk_is_ignored(self) -> None:
        notifier, sender, cache = await self._with_cache()
        await notifier.remember_language(_USER, "ar")
        await notifier.remember_language(_USER, "../../etc/passwd")
        await notifier.remember_language(_USER, None)
        assert await cache.get(f"push:lang:{_USER}") == b"ar"
        await notifier.remember_language(_USER, "en-US")
        await notifier.notify_task_update(_USER, kind="plan_ready", task_id="k")
        assert _last(sender).body == push_text("plan_ready", "en")[1]

    async def test_an_unreadable_cache_falls_back_to_english_and_still_sends(self) -> None:
        notifier, sender, _ = await self._with_cache()

        class _Broken:
            async def get(self, key): raise RuntimeError("down")
            async def set(self, key, value, *, ttl_s=None): raise RuntimeError("down")

        notifier._language_cache = _Broken()
        await notifier.remember_language(_USER, "ar")  # must not raise
        assert await notifier.notify_task_update(_USER, kind="plan_ready", task_id="k") == 1
        assert _last(sender).body == push_text("plan_ready", "en")[1]

    def test_the_chat_route_remembers_the_header(self, container) -> None:
        from fastapi.testclient import TestClient

        from aura_core.api import Principal, build_app
        from aura_core.domain import UserId

        async def authenticate(request) -> Principal:
            return Principal(user_id=UserId("lang-user"), email="lang@example.com")

        body = {"message": "hello", "session_id": "s-lang"}
        with TestClient(build_app(container, authenticator=authenticate)) as client:
            assert client.post("/api/v3/chat", json=body, headers={"X-Client-Language": "ar"}).status_code == 200
            import asyncio

            stored = asyncio.run(container.cache_backend.get("push:lang:lang-user"))
        assert stored == b"ar"


class TestProductionRefusesDetail:
    """The lock-screen text stays generic where it matters: ``include_detail`` cannot be turned on in
    staging or production (the detail is a held action's headline, shown on a locked phone)."""

    @pytest.fixture(autouse=True)
    def _clean(self, monkeypatch) -> None:
        import os

        for key in [k for k in os.environ if k.startswith("AURA_")]:
            monkeypatch.delenv(key, raising=False)
        monkeypatch.delenv("TESTING", raising=False)

    @pytest.mark.parametrize("environment", ["staging", "production"])
    def test_include_detail_is_refused(self, monkeypatch, environment) -> None:
        from aura_core.domain.errors import ConfigurationError

        monkeypatch.setenv("AURA_ENVIRONMENT", environment)
        monkeypatch.setenv("AURA_PUSH_INCLUDE_DETAIL", "true")
        with pytest.raises(ConfigurationError) as caught:
            AuraSettings.from_env().validate()
        assert any("AURA_PUSH_INCLUDE_DETAIL must be false" in p for p in caught.value.details["problems"])

    def test_it_stays_available_in_development(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_PUSH_INCLUDE_DETAIL", "true")
        assert AuraSettings.from_env().push.include_detail is True
