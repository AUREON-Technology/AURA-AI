"""Tell a person's registered phones that something needs them (ADR-060).

Used for one thing today: a turn is waiting for their approval. The message is generic on purpose
(see ``domain/push.py``); with ``include_detail`` the held action's one-line headline is added, which
the operator must opt into because it will be shown on a lock screen.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable

from ..domain.notifications import NotificationKind, NotificationSettings
from ..domain.push import MAX_TOKEN_CHARS, PLATFORMS, PushDevice, PushMessage
from ..observability.logging import get_logger
from ..ports.push import PushDeviceStore, PushSender
from ..text.language import normalize_language
from .copy import DEFAULT_LANGUAGE, push_text

__all__ = ["PushNotifier", "SESSION_KINDS"]

#: Where an approval push should open (FR-UX-01): the phone's own chat, a phone-linked IDE session, a
#: cloud session, or the paused run of an unattended agent. The client's ``routeForPush`` keys on it.
SESSION_KINDS = ("local", "ide", "cloud", "agent_run")

logger = get_logger("push")

#: One approval push per user per this many seconds: a turn that holds five calls, or two turns
#: finishing together, is one nudge, not a burst.
MIN_INTERVAL_S = 20.0

#: How long the app's last-seen display language is kept (KAN-335). Refreshed by every request that
#: carries ``X-Client-Language``, so a person who still uses the app never loses it.
LANGUAGE_TTL_S = 90 * 24 * 3600


class PushNotifier:
    def __init__(
        self, store: PushDeviceStore, sender: PushSender | None, *, include_detail: bool = False,
        clock: Callable[[], float] = time.monotonic, metrics: Any = None,
        settings: Any = None, wall_clock: Callable[[], datetime] | None = None,
        session_resolver: Any = None, language_cache: Any = None,
    ) -> None:
        self._store = store
        self._sender = sender
        self._detail = include_detail
        self._clock = clock
        self._metrics = metrics
        self._last: dict[str, float] = {}
        self._last_reply: dict[str, float] = {}
        #: The person's notification settings (kinds, push switch, quiet hours). Without a store,
        #: every push is allowed -- the behaviour before settings were consulted.
        self._settings = settings
        self._wall = wall_clock or (lambda: datetime.now(timezone.utc))
        #: ``async (user_id, session_id) -> (session_kind, link_id)``: which kind of session a held call
        #: belongs to, so the tap opens the page that shows the approval (UX-002). Without one every
        #: approval push says ``local``, as before.
        self._resolve_session = session_resolver
        #: The shared cache (no database): holds each person's last ``X-Client-Language``, so a push
        #: with no request behind it (a task finishing, a chat reply) still speaks their language.
        self._language_cache = language_cache
        self._language_seen: dict[str, str] = {}

    @property
    def delivering(self) -> bool:
        """Whether a sender is configured. Registration works either way (tokens wait for one)."""
        return self._sender is not None

    @staticmethod
    def _language_key(user_id: str) -> str:
        return f"push:lang:{user_id}"

    async def remember_language(self, user_id: str, language: object) -> None:
        """Keep the app's display language (``X-Client-Language``) for later pushes. Never raises; a
        value that is not ``ar``/``en`` is ignored, and an unchanged one is not written again."""
        code = normalize_language(language)
        if code is None or self._language_cache is None or self._language_seen.get(user_id) == code:
            return
        try:
            await self._language_cache.set(self._language_key(user_id), code.encode(), ttl_s=LANGUAGE_TTL_S)
            self._language_seen[user_id] = code
            if len(self._language_seen) > 5000:
                self._language_seen.clear()
        except Exception:  # noqa: BLE001 -- a nicety; never fails the request that carried the header
            logger.warning("could not remember the client language", exc_info=False)

    async def _language_for(self, user_id: str, language: object = None) -> str:
        """The words' language: the one given, else the person's last-seen one, else English."""
        code = normalize_language(language)
        if code is None and self._language_cache is not None:
            try:
                stored = await self._language_cache.get(self._language_key(user_id))
                code = normalize_language(stored.decode() if stored else None)
            except Exception:  # noqa: BLE001
                code = None
        return code or DEFAULT_LANGUAGE

    async def register(self, user_id: str, device_id: str, token: str, platform: str) -> PushDevice:
        device_id, token, platform = device_id.strip(), token.strip(), platform.strip().lower()
        if not device_id or len(device_id) > 128:
            raise ValueError("device_id must be 1-128 characters")
        if not token or len(token) > MAX_TOKEN_CHARS:
            raise ValueError("token must be 1-%d characters" % MAX_TOKEN_CHARS)
        if platform not in PLATFORMS:
            raise ValueError("platform must be one of: " + ", ".join(PLATFORMS))
        device = PushDevice(user_id, device_id, token, platform, datetime.now(timezone.utc))
        await self._store.upsert(device)
        return device

    async def unregister(self, user_id: str, device_id: str) -> bool:
        return await self._store.remove(user_id, device_id)

    async def devices_of(self, user_id: str) -> list[Any]:
        """The person's registered devices (data export, KAN-229). The caller must not reveal ``token``."""
        return list(await self._store.for_user(user_id))

    async def erase_user(self, user_id: str) -> int:
        """Account erasure: forget every push token the person registered."""
        return await self._store.delete_for_user(user_id)

    async def _allowed(self, user_id: str, kind: str) -> bool:
        """Whether the person's settings let a push of ``kind`` go out now. A settings read that fails
        allows it: a push is a nudge, and a database blip must not silence an approval request."""
        if self._settings is None:
            return True
        try:
            from ..domain.identifiers import UserId

            stored = await self._settings.get(UserId(user_id)) or NotificationSettings()
            return stored.push_allowed(kind, self._wall())
        except Exception:  # noqa: BLE001
            logger.warning("could not read notification settings; allowing the push", exc_info=False)
            return True

    async def _session_of(self, user_id: str, session_id: str) -> tuple[str, str]:
        """``(session_kind, link_id)`` for a session; ``("local", "")`` when it cannot be told."""
        if self._resolve_session is not None and session_id:
            try:
                kind, link = await self._resolve_session(user_id, session_id)
                if kind in SESSION_KINDS:
                    return kind, link or ""
            except Exception:  # noqa: BLE001 -- a push is a nudge; a lookup failure must not lose it
                logger.warning("could not tell the session kind; sending a local approval push", exc_info=False)
        return "local", ""

    async def notify_approval_needed(self, user_id: str, *, headline: str = "", turn_id: str = "",
                                     session_id: str = "", task_id: str = "", session_kind: str = "",
                                     link_id: str = "", run_id: str = "", agent_id: str = "",
                                     language: str | None = None) -> int:
        """Push "something is waiting for you" to the user's devices; how many accepted it. Never
        raises: a push is a nicety and must not break the turn that triggered it.

        ``session_kind`` (``local``, ``ide``, ``cloud``, ``agent_run``) and ``link_id`` tell the phone which
        page shows the approval card. Left empty they are worked out from ``session_id``; an unattended
        agent run (R9c) passes ``session_kind="agent_run"`` with its ``run_id`` and ``agent_id``.

        ``language`` (``ar``/``en``, KAN-335) picks the words; without one the person's last-seen app
        language is used, else English. The headline
        added by ``include_detail`` is the held action's own text and is never translated."""
        if self._sender is None:
            return 0
        if not await self._allowed(user_id, NotificationKind.APPROVAL_PENDING):
            return 0
        now = self._clock()
        last = self._last.get(user_id)
        if last is not None and now - last < MIN_INTERVAL_S:
            return 0
        self._last[user_id] = now
        if len(self._last) > 5000:  # bounded: forget the oldest half
            for key in sorted(self._last, key=self._last.get)[:2500]:
                self._last.pop(key, None)
        title, body = push_text("approval_needed", await self._language_for(user_id, language))
        if self._detail and headline.strip():
            body = " ".join(headline.split())[:100]
        if session_kind not in SESSION_KINDS:
            session_kind, link_id = await self._session_of(user_id, session_id)
        data = {"type": "approval_needed", "turn_id": turn_id, "session_id": session_id, "session_kind": session_kind}
        if link_id:
            data["link_id"] = link_id
        if run_id:  # an unattended run waiting for a person (R9c): the tap opens that paused run
            data["run_id"] = run_id
        if agent_id:
            data["agent_id"] = agent_id
        if task_id:  # a held task: the tap opens that task, not a chat session (WP-06, INT-001)
            data["task_id"] = task_id
        message = PushMessage(title=title, body=body, collapse_key="approval", data=data)
        return await self._deliver(user_id, message)

    async def notify_agent_paused(self, user_id: str, *, agent_id: str, language: str | None = None) -> int:
        """Push that an agent paused itself after repeated failures (R9b) -- generic words, ids only,
        so the tap opens that agent's page. Never raises."""
        if self._sender is None:
            return 0
        try:
            if not await self._allowed(user_id, NotificationKind.RUN_FAILED):
                return 0
            title, body = push_text("agent_paused", await self._language_for(user_id, language))
            message = PushMessage(
                title=title, body=body,
                collapse_key=f"agent-{agent_id}", data={"type": "agent_paused", "agent_id": agent_id},
            )
            return await self._deliver(user_id, message)
        except Exception:  # noqa: BLE001
            return 0

    async def notify_task_update(self, user_id: str, *, kind: str, task_id: str,
                                 language: str | None = None) -> int:
        """Push that a project needs a look (``plan_ready``) or is done (``task_finished``), in
        generic words only -- no goal text on a lock screen (ADR-060, ADR-065). Never raises."""
        if self._sender is None or not await self._allowed(user_id, kind):
            return 0
        title, body = push_text(
            "plan_ready" if kind == "plan_ready" else "task_finished", await self._language_for(user_id, language))
        message = PushMessage(
            title=title, body=body, collapse_key=f"task-{task_id}",
            data={"type": kind, "task_id": task_id},
        )
        try:
            return await self._deliver(user_id, message)
        except Exception:
            return 0

    async def notify_chat_reply(self, user_id: str, *, session_id: str, link_id: str = "",
                                language: str | None = None) -> int:
        """Push that the assistant answered in a phone-linked IDE session -- generic words only, at most
        one per session every ``MIN_INTERVAL_S``. Never raises."""
        if self._sender is None:
            return 0
        try:
            if not await self._allowed(user_id, NotificationKind.CHAT_REPLY):
                return 0
            key, now = f"{user_id}:{session_id}", self._clock()
            last = self._last_reply.get(key)
            if last is not None and now - last < MIN_INTERVAL_S:
                return 0
            self._last_reply[key] = now
            if len(self._last_reply) > 5000:
                for old in sorted(self._last_reply, key=self._last_reply.get)[:2500]:
                    self._last_reply.pop(old, None)
            title, body = push_text("chat_reply", await self._language_for(user_id, language))
            message = PushMessage(
                title=title, body=body, collapse_key=f"reply-{session_id}",
                data={"type": "chat_reply", "session_id": session_id, "link_id": link_id, "session_kind": "ide"},
            )
            return await self._deliver(user_id, message)
        except Exception:  # noqa: BLE001
            return 0

    async def notify_session_event(self, user_id: str, *, kind: str, session_id: str, link_id: str = "",
                                   language: str | None = None) -> int:
        """Push that a phone-linked IDE session finished or failed -- generic words, ids only. Never raises."""
        if self._sender is None:
            return 0
        try:
            if kind not in (NotificationKind.SESSION_FINISHED, NotificationKind.SESSION_FAILED):
                return 0
            if not await self._allowed(user_id, kind):
                return 0
            title, body = push_text(
                "session_finished" if kind == NotificationKind.SESSION_FINISHED else "session_failed",
                await self._language_for(user_id, language))
            message = PushMessage(
                title=title, body=body, collapse_key=f"session-{session_id}",
                data={"type": kind, "session_id": session_id, "link_id": link_id, "session_kind": "ide"},
            )
            return await self._deliver(user_id, message)
        except Exception:  # noqa: BLE001
            return 0

    async def _deliver(self, user_id: str, message: PushMessage) -> int:
        delivered = 0
        try:
            devices = await self._store.for_user(user_id)
            for device in devices:
                outcome = await self._sender.send(device, message)
                if outcome.status == "delivered":
                    delivered += 1
                elif outcome.status == "invalid_token":
                    await self._store.remove_token(device.token)
                else:
                    logger.warning("push send failed (%s)", outcome.detail or "error")
        except Exception:
            logger.warning("push delivery failed", exc_info=False)
        return delivered
