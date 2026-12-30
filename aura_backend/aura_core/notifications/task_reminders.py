"""Tells a person that the time they set on a task has come (ADR-091).

Runs in the gateway, like the agent schedules (``aura_core/tasks/schedules.py``), because the gateway holds the
key that sends to phones. Each due reminder becomes a line in Notifications and a push; the words name no task.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..domain.notifications import NotificationKind
from ..domain.reminders import DueReminder

__all__ = ["TICK_S", "TaskReminders"]

logger = logging.getLogger("aura.notifications.reminders")

#: Seconds between looks, so an alert is at most this late.
TICK_S = 30.0
_BATCH = 100


class TaskReminders:
    def __init__(self, store: Any, inbox: Any, push: Any, clock: Any) -> None:
        self._store = store
        self._inbox = inbox
        self._push = push
        self._clock = clock

    async def tick(self) -> int:
        """Send everything that is due now; how many reminders that was."""
        sent = 0
        while True:
            due, marked = await self._store.claim_due(self._clock.now(), limit=_BATCH)
            # Side by side: many people pick nine o'clock, and one slow phone must not hold up the rest.
            await asyncio.gather(*(self._tell(reminder) for reminder in due))
            sent += len(due)
            if marked < _BATCH:
                return sent

    async def _tell(self, reminder: DueReminder) -> None:
        # Neither call raises: one that fails leaves the other.
        await self._inbox.notify(
            reminder.owner_id, NotificationKind.TASK_REMINDER,
            {"task_id": reminder.task_id, "at": reminder.at.isoformat()},
            dedupe_key=f"reminder:{reminder.task_id}:{reminder.at.isoformat()}",
        )
        await self._push.notify_task_reminder(reminder.owner_id, task_id=reminder.task_id)

    async def run(self, interval_s: float = TICK_S) -> None:
        """Tick until cancelled."""
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 -- the store may be briefly unavailable
                logger.warning("the look for due reminders failed", exc_info=True)
            await asyncio.sleep(interval_s)
