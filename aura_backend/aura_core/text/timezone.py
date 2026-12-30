"""A client-reported IANA timezone: which names are accepted, and the zone a name resolves to.

Shared by the v3 gateway (``X-Client-Timezone`` on a chat turn, which the personal-OS tools read a
time without an offset in -- audit AG-002) and the v2 platform adapters that store it on the user
(``services/user_time.py``, ``api/v2/insights.py``), so both accept exactly the same names.
Stdlib only.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

__all__ = ["MAX_TIMEZONE_LENGTH", "TIMEZONE_HEADER", "clock_note", "normalize_timezone", "resolve_timezone"]

#: The header the client sends its IANA zone name in.
TIMEZONE_HEADER = "X-Client-Timezone"

#: ``users.timezone`` is VARCHAR(64); the longest real IANA name is ~32 characters.
MAX_TIMEZONE_LENGTH = 64

#: Region/City shaped names only. This is also what keeps a header value from naming a path:
#: ``ZoneInfo`` resolves keys against files on disk.
_IANA_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_+\-]*(?:/[A-Za-z0-9_+\-]+)*$")

#: Names a tz database can contain that are not a place: ``localtime`` is whatever the *server's*
#: zone is, ``posixrules`` is an implementation file, ``Factory`` means "unset".
_NOT_A_PLACE = frozenset({"localtime", "posixrules", "Factory"})


def normalize_timezone(name: object) -> str | None:
    """The IANA zone name to store for ``name``, or None when it is not one.

    None for anything that would not resolve to a real zone, so a caller can treat None as
    "keep what we have" rather than overwriting a good value with junk.
    """
    if not isinstance(name, str):
        return None
    name = name.strip()
    if not name or len(name) > MAX_TIMEZONE_LENGTH or name in _NOT_A_PLACE:
        return None
    if not _IANA_NAME.match(name):
        return None
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None
    return name


def resolve_timezone(name: str | None) -> ZoneInfo:
    """The zone to compute in: the user's when it is valid, UTC otherwise."""
    valid = normalize_timezone(name)
    return ZoneInfo(valid) if valid else ZoneInfo("UTC")


def clock_note(now: datetime, name: str | None) -> str:
    """The person's date and time in one line, for a model that must turn "tomorrow at 9" into a date."""
    zone = resolve_timezone(name)
    local = now.astimezone(zone)
    return (
        f"For the person it is now {local:%A} {local:%Y-%m-%dT%H:%M} ({zone.key}). Write a day or time they give in "
        "words as the date and time it means, in that zone and with no offset."
    )
