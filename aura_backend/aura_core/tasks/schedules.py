"""Turning due schedules into occurrences (KAN-284, ADR-087 sections 1 and 2).

:class:`ScheduleFirer` runs inside the gateway, the only process that can derive an owner's identity and
queue a task (a Celery worker runs no user turn: ``tests/architecture/test_celery_workers_run_no_user_tools.py``).
Every gateway process ticks; the store's ``claim`` on ``(schedule_id, due_at)`` makes one of them the winner.

The order is claim, fire, then advance: a process that dies in between leaves the occurrence claimed, so the
next tick cannot run it a second time, and moves the schedule on.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable

from ..domain.agent_schedules import (
    MISSED_AFTER_S,
    AgentSchedule,
    Occurrence,
    OccurrenceStatus,
    ScheduleState,
    next_due,
)
from ..domain.errors import AuraError, ConflictError

__all__ = ["MAX_SKIPS_PER_TICK", "OccurrenceRefused", "ScheduleFirer"]

logger = logging.getLogger("aura.tasks.schedules")

#: Missed occurrences recorded for one schedule in one tick; a longer outage jumps to the present.
MAX_SKIPS_PER_TICK = 100
_DUE_LIMIT = 100


class OccurrenceRefused(Exception):
    """This occurrence may not run. ``reason`` is a short code stored on it."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ScheduleFirer:
    def __init__(self, store: Any, clock: Any, fire: Callable[[AgentSchedule, datetime], Awaitable[str]]) -> None:
        self._store = store
        self._clock = clock
        #: ``async fire(schedule, due_at) -> task_id``; raises :class:`OccurrenceRefused`.
        self._fire = fire

    async def tick(self) -> int:
        """Handle every schedule that is due now. Returns how many tasks were created."""
        now = self._clock.now()
        fired = 0
        for schedule in await self._store.due(now, limit=_DUE_LIMIT):
            try:
                fired += await self._advance(schedule, now)
            except Exception:  # noqa: BLE001 -- one broken schedule must not stop the others
                logger.warning("a schedule could not be processed", exc_info=True, extra={"schedule": schedule.id})
        return fired

    async def run(self, interval_s: float) -> None:
        """Tick until cancelled."""
        while True:
            try:
                await self.tick()
            except Exception:  # noqa: BLE001 -- the store may be briefly unavailable
                logger.warning("the schedule tick failed", exc_info=True)
            await asyncio.sleep(interval_s)

    async def _advance(self, schedule: AgentSchedule, now: datetime) -> int:
        late_before = now - timedelta(seconds=MISSED_AFTER_S)
        due, skipped, fired = schedule.next_due_at, 0, 0
        while due is not None and due <= now:
            missed = due < late_before
            if missed and skipped >= MAX_SKIPS_PER_TICK:
                due = self._next(schedule, after=late_before, previous=due)
                continue
            won = await self._store.claim(Occurrence(
                schedule_id=schedule.id, owner_id=schedule.owner_id, due_at=due, created_at=now))
            if missed:
                skipped += 1
                if won:
                    await self._finish(schedule, due, OccurrenceStatus.SKIPPED, reason="missed")
            elif won:
                fired += await self._run_one(schedule, due)
            due = self._next(schedule, after=due, previous=due)
        await self._move_on(schedule, due)
        return fired

    async def _run_one(self, listed: AgentSchedule, due: datetime) -> int:
        current = await self._store.get(listed.owner_id, listed.id)
        # ENDED is not a reason to drop it: another process saw no later occurrence and closed the
        # schedule while this one still held the claim on this one.
        if current is None or current.state not in (ScheduleState.ACTIVE, ScheduleState.ENDED):
            await self._finish(listed, due, OccurrenceStatus.SKIPPED, reason="paused")
            return 0
        try:
            task_id = await self._fire(current, due)
        except OccurrenceRefused as refused:
            await self._finish(listed, due, OccurrenceStatus.REFUSED, reason=refused.reason)
            return 0
        except asyncio.CancelledError:  # shutting down: say so rather than leave a silent claim
            await self._finish(listed, due, OccurrenceStatus.FAILED, reason="interrupted")
            raise
        except AuraError as error:
            await self._finish(listed, due, OccurrenceStatus.FAILED, reason=error.kind)
            return 0
        except Exception:  # noqa: BLE001
            logger.warning("a scheduled run could not be started", exc_info=True, extra={"schedule": listed.id})
            await self._finish(listed, due, OccurrenceStatus.FAILED, reason="internal_error")
            return 0
        # Stays "claimed" until the task ends.
        await self._finish(listed, due, OccurrenceStatus.CLAIMED, task_id=task_id)
        return 1

    async def _finish(self, schedule: AgentSchedule, due: datetime, status: str, **fields: Any) -> None:
        await self._store.finish(schedule.owner_id, schedule.id, due, status=status, **fields)

    @staticmethod
    def _next(schedule: AgentSchedule, *, after: datetime, previous: datetime) -> datetime | None:
        return next_due(schedule.rule, schedule.timezone, after=after, anchor=schedule.created_at,
                        previous=previous, end_at=schedule.end_at)

    async def _move_on(self, schedule: AgentSchedule, due: datetime | None) -> None:
        changes: dict[str, Any] = {
            "next_due_at": due,
            "updated_at": max(self._clock.now(), schedule.updated_at + timedelta(microseconds=1)),
        }
        if due is None:
            changes["state"] = ScheduleState.ENDED
        try:
            await self._store.save(schedule.with_(**changes), expected_updated_at=schedule.updated_at)
        except ConflictError:
            # Edited, paused or advanced meanwhile; whoever did it set the next time.
            logger.debug("a schedule changed while it was being fired", extra={"schedule": schedule.id})
