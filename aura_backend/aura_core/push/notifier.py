"""Tell a person's registered phones that something needs them (ADR-060).

Used for: a turn waiting for approval, a project plan or build update, and an Engineer session
that finished or failed. The message is generic on purpose (see ``domain/push.py``); with
``include_detail`` the held action's one-line headline is added to the approval message only, which
the operator must opt into because it will be shown on a lock screen. A session event never carries
a title, command, file name or headline.

**The person's settings come first** (``/me/notification-settings``): push switched off, or a kind
they switched off, sends nothing, and inside their quiet hours nothing of any kind is sent (the inbox item is still written
by the producer). An unreadable setting fails open, because missing an approval alert is worse than
sending one a person did not want; quiet hours and switched-off kinds are a preference, not safety.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Callable

from ..domain.notifications import NotificationKind, NotificationSettings
from ..domain.identifiers import UserId
from ..domain.push import MAX_TOKEN_CHARS, PLATFORMS, PushDevice, PushMessage
from ..observability.logging import get_logger
from ..ports.push import PushDeviceStore, PushSender

__all__ = ["PushNotifier"]

logger = get_logger("push")

_SESSION_TEXT = {
    NotificationKind.SESSION_FINISHED: "A session has finished.",
    NotificationKind.SESSION_FAILED: "A session did not finish. Open it to see why.",
    NotificationKind.CHAT_REPLY: "You have a new reply.",
}

#: One approval push per user per this many seconds: a turn that holds five calls, or two turns
#: finishing together, is one nudge, not a burst.
MIN_INTERVAL_S = 20.0


class PushNotifier:
    def __init__(
        self, store: PushDeviceStore, sender: PushSender | None, *, include_detail: bool = False,
        clock: Callable[[], float] = time.monotonic, metrics: Any = None,
        settings: Any = None, now: Callable[[], datetime] | None = None,
    ) -> None:
        self._store = store
        self._sender = sender
        self._detail = include_detail
        self._clock = clock
        self._metrics = metrics
        self._settings = settings
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._last: dict[tuple[str, str], float] = {}

    @property
    def delivering(self) -> bool:
        """Whether a sender is configured. Registration works either way (tokens wait for one)."""
        return self._sender is not None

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

    async def _allowed(self, user_id: str, kind: str) -> bool:
        """Whether the person wants a push of this kind right now (settings, then quiet hours)."""
        if self._settings is None:
            return True
        try:
            preferences = await self._settings.get(UserId(user_id)) or NotificationSettings()
            if not preferences.push_enabled or not preferences.enabled(kind):
                return False
            return not preferences.quiet_hours.contains(self._now())
        except Exception:
            logger.warning("could not read notification settings; sending", exc_info=False)
            return True

    def _rate_limited(self, user_id: str, kind: str) -> bool:
        now = self._clock()
        key = (user_id, kind)
        last = self._last.get(key)
        if last is not None and now - last < MIN_INTERVAL_S:
            return True
        self._last[key] = now
        if len(self._last) > 5000:  # bounded: forget the oldest half
            for old in sorted(self._last, key=self._last.get)[:2500]:
                self._last.pop(old, None)
        return False

    async def notify_session_event(self, user_id: str, *, kind: str, session_id: str = "") -> int:
        """Push that an Engineer session finished, failed, or has a reply, in generic words only:
        the lock screen names the kind and nothing else. Never raises."""
        if self._sender is None or kind not in _SESSION_TEXT:
            return 0
        if not await self._allowed(user_id, kind) or self._rate_limited(user_id, kind):
            return 0
        message = PushMessage(
            title="AURA", body=_SESSION_TEXT[kind], collapse_key=f"{kind}-{session_id}",
            data={"type": kind, "session_id": session_id},
        )
        return await self._deliver(user_id, message)

    async def notify_approval_needed(self, user_id: str, *, headline: str = "", turn_id: str = "",
                                     session_id: str = "") -> int:
        """Push "something is waiting for you" to the user's devices; how many accepted it. Never
        raises: a push is a nicety and must not break the turn that triggered it."""
        if self._sender is None:
            return 0
        if not await self._allowed(user_id, NotificationKind.APPROVAL_PENDING):
            return 0
        if self._rate_limited(user_id, NotificationKind.APPROVAL_PENDING):
            return 0
        body = " ".join(headline.split())[:100] if (self._detail and headline.strip()) else "A step is waiting for your approval."
        message = PushMessage(
            title="AURA needs you", body=body, collapse_key="approval",
            data={"type": "approval_needed", "turn_id": turn_id, "session_id": session_id},
        )
        return await self._deliver(user_id, message)

    async def notify_task_update(self, user_id: str, *, kind: str, task_id: str) -> int:
        """Push that a project needs a look (``plan_ready``) or is done (``task_finished``), in
        generic words only -- no goal text on a lock screen (ADR-060, ADR-065). Never raises."""
        if self._sender is None or not await self._allowed(user_id, kind):
            return 0
        body = ("A plan is ready for your review." if kind == "plan_ready"
                else "A task has finished.")
        message = PushMessage(
            title="AURA", body=body, collapse_key=f"task-{task_id}",
            data={"type": kind, "task_id": task_id},
        )
        try:
            return await self._deliver(user_id, message)
        except Exception:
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
