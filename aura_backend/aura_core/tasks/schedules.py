"""Turning due schedules into occurrences (KAN-284, ADR-087 sections 1 and 2).

:class:`ScheduleFirer` runs inside the gateway, the only process that can derive an owner's identity and
queue a task (a Celery worker runs no user turn: ``tests/architecture/test_celery_workers_run_no_user_tools.py``).
Every gateway process ticks; the store's ``claim`` on ``(schedule_id, due_at)`` makes one of them the winner.

Each tick also settles the occurrences still ``claimed``: the task is read and, once it has ended, the
occurrence takes its outcome. That one path covers every way a task ends, including a process that died.
A schedule that fails or is refused three times in a row pauses itself (BR-AG-06).

The order is claim, fire, then advance: a process that dies in between leaves the occurrence claimed, so the
next tick cannot run it a second time, and moves the schedule on.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Any, Awaitable, Callable

from ..domain.agent_schedules import (
    INTERRUPTED_AFTER_S,
    MAX_CONSECUTIVE_FAILURES,
    MISSED_AFTER_S,
    PLAN_ALLOWANCE,
    AgentSchedule,
    Occurrence,
    OccurrenceStatus,
    ScheduleState,
    next_due,
)
from ..domain.errors import AuraError, ConflictError
from .models import TaskStatus

__all__ = ["MAX_SKIPS_PER_TICK", "OccurrenceRefused", "ScheduleFirer", "pause_all", "stop_mark_key"]

logger = logging.getLogger("aura.tasks.schedules")

#: Missed occurrences recorded for one schedule in one tick; a longer outage jumps to the present.
MAX_SKIPS_PER_TICK = 100
_DUE_LIMIT = 100
#: Claimed occurrences read per page; every page is read each tick.
_OPEN_LIMIT = 500
_ENDED_AS = {
    TaskStatus.SUCCEEDED: OccurrenceStatus.SUCCEEDED,
    TaskStatus.PLAN_READY: OccurrenceStatus.SUCCEEDED,  # the run did its work: the plan waits for the person
    TaskStatus.PLAN_APPROVED: OccurrenceStatus.SUCCEEDED,
    TaskStatus.PLAN_REVISED: OccurrenceStatus.SUCCEEDED,
    TaskStatus.PLAN_REJECTED: OccurrenceStatus.SUCCEEDED,
    TaskStatus.FAILED: OccurrenceStatus.FAILED,
    TaskStatus.CANCELLED: OccurrenceStatus.CANCELLED,
}


class OccurrenceRefused(Exception):
    """This occurrence may not run. ``reason`` is a short code stored on it."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def stop_mark_key(owner: str) -> str:
    """The cache counter stop-all bumps, so a firing already under way can see it happened."""
    return f"agent-schedules:stops:{owner}"


async def pause_all(store: Any, clock: Any, owner: str, *, reason: str) -> int:
    """Pause every active schedule of ``owner`` (stop-all, ADR-087 section 8). Returns how many; raises
    ``ConflictError`` if one kept changing and may still be active."""
    paused, stuck = 0, False
    for listed in await store.list_for_owner(owner):
        current: AgentSchedule | None = listed
        for _attempt in range(5):
            if current is None or current.state != ScheduleState.ACTIVE:
                break
            stamp = max(clock.now(), current.updated_at + timedelta(microseconds=1))
            try:
                await store.save(current.with_(state=ScheduleState.PAUSED, pause_reason=reason,
                                               next_due_at=None, updated_at=stamp),
                                 expected_updated_at=current.updated_at)
            except ConflictError:  # the ticker advanced it meanwhile: read it again
                current = await store.get(owner, listed.id)
                continue
            paused += 1
            break
        else:
            stuck = True
    if stuck:
        raise ConflictError("a schedule kept changing and could not be paused")
    return paused


