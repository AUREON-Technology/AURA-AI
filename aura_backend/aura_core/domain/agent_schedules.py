"""Recurring schedules of unattended agent runs (ADR-087 section 2, KAN-284). Stdlib only.

A schedule only *creates* tasks: it holds a prompt, a rule, a time zone and a state, and never a grant.
What an occurrence may do is derived again when it fires (ADR-087 section 7).

The one-hour floor (BR-AG-03) is held twice. A rule whose wall-clock gap is under an hour is refused, and
:func:`next_due` never returns a time within an hour of the previous one, which is what a clock change
would otherwise produce.
"""

from __future__ import annotations

import re
import secrets
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Iterable
from zoneinfo import ZoneInfo

from .errors import ValidationError

__all__ = [
    "MAX_SCHEDULES_PER_OWNER",
    "INTERRUPTED_AFTER_S", "MAX_CONSECUTIVE_FAILURES", "PLAN_ALLOWANCE",
    "MISSED_AFTER_S", "MIN_GAP_MINUTES", "AgentSchedule", "Occurrence", "OccurrenceStatus", "ScheduleRule",
    "ScheduleState", "new_schedule_id", "next_due", "zone",
]

MIN_GAP_MINUTES = 60
MAX_INTERVAL_MINUTES = 366 * 24 * 60
MAX_PROMPT_CHARS = 8000
#: A bound on one person's schedules, not a policy: the per-plan cap (BR-AG-04, KAN-288) replaces it.
MAX_SCHEDULES_PER_OWNER = 50
#: An occurrence more than this late is skipped, never caught up (ADR-087 section 2).
MISSED_AFTER_S = 300
#: Failed or refused occurrences in a row that pause a schedule (BR-AG-06).
MAX_CONSECUTIVE_FAILURES = 3
#: A claim with no task after this long was left by a process that died while firing it.
INTERRUPTED_AFTER_S = 600
#: The refusal reason for a plan's used-up message or token allowance, which refills by itself.
PLAN_ALLOWANCE = "plan_allowance"
_WEEK = 7 * 24 * 60
_TIME = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


@dataclass(frozen=True, slots=True)
class ScheduleRule:
    """Either every ``interval_minutes``, or at each of ``times`` (``HH:MM``, local) on ``weekdays``
    (0 is Monday)."""

    interval_minutes: int | None = None
    times: tuple[str, ...] = ()
    weekdays: tuple[int, ...] = ()

    @classmethod
    def every(cls, minutes: int) -> "ScheduleRule":
        return cls(interval_minutes=minutes)

    @classmethod
    def calendar(cls, times: Iterable[str], weekdays: Iterable[int]) -> "ScheduleRule":
        return cls(times=tuple(times), weekdays=tuple(weekdays))

    def __post_init__(self) -> None:
        if self.interval_minutes is not None:
            if self.times or self.weekdays:
                raise ValidationError("a schedule has an interval or a calendar rule, not both")
            if not MIN_GAP_MINUTES <= self.interval_minutes <= MAX_INTERVAL_MINUTES:
                raise ValidationError("a schedule interval is between one hour and one year",
                                      details={"field": "interval_minutes"})
            return
        if not self.times or not self.weekdays:
            raise ValidationError("a calendar rule needs at least one time and one weekday")
        if not all(isinstance(t, str) and _TIME.match(t) for t in self.times):
            raise ValidationError("a time is HH:MM", details={"field": "times"})
        if not all(isinstance(d, int) and 0 <= d <= 6 for d in self.weekdays):
            raise ValidationError("a weekday is 0 (Monday) to 6", details={"field": "weekdays"})
        object.__setattr__(self, "times", tuple(sorted(set(self.times))))
        object.__setattr__(self, "weekdays", tuple(sorted(set(self.weekdays))))
        points = sorted(day * 24 * 60 + int(t[:2]) * 60 + int(t[3:]) for day in self.weekdays for t in self.times)
        gaps = [later - earlier for earlier, later in zip(points, points[1:])]
        gaps.append(points[0] + _WEEK - points[-1])
        if min(gaps) < MIN_GAP_MINUTES:
            raise ValidationError("a schedule runs at most once an hour", details={"field": "times"})


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError, OSError):
        raise ValidationError("unknown time zone", details={"field": "timezone"}) from None


