"""The minimum app build policy: which installed apps are too old to be served (2026-12-21).

Installed apps (Android, iOS, Windows, Linux, macOS) send ``X-AURA-Client-Platform`` and
``X-AURA-Client-Build`` on every request. A SuperAdmin sets, per platform, the lowest build the
server still serves (the console's App versions page); a request from an older build is answered
``426 Upgrade Required`` (``client_update_required``) so the app can send its person to the update.

The web app always runs the build the server serves, so ``web`` is accepted in the header but never
has a minimum. Stdlib only, like the rest of ``domain/``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Mapping

__all__ = [
    "CLIENT_PLATFORMS",
    "CLIENT_HEADER_PLATFORMS",
    "PLATFORM_HEADER",
    "BUILD_HEADER",
    "MAX_BUILD",
    "ClientMinBuild",
    "parse_client",
    "required_build",
]

#: The platforms a minimum can be set for, in the order the console shows them.
CLIENT_PLATFORMS: tuple[str, ...] = ("android", "windows", "linux", "macos", "ios")
#: What ``X-AURA-Client-Platform`` may say. ``web`` is valid but never blocked.
CLIENT_HEADER_PLATFORMS: frozenset[str] = frozenset((*CLIENT_PLATFORMS, "web"))
PLATFORM_HEADER = "x-aura-client-platform"
BUILD_HEADER = "x-aura-client-build"
#: The largest build number accepted, in a header or as a minimum (a Postgres INTEGER).
MAX_BUILD = 2_147_483_647


@dataclass(frozen=True, slots=True)
class ClientMinBuild:
    """A SuperAdmin's minimum build for one platform, set in the console."""

    platform: str
    min_build: int
    updated_at: datetime
    updated_by: str


def parse_client(platform: str | None, build: str | None) -> tuple[str, int] | None:
    """The ``(platform, build)`` a request says it comes from, or ``None`` when either header is
    missing or not valid (unknown platform, not a whole number, 0 or less, too large). Leading and
    trailing spaces are ignored and the platform is case-insensitive."""
    if platform is None or build is None:
        return None
    name = platform.strip().lower()
    if name not in CLIENT_HEADER_PLATFORMS:
        return None
    raw = build.strip()
    if not raw.isascii() or not raw.isdigit() or len(raw) > 10:
        return None
    number = int(raw)
    if not 1 <= number <= MAX_BUILD:
        return None
    return name, number


def required_build(policy: Mapping[str, int | None], platform: str, build: int) -> int | None:
    """The minimum build ``platform`` must reach when ``build`` is below it, else ``None``."""
    if platform not in CLIENT_PLATFORMS:
        return None
    minimum = policy.get(platform)
    if minimum is None or minimum <= 0:
        return None
    return minimum if build < minimum else None