class ScheduleFirer:
    def __init__(
        self, store: Any, clock: Any, fire: Callable[[AgentSchedule, datetime], Awaitable[str]], *,
        read_task: Callable[[str, str], Awaitable[Any]] | None = None,
        on_auto_pause: Callable[[AgentSchedule], Awaitable[None]] | None = None,
        stop_mark: Callable[[str], Awaitable[Any]] | None = None,
        cancel_task: Callable[[str, str], Awaitable[None]] | None = None,
    ) -> None:
        #: ``async stop_mark(owner)`` changes each time the owner presses stop-all.
        self._stop_mark, self._cancel_task = stop_mark, cancel_task
        #: ``async read_task(owner, task_id)`` -> the task, settled if its process or approval window is gone.
        self._read_task = read_task
        self._on_auto_pause = on_auto_pause
        self._store = store
        self._clock = clock
        #: ``async fire(schedule, due_at) -> task_id``; raises :class:`OccurrenceRefused`.
        self._fire = fire

    async def tick(self) -> int:
        """Handle every schedule that is due now. Returns how many tasks were created."""
        now = self._clock.now()
        try:
            await self.reconcile()
        except Exception:  # noqa: BLE001 -- firing must not wait on bookkeeping
            logger.warning("scheduled occurrences could not be settled", exc_info=True)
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

    async def reconcile(self) -> None:
        after = None
        while True:
            page = await self._store.open_occurrences(limit=_OPEN_LIMIT, after=after)
            for open_ in page:
                await self._look_at(open_)
            if len(page) < _OPEN_LIMIT:
                return
            after = page[-1]

    async def _look_at(self, open_: Any) -> None:
        now = self._clock.now()
        try:
            if open_.task_id is None:
                if now - open_.created_at < timedelta(seconds=INTERRUPTED_AFTER_S):
                    return
                status, reason = OccurrenceStatus.FAILED, "interrupted"
            elif self._read_task is None:
                return
            else:
                task = await self._read_task(open_.owner_id, open_.task_id)
                if task is None:  # deleted or expired: nothing says how it ended
                    status, reason = OccurrenceStatus.CANCELLED, "task_gone"
                elif task.status in _ENDED_AS:
                    status = _ENDED_AS[task.status]
                    reason = (task.error or {}).get("kind") if status == OccurrenceStatus.FAILED else None
                else:
                    return
            await self._settle(open_.owner_id, open_.schedule_id, open_.due_at, status, reason)
        except Exception:  # noqa: BLE001
            logger.warning("an occurrence could not be settled", exc_info=True,
                           extra={"schedule": open_.schedule_id})

    async def _settle(self, owner: str, schedule_id: str, due: datetime, status: str, reason: str | None) -> None:
        if await self._store.settle(owner, schedule_id, due, status=status, reason=reason):
            await self._count(owner, schedule_id, status, reason)

    async def _count(self, owner: str, schedule_id: str, status: str, reason: str | None) -> None:
        """Success resets the run of failures; cancelled, skipped and a used-up allowance leave it."""
        failed = status == OccurrenceStatus.FAILED or (
            status == OccurrenceStatus.REFUSED and reason != PLAN_ALLOWANCE)
        if not failed and status != OccurrenceStatus.SUCCEEDED:
            return
        for _attempt in range(5):
            current = await self._store.get(owner, schedule_id)
            if current is None:
                return
            count = current.consecutive_failures + 1 if failed else 0
            pause = count >= MAX_CONSECUTIVE_FAILURES and current.state == ScheduleState.ACTIVE
            if count == current.consecutive_failures and not pause:
                return
            changes: dict[str, Any] = {
                "consecutive_failures": count,
                "updated_at": max(self._clock.now(), current.updated_at + timedelta(microseconds=1)),
            }
            if pause:
                changes.update(state=ScheduleState.AUTO_PAUSED, pause_reason="consecutive_failures",
                               next_due_at=None)
            try:
                await self._store.save(current.with_(**changes), expected_updated_at=current.updated_at)
            except ConflictError:
                continue
            if pause and self._on_auto_pause is not None:
                try:
                    await self._on_auto_pause(current.with_(**changes))
                except Exception:  # noqa: BLE001
                    logger.warning("could not tell the owner a schedule paused", exc_info=True)
            return
        logger.warning("a schedule kept changing; an outcome was not counted", extra={"schedule": schedule_id})

    async def _advance(self, schedule: AgentSchedule, now: datetime) -> int:
        late_before = now - timedelta(seconds=MISSED_AFTER_S)
        due, skipped, fired = schedule.next_due_at, 0, 0
        ended: list[tuple[datetime, str, str]] = []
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
                fired += await self._run_one(schedule, due, ended)
            due = self._next(schedule, after=due, previous=due)
        await self._move_on(schedule, due)
        for at, status, reason in ended:
            await self._settle(schedule.owner_id, schedule.id, at, status, reason)
        return fired

    async def _run_one(self, listed: AgentSchedule, due: datetime, ended: list) -> int:
        # Read before the state: a stop-all that pauses after this point changes it (it bumps after pausing).
        mark = None if self._stop_mark is None else await self._stop_mark(listed.owner_id)
        current = await self._store.get(listed.owner_id, listed.id)
        # ENDED is not a reason to drop it: another process saw no later occurrence and closed the
        # schedule while this one still held the claim on this one.
        if current is None or current.state not in (ScheduleState.ACTIVE, ScheduleState.ENDED):
            await self._finish(listed, due, OccurrenceStatus.SKIPPED, reason="paused")
            return 0
        try:
            task_id = await self._fire(current, due)
        except OccurrenceRefused as refused:
            ended.append((due, OccurrenceStatus.REFUSED, refused.reason))
            return 0
        except asyncio.CancelledError:  # shutting down: say so rather than leave a silent claim
            await self._settle(listed.owner_id, listed.id, due, OccurrenceStatus.FAILED, "interrupted")
            raise
        except AuraError as error:
            ended.append((due, OccurrenceStatus.FAILED, error.kind))
            return 0
        except Exception:  # noqa: BLE001
            logger.warning("a scheduled run could not be started", exc_info=True, extra={"schedule": listed.id})
            ended.append((due, OccurrenceStatus.FAILED, "internal_error"))
            return 0
        if self._stop_mark is not None and await self._stop_mark(listed.owner_id) != mark:
            # Pressed while this was being admitted: stop-all may have cancelled before the task existed.
            await self._cancel_task(listed.owner_id, task_id)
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