def next_due(
    rule: ScheduleRule, timezone_name: str, *, after: datetime, anchor: datetime,
    previous: datetime | None = None, end_at: datetime | None = None,
) -> datetime | None:
    """The first occurrence later than ``after`` (UTC), or ``None`` past ``end_at``.

    ``anchor`` is what an interval counts from. A local time the spring change removes runs an hour
    later on the clock; one the autumn change repeats runs the first time only.
    """
    tz = zone(timezone_name)
    floor = None if previous is None else previous + timedelta(minutes=MIN_GAP_MINUTES)
    found: datetime | None = None
    if rule.interval_minutes is not None:
        step = timedelta(minutes=rule.interval_minutes)
        earliest = after if floor is None else max(after, floor - timedelta(microseconds=1))
        found = anchor + step * max(1, (earliest - anchor) // step + 1)
    else:
        day = after.astimezone(tz).date() - timedelta(days=1)
        for offset in range(16):  # two weeks and the day before: every weekly rule appears
            current = day + timedelta(days=offset)
            if current.weekday() not in rule.weekdays:
                continue
            candidates = sorted(
                datetime(current.year, current.month, current.day, int(t[:2]), int(t[3:]), tzinfo=tz)
                .astimezone(timezone.utc) for t in rule.times
            )
            found = next((c for c in candidates if c > after and (floor is None or c >= floor)), None)
            if found is not None:
                break
    if found is None or (end_at is not None and found > end_at):
        return None
    return found.astimezone(timezone.utc)


class ScheduleState:
    ACTIVE = "active"
    PAUSED = "paused"
    AUTO_PAUSED = "auto_paused"
    ENDED = "ended"
    ALL = (ACTIVE, PAUSED, AUTO_PAUSED, ENDED)


class OccurrenceStatus:
    CLAIMED = "claimed"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUSED = "refused"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
    ALL = (CLAIMED, SUCCEEDED, FAILED, REFUSED, CANCELLED, SKIPPED)


def new_schedule_id() -> str:
    return "sch_" + secrets.token_hex(12)


@dataclass(frozen=True, slots=True)
class AgentSchedule:
    id: str
    owner_id: str
    #: A built-in persona id, or the id of one of the owner's own agents.
    agent_ref: str
    prompt: str
    rule: ScheduleRule
    timezone: str
    created_at: datetime
    updated_at: datetime
    state: str = ScheduleState.ACTIVE
    pause_reason: str | None = None
    consecutive_failures: int = 0
    next_due_at: datetime | None = None
    end_at: datetime | None = None

    def __post_init__(self) -> None:
        if not self.owner_id or not self.agent_ref:
            raise ValidationError("a schedule needs an owner and an agent")
        if not self.prompt.strip() or len(self.prompt) > MAX_PROMPT_CHARS:
            raise ValidationError(f"a task prompt is 1 to {MAX_PROMPT_CHARS} characters",
                                  details={"field": "prompt"})
        if self.state not in ScheduleState.ALL:
            raise ValidationError("unknown schedule state")
        zone(self.timezone)

    def with_(self, **changes) -> "AgentSchedule":
        return replace(self, **changes)


@dataclass(frozen=True, slots=True)
class Occurrence:
    """One due time of one schedule. ``(schedule_id, due_at)`` is unique: that is what makes an
    occurrence fire at most once (NFR-AG-01)."""

    schedule_id: str
    owner_id: str
    due_at: datetime
    created_at: datetime
    status: str = OccurrenceStatus.CLAIMED
    reason: str | None = None
    task_id: str | None = None
