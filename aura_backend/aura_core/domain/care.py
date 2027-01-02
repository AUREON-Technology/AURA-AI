"""System care: what AURA's check of itself stores and decides (ADR-093). Stdlib only.

Two jobs are planned. Only :data:`CareJob.ANALYSIS` exists in this stage: it reads logs, failed requests,
checks and health, and keeps a list of faults. Nothing here names a model, a tool or a person's content.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Mapping

from .agent_schedules import ScheduleRule, next_due, zone
from .errors import ValidationError

__all__ = [
    "CareFault", "CareJob", "CareRun", "CareSchedule", "FaultKind", "FaultState", "Observation", "RunState",
    "RunTrigger", "SeenFault", "Severity", "SourceReading", "default_schedule", "new_run_id", "upcoming",
]

MAX_REASON_CHARS = 300
DAYS_TO_RISE = 3


class CareJob:
    #: Finds faults. In this stage it only looks.
    ANALYSIS = "analysis_fix"
    #: Looks for improvements. Stored names are allowed for it, but nothing runs it yet.
    UPGRADE = "upgrade_improve"
    ALL = (ANALYSIS, UPGRADE)
    BUILT = (ANALYSIS,)


class RunTrigger:
    SCHEDULE = "schedule"
    BUTTON = "button"


class RunState:
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    OPEN = (QUEUED, RUNNING)
    ALL = (QUEUED, RUNNING, SUCCEEDED, FAILED)


class Severity:
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    #: Most serious first.
    ALL = (CRITICAL, HIGH, MEDIUM, LOW)
    #: A scheduled improvement run waits while one of these is open (owner's pick 3).
    SERIOUS = (CRITICAL, HIGH)

    @classmethod
    def worse(cls, a: str, b: str) -> str:
        return min(a, b, key=cls.ALL.index)

    @classmethod
    def after(cls, severity: str, days: int) -> str:
        """A fault that came on :data:`DAYS_TO_RISE` different days is one step more serious. Never critical: that
        stays for AURA being down and for people who cannot sign in or pay."""
        return {cls.LOW: cls.MEDIUM, cls.MEDIUM: cls.HIGH}.get(severity, severity) if days >= DAYS_TO_RISE else severity


class FaultKind:
    LOG = "log"
    REQUEST = "request"
    CHECK = "check"
    HEALTH = "health"
    ALL = (LOG, REQUEST, CHECK, HEALTH)


class FaultState:
    OPEN = "open"
    #: The SuperAdmin said to leave it. Seen again or not, it stays aside until they reopen it.
    SET_ASIDE = "set_aside"
    #: Not seen for a while. Seen again, it opens again by itself.
    GONE = "gone"
    ALL = (OPEN, SET_ASIDE, GONE)


@dataclass(frozen=True, slots=True)
class Observation:
    """One raw thing a source saw. ``text`` may hold anyone's words: it is cleaned before anything keeps it,
    and an observation itself is never stored, logged or returned by a route."""

    kind: str
    service: str
    at: datetime
    text: str = ""
    #: The level the program itself wrote, when the line carries one.
    level: str = ""
    #: The platform's own label, which calls everything on stderr an error.
    label: str = ""
    logger: str = ""
    exception: str = ""
    method: str = ""
    path: str = ""
    status: int = 0
    #: When a check itself last ran, which can be long before the look that saw it failing.
    ran_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class SourceReading:
    observations: tuple[Observation, ...] = ()
    #: False when the source held more than one run may read. The rest is not counted, and the run says so.
    complete: bool = True


@dataclass(frozen=True, slots=True)
class SeenFault:
    """A group of observations with the same cause, cleaned. What a run hands to the store."""

    fingerprint: str
    kind: str
    service: str
    title: str
    severity: str
    count: int
    first_at: datetime
    last_at: datetime
    samples: tuple[str, ...] = ()
    part: str | None = None


@dataclass(frozen=True, slots=True)
class CareFault:
    id: str
    fingerprint: str
    kind: str
    service: str
    title: str
    severity: str
    state: str
    count: int
    first_seen_at: datetime
    last_seen_at: datetime
    updated_at: datetime
    #: Cleaned sample lines, at most three.
    samples: tuple[str, ...] = ()
    part: str | None = None
    #: How often it was seen on each day, ``YYYY-MM-DD`` in UTC, for the last two weeks.
    days: Mapping[str, int] = field(default_factory=dict)
    #: It was gone and is back.
    came_back: bool = False
    reason: str | None = None
    decided_by: str | None = None
    decided_at: datetime | None = None
    alerted_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class CareRun:
    id: str
    job: str
    trigger: str
    state: str
    requested_at: datetime
    requested_by: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    #: Counts, source names and the keys of harmless notes only: read, unread, partial, seen, opened, came_back, open,
    #: notes.
    summary: Mapping[str, Any] = field(default_factory=dict)
    #: A short code when it failed: ``no_source``, ``interrupted``, ``error``.
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class CareSchedule:
    job: str
    rule: ScheduleRule
    timezone: str
    updated_at: datetime
    paused: bool = False
    next_due_at: datetime | None = None
    updated_by: str | None = None

    def __post_init__(self) -> None:
        if self.job not in CareJob.ALL:
            raise ValidationError("unknown job", details={"field": "job"})
        zone(self.timezone)

    def with_(self, **changes: Any) -> "CareSchedule":
        return replace(self, **changes)

    def advanced(self, now: datetime) -> "CareSchedule":
        """The same schedule, due at its first time after ``now``. Times missed meanwhile are not caught up:
        one look covers everything since the last one."""
        return replace(self, next_due_at=next_due(self.rule, self.timezone, after=now, anchor=self.updated_at))


def default_schedule(job: str, now: datetime, timezone: str = "Africa/Cairo") -> CareSchedule:
    """Every night at 00:30, where the owner is. Nothing fires until system care is switched on."""
    return CareSchedule(
        job=job, rule=ScheduleRule.calendar(("00:30",), range(7)), timezone=timezone, updated_at=now,
    ).advanced(now)


def upcoming(rule: ScheduleRule, timezone: str, *, now: datetime, anchor: datetime, count: int = 3) -> list[datetime]:
    """The next ``count`` times, for the console's "next runs" line."""
    found: list[datetime] = []
    after, previous = now, None
    for _ in range(count):
        due = next_due(rule, timezone, after=after, anchor=anchor, previous=previous)
        if due is None:
            break
        found.append(due)
        after, previous = due + timedelta(microseconds=1), due
    return found


def new_run_id() -> str:
    return "care_" + secrets.token_hex(10)


def new_fault_id() -> str:
    return "flt_" + secrets.token_hex(10)
