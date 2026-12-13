"""Daily per-person allowances for costly tools (FR-TL-02, owner decision R15). Stdlib only (ADR-001).

``web_search`` and ``fetch_url`` spend the operator's search quota and outbound bandwidth, so each person
gets a count per UTC day. The day is the unit the counter keys on and the moment it resets, which is what
a refused call tells the person ("resets at 00:00 UTC").
"""

from __future__ import annotations

from datetime import datetime, time, timedelta, timezone

__all__ = ["DAILY_CAP_KIND", "next_reset", "parse_daily_caps", "usage_day"]

#: The error kind of a call refused because the day's allowance is spent. Distinct from every tool
#: failure and from a policy denial, so a chip can say "daily limit" and recovery never retries it.
DAILY_CAP_KIND = "daily_cap_reached"


def usage_day(now: datetime) -> str:
    """The counter's day key: the UTC calendar date, ``2026-12-13``."""
    return now.astimezone(timezone.utc).date().isoformat()


def next_reset(now: datetime) -> datetime:
    """When the next day's allowance begins: the coming UTC midnight."""
    utc = now.astimezone(timezone.utc)
    return datetime.combine(utc.date() + timedelta(days=1), time(0), tzinfo=timezone.utc)


def parse_daily_caps(raw: str) -> tuple[tuple[str, int], ...]:
    """``"web_search=50,fetch_url=100"`` as ``(("web_search", 50), ("fetch_url", 100))``.

    Raises ``ValueError`` naming the bad item, so startup can refuse it. A cap is a whole number of at
    least 1 (an unlisted tool has no cap; 0 would silently disable the tool, and removing the tool is
    what the denylist is for). Each tool at most once.
    """
    caps: list[tuple[str, int]] = []
    seen: set[str] = set()
    for item in (p.strip() for p in raw.split(",")):
        if not item:
            continue
        name, sep, number = item.partition("=")
        name, number = name.strip(), number.strip()
        if not sep or not name or not number.isdigit() or int(number) < 1:
            raise ValueError(f"{item!r}: write it as tool_name=N with N a whole number of at least 1")
        if name in seen:
            raise ValueError(f"{name!r} is listed twice")
        seen.add(name)
        caps.append((name, int(number)))
    return tuple(caps)
