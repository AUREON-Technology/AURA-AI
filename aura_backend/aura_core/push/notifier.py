"""Tell a person's registered phones that something needs them (ADR-060).

The message is generic on purpose (see ``domain/push.py``); with ``include_detail`` the held
action's one-line headline is added, which the operator must opt into because it will be shown on a
lock screen.

A send that fails for a passing reason is tried once more, a moment later and in the background, so
the turn or request that raised the alert never waits for it. Every outcome is counted.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any, Callable

from ..domain.notifications import NotificationKind, NotificationSettings
from ..domain.push import MAX_TOKEN_CHARS, PLATFORMS, PushDevice, PushMessage, PushOutcome
from ..domain.reminders import LATEST_ALERT_AFTER
from ..observability.logging import get_logger
from ..ports.push import PushDeviceStore, PushSender
from ..text.language import normalize_language
from .copy import DEFAULT_LANGUAGE, push_text

__all__ = ["PushNotifier", "SESSION_KINDS"]

#: Where an approval push should open (FR-UX-01): the phone's own chat, a phone-linked IDE session, a
#: cloud session, or the paused run of an unattended agent. The client's ``routeForPush`` keys on it.
SESSION_KINDS = ("local", "ide", "cloud", "agent_run")

logger = get_logger("push")

#: One approval push per session (or build) per this many seconds: a turn that holds five calls is one
#: nudge, not a burst. Another session's approval is its own nudge.
MIN_INTERVAL_S = 20.0

#: How long an approval alert is worth delivering when the caller names no hold window: a chat turn's
#: hold lasts an hour (``execution/confirmations.py``).
APPROVAL_TTL_S = 3600

#: One attempt's limit, and the pause before the only other one.
SEND_TIMEOUT_S = 10.0
RETRY_DELAY_S = 3.0

#: A test alert is for the person looking at the phone: at most one per device in this many seconds,
#: and not worth delivering minutes later.
TEST_INTERVAL_S = 10.0
TEST_TTL_S = 120

#: How long the app's last-seen display language is kept (KAN-335). Refreshed by every request that
#: carries ``X-Client-Language``, so a person who still uses the app never loses it.
LANGUAGE_TTL_S = 90 * 24 * 3600


class PushNotifier:
    def __init__(
        self, store: PushDeviceStore, sender: PushSender | None, *, include_detail: bool = False,
        clock: Callable[[], float] = time.monotonic, metrics: Any = None,
        settings: Any = None, wall_clock: Callable[[], datetime] | None = None,
        session_resolver: Any = None, language_cache: Any = None,
        send_timeout_s: float = SEND_TIMEOUT_S, retry_delay_s: float = RETRY_DELAY_S,
    ) -> None:
        self._store = store
        self._sender = sender
        self._detail = include_detail
        self._clock = clock
        self._metrics = metrics
        self._last: dict[str, float] = {}
        self._last_reply: dict[str, float] = {}
        self._last_test: dict[str, float] = {}
        self._send_timeout_s = send_timeout_s
        self._retry_delay_s = retry_delay_s
        #: Second attempts under way, held so none is collected mid-flight.
        self._retries: set[asyncio.Task] = set()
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

    def _too_soon(self, seen: dict[str, float], key: str, interval_s: float) -> bool:
        """Whether ``key`` was let through less than ``interval_s`` ago; otherwise it is let through now."""
        now = self._clock()
        last = seen.get(key)
        if last is not None and now - last < interval_s:
            return True
        seen[key] = now
        if len(seen) > 5000:  # bounded: forget the oldest half
            for old in sorted(seen, key=seen.get)[:2500]:
                seen.pop(old, None)
        return False

    async def notify_approval_needed(self, user_id: str, *, headline: str = "", turn_id: str = "",
                                     session_id: str = "", task_id: str = "", session_kind: str = "",
                                     link_id: str = "", run_id: str = "", agent_id: str = "",
                                     language: str | None = None, ttl_s: int | None = None) -> int:
        """Push "something is waiting for you" to the user's devices; how many accepted it. Never
        raises: a push is a nicety and must not break the turn that triggered it.

        ``session_kind`` (``local``, ``ide``, ``cloud``, ``agent_run``) and ``link_id`` tell the phone which
        page shows the approval card. Left empty they are worked out from ``session_id``; an unattended
        agent run (R9c) passes ``session_kind="agent_run"`` with its ``run_id`` and ``agent_id``.

        ``language`` (``ar``/``en``, KAN-335) picks the words; without one the person's last-seen app
        language is used, else English. The headline
        added by ``include_detail`` is the held action's own text and is never translated.

        ``ttl_s`` is how long the call is held: an alert that could only arrive later is not sent."""
        if self._sender is None:
            return 0
        if not await self._allowed(user_id, NotificationKind.APPROVAL_PENDING):
            return 0
        # What the person would open: the build, the paused run or the session that waits.
        subject = task_id or run_id or session_id
        if self._too_soon(self._last, f"{user_id}:{subject}", MIN_INTERVAL_S):
            return 0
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
        message = PushMessage(
            title=title, body=body, collapse_key=f"approval-{subject}" if subject else "approval", data=data,
            ttl_s=max(60, int(ttl_s or APPROVAL_TTL_S)))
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

    async def notify_task_reminder(self, user_id: str, *, task_id: str, language: str | None = None) -> int:
        """Push that a task's reminder time has come -- generic words, so a lock screen never shows what the
        task is; the tap opens Tasks. Never raises."""
        if self._sender is None:
            return 0
        try:
            if not await self._allowed(user_id, NotificationKind.TASK_REMINDER):
                return 0
            title, body = push_text("task_reminder", await self._language_for(user_id, language))
            message = PushMessage(
                title=title, body=body, collapse_key=f"reminder-{task_id}",
                data={"type": "task_reminder", "task_id": task_id},
                ttl_s=int(LATEST_ALERT_AFTER.total_seconds()),
            )
            return await self._deliver(user_id, message)
        except Exception:  # noqa: BLE001
            return 0

    async def notify_care_critical(self, user_id: str, *, fault_id: str, language: str | None = None) -> int:
        """Push to a SuperAdmin who asked for it that system care found a critical fault (ADR-093). Generic words:
        the fault is in the console. It has no notification kind of its own, so quiet hours do not hold it back:
        the person switched on exactly this in the console. Never raises."""
        if self._sender is None:
            return 0
        try:
            title, body = push_text("care_critical", await self._language_for(user_id, language))
            return await self._deliver(user_id, PushMessage(
                title=title, body=body, collapse_key=f"care-{fault_id}", data={"type": "care_critical"}))
        except Exception:  # noqa: BLE001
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
            if self._too_soon(self._last_reply, f"{user_id}:{session_id}", MIN_INTERVAL_S):
                return 0
            title, body = push_text("chat_reply", await self._language_for(user_id, language))
            message = PushMessage(
                title=title, body=body, collapse_key=f"reply-{session_id}",
                data={"type": "chat_reply", "session_id": session_id, "link_id": link_id, "session_kind": "ide"},
            )
            return await self._deliver(user_id, message)
        except Exception:  # noqa: BLE001
            return 0

    async def notify_session_event(self, user_id: str, *, kind: str, session_id: str, link_id: str = "",
                                   session_kind: str = "ide", language: str | None = None) -> int:
        """Push that a code session finished or failed -- generic words, ids only. ``session_kind`` is
        ``ide`` for a phone-linked IDE session (with its ``link_id``) or ``cloud``. Never raises."""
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
                data={"type": kind, "session_id": session_id, "session_kind": session_kind,
                      **({"link_id": link_id} if link_id or session_kind == "ide" else {})},
            )
            return await self._deliver(user_id, message)
        except Exception:  # noqa: BLE001
            return 0

    async def send_test(self, user_id: str, device_id: str, *, language: str | None = None) -> str:
        """Send one alert to one of the person's own devices because they asked for it on that device.

        Answers what happened: ``sent``, ``off`` (this server sends no pushes), ``not_registered``,
        ``too_soon`` or ``failed``. The person's switches and quiet hours do not apply: they are
        looking at the phone. Never raises."""
        if self._sender is None:
            return "off"
        try:
            device = next((d for d in await self._store.for_user(user_id) if d.device_id == device_id), None)
            if device is None:
                return "not_registered"
            if self._too_soon(self._last_test, f"{user_id}:{device_id}", TEST_INTERVAL_S):
                return "too_soon"
            title, body = push_text("test", await self._language_for(user_id, language))
            message = PushMessage(title=title, body=body, collapse_key="test", data={"type": "test"}, ttl_s=TEST_TTL_S)
            outcome = await self._attempt(device, message)
            if outcome.status == "error" and outcome.retryable:
                outcome = await self._attempt(device, message)
        except Exception:  # noqa: BLE001
            logger.warning("test push failed", exc_info=False)
            return "failed"
        # A dead token was just forgotten: the app registers again and the next try works.
        return {"delivered": "sent", "invalid_token": "not_registered"}.get(outcome.status, "failed")

    async def _attempt(self, device: PushDevice, message: PushMessage) -> PushOutcome:
        """One bounded send to one device: counts the outcome and forgets a dead token."""
        try:
            outcome = await asyncio.wait_for(self._sender.send(device, message), self._send_timeout_s)
        except TimeoutError:
            outcome = PushOutcome("error", "timeout", retryable=True)
        self._count(message, outcome.status)
        if outcome.status == "invalid_token":
            await self._store.remove_token(device.token)
        elif outcome.status == "error":
            logger.warning("push send failed (%s)", outcome.detail or "error")
        return outcome

    def _count(self, message: PushMessage, outcome: str) -> None:
        counter = getattr(self._metrics, "push_sends", None)
        if counter is not None:
            counter.labels(kind=message.data.get("type", "other"), outcome=outcome).inc()

    async def _retry(self, device: PushDevice, message: PushMessage) -> None:
        try:
            await asyncio.sleep(self._retry_delay_s)
            await self._attempt(device, message)
        except Exception:  # noqa: BLE001 -- the first failure is already logged and counted
            logger.warning("push retry failed", exc_info=False)

    async def _deliver(self, user_id: str, message: PushMessage) -> int:
        delivered = 0
        try:
            devices = await self._store.for_user(user_id)
            # Side by side, so one phone that cannot be reached does not hold up the others.
            outcomes = await asyncio.gather(
                *(self._attempt(device, message) for device in devices), return_exceptions=True)
            for device, outcome in zip(devices, outcomes):
                if isinstance(outcome, BaseException):
                    logger.warning("push delivery failed", exc_info=False)
                elif outcome.status == "delivered":
                    delivered += 1
                elif outcome.status == "error" and outcome.retryable:
                    again = asyncio.ensure_future(self._retry(device, message))
                    self._retries.add(again)
                    again.add_done_callback(self._retries.discard)
        except Exception:
            logger.warning("push delivery failed", exc_info=False)
        return delivered
