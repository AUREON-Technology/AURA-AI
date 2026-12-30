"""A user's own clock: which IANA timezone they live in, and where their day starts and ends.

"Today" in the insights and the daily briefing used to be the UTC day, and "past 3pm" the UTC
hour (audit F-17). The client stores a day's health record at *local* midnight, so for anyone
east of UTC that record sits before the UTC day's start: a UTC+3 user got "0ml of water logged
today" every evening, with the record right there. Every day boundary those two services compute
now comes from here, in the user's own zone.

The zone is the ``users.timezone`` column (migration 0018), written from the client's
``X-Client-Timezone`` header (``api/v2/insights.py`` and ``api/v2/sync.py``). Anything missing or unusable resolves to
UTC, which is exactly the behaviour before this module existed, so a user whose client never
sent a zone sees no change.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

# The validator itself lives in ``aura_core`` (stdlib only) so the v3 gateway shares it; re-exported
# here because the platform adapters and their tests have always imported it from this module.
from aura_core.text.timezone import (  # noqa: F401
    MAX_TIMEZONE_LENGTH,
    TIMEZONE_HEADER,
    normalize_timezone,
    resolve_timezone,
)


def remember_timezone(user: Any, client_timezone: str | None) -> None:
    """Stores the zone the client reported on its ``users`` row, for the jobs that have no request to read it
    from. A missing or unrecognised value leaves the stored one alone: an old client, or a platform that could
    not tell, must not reset a correctly set-up user back to UTC."""
    valid = normalize_timezone(client_timezone)
    if valid is not None and user.timezone != valid:
        user.timezone = valid


def local_now(now: datetime, tz: ZoneInfo) -> datetime:
    """``now`` (an aware instant) as the user's wall-clock time."""
    return now.astimezone(tz)


def local_day_bounds(now: datetime, tz: ZoneInfo) -> tuple[datetime, datetime]:
    """``[start, end)`` of the user's current calendar day, as UTC instants.

    The end is the *next date's* midnight rather than start + 24h: a day that changes to or
    from daylight saving time is 23 or 25 hours long.
    """
    local = local_now(now, tz)
    start = datetime(local.year, local.month, local.day, tzinfo=tz)
    tomorrow = local.date() + timedelta(days=1)
    end = datetime(tomorrow.year, tomorrow.month, tomorrow.day, tzinfo=tz)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)
