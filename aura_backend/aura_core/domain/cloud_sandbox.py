"""Cloud sandbox consent, hours and capacity: the vocabulary (ADR-072 decision 6, WP-05).

Stdlib only. The three refusals are the error codes a client explains in words:

* ``cloud_consent_required``: the person has not agreed to the cloud notice (or withdrew);
* ``sandbox_hours_exhausted``: the plan's monthly sandbox hours, or the platform's, are used up;
* ``sandbox_capacity``: nothing may run right now (the person's own running limit, or the
  platform's). The caller can retry later.

They are also :class:`~aura_core.domain.errors.ToolExecutionError`, so a tool body can raise one
and the agent reports it; over HTTP the ``kind`` is the error code.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .errors import ToolExecutionError
from .identifiers import UserId

__all__ = [
    "CLOUD_CONSENT_NOTICE_KEY",
    "CLOUD_CONSENT_NOTICE_VERSION",
    "CLOUD_CONSENT_NOTICE_IS_PLACEHOLDER",
    "CloudConsent",
    "CloudConsentRequiredError",
    "SandboxHoursExhaustedError",
    "SandboxCapacityError",
    "SandboxSpan",
    "HoursStatus",
    "month_bounds",
]

#: The cloud notice a person agrees to before the *server* runs and keeps their code (ADR-072
#: decision 6). The client carries the text itself (``engineerCloudConsentPoint*`` in both languages,
#: ``aura_client/lib/l10n``) under the same version; this key only names it.
#:
#: The text makes promises the deployment has to keep: 72 hours for an unused workspace
#: (``AURA_SANDBOX_WORKSPACE_TTL_HOURS``), 30 days for a session's record (``AURA_CLOUD_RETENTION_*``,
#: run by ``scripts/cloud_sandbox_janitor.py``), and a workspace in the United States (the broker's
#: region). Change one of those and the notice changes with it.
CLOUD_CONSENT_NOTICE_KEY = "cloud_consent_notice.2026-12-28"
#: Changing the notice means a new version, and everyone is asked again. A record of the old
#: ``placeholder-0`` is a record of agreeing to *no approved text*, so it does not count.
CLOUD_CONSENT_NOTICE_VERSION = "2026-12-28"
#: True would tell every client not to present the notice (no approved wording).
CLOUD_CONSENT_NOTICE_IS_PLACEHOLDER = False


@dataclass(frozen=True, slots=True)
class CloudConsent:
    """One person's answer to the cloud notice. A withdrawal keeps the row (it is itself on
    record); only account erasure deletes it."""

    user_id: UserId
    notice_version: str
    accepted_at: datetime
    withdrawn_at: datetime | None = None

    def is_current(self, version: str = CLOUD_CONSENT_NOTICE_VERSION) -> bool:
        return self.withdrawn_at is None and self.notice_version == version


class CloudConsentRequiredError(ToolExecutionError):
    kind = "cloud_consent_required"
    http_status = 403
    retryable = False

    def __init__(self, message: str = "agree to the cloud notice before using the cloud sandbox",
                 **kwargs: object) -> None:
        details = dict(kwargs.pop("details", None) or {})  # type: ignore[arg-type]
        details.setdefault("current_version", CLOUD_CONSENT_NOTICE_VERSION)
        super().__init__(message, tool="cloud_sandbox", details=details, **kwargs)  # type: ignore[arg-type]


class SandboxHoursExhaustedError(ToolExecutionError):
    kind = "sandbox_hours_exhausted"
    http_status = 429
    retryable = False

    def __init__(self, message: str, *, scope: str = "plan", **kwargs: object) -> None:
        details = dict(kwargs.pop("details", None) or {})  # type: ignore[arg-type]
        details.setdefault("scope", scope)  # ``plan`` (the person's or team's) or ``platform``
        super().__init__(message, tool="cloud_sandbox", details=details, **kwargs)  # type: ignore[arg-type]


class SandboxCapacityError(ToolExecutionError):
    kind = "sandbox_capacity"
    http_status = 503
    retryable = True

    def __init__(self, message: str, **kwargs: object) -> None:
        super().__init__(message, tool="cloud_sandbox", **kwargs)  # type: ignore[arg-type]


@dataclass(frozen=True, slots=True)
class SandboxSpan:
    """One sandbox's life, boot to destroy. ``ended_at`` is ``None`` while it runs.

    ``scope_id`` is whose allowance it counts against (a team workspace pools; a person's own
    workspace is theirs alone); ``None`` for a staff member, who count towards the platform cap
    only."""

    key: str
    sandbox_id: str
    owner_id: str | None
    scope_id: str | None
    started_at: datetime
    ended_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class HoursStatus:
    """What the client shows: hours used and left this month. ``None`` allowed/left means the
    caller has no per-person allowance (staff); the platform figures always exist."""

    period: str
    resets_at: datetime
    used_hours: float
    allowed_hours: float | None
    left_hours: float | None
    platform_used_hours: float
    platform_allowed_hours: float
    platform_left_hours: float

    @property
    def exhausted(self) -> bool:
        return (self.left_hours is not None and self.left_hours <= 0) or self.platform_left_hours <= 0


def month_bounds(now: datetime) -> tuple[datetime, datetime, str]:
    """The UTC calendar month ``now`` falls in: ``(start, next_start, "YYYY-MM")``."""
    at = now.astimezone(timezone.utc)
    start = at.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    following = (start + timedelta(days=32)).replace(day=1)
    return start, following, f"{start.year:04d}-{start.month:02d}"
