"""When a task's reminder is due, and when a repeating task comes round again (ADR-091). Stdlib only.

A repeat keeps the *wall clock*: "every day at 9" stays 9 in the person's own zone when the clocks change. A month
too short for the day uses its last day. The app holds the same rule (``task_repeat.dart``); the two are checked
against one list of cases, ``aura_client/test/fixtures/task_repeat_cases.json``.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

__all__ = ["LATEST_ALERT_AFTER", "REPEATS", "DueReminder", "due_alert", "next_occurrence"]

#: The values ``tasks.repeat_rule`` holds. Anything else, or nothing, is a task that happens once.
REPEATS = ("daily", "weekly", "monthly")
#: An alert that could not be sent for this long (the phone made the reminder offline, the server was down) is
#: dropped: the task itself already shows as late.
LATEST_ALERT_AFTER = timedelta(hours=12)


@dataclass(frozen=True, slots=True)
class DueReminder:
    owner_id: str
    task_id: str
    at: datetime


def _add_months(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def _nth(start: datetime, repeat: str, n: int, zone: ZoneInfo) -> datetime:
    local = start.astimezone(zone)
    day = (_add_months(local.date(), n) if repeat == "monthly"
           else local.date() + timedelta(days=n * (7 if repeat == "weekly" else 1)))
    return datetime.combine(day, local.time(), zone).astimezone(timezone.utc)


def next_occurrence(start: datetime, repeat: str | None, zone: ZoneInfo, *, after: datetime) -> datetime | None:
    """The first time later than ``after`` in the series that ``start`` begins (``start`` itself counts), in UTC."""
    if repeat not in REPEATS:
        return None
    start = start.astimezone(timezone.utc)
    if start > after:
        return start
    days = (after - start).days
    n = max(0, {"daily": days, "weekly": days // 7, "monthly": days // 31}[repeat] - 1)
    while (found := _nth(start, repeat, n, zone)) <= after:
        n += 1
    return found


def due_alert(
    remind_at: datetime, repeat: str | None, zone: ZoneInfo, *, now: datetime,
) -> tuple[datetime | None, datetime | None]:
    """For a reminder whose time has come: the time to alert for (``None`` when it is too late to be of use), and
    the next one. A series that missed several alerts gives one, for the latest."""
    remind_at = remind_at.astimezone(timezone.utc)
    oldest = now - LATEST_ALERT_AFTER
    # No repeat comes round twice inside the window, so the first one in it is the only one.
    alert = next_occurrence(remind_at, repeat, zone, after=oldest) if repeat in REPEATS else remind_at
    if alert is None or not oldest < alert <= now:
        alert = None
    return alert, next_occurrence(remind_at, repeat, zone, after=now)
