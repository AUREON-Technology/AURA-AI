"""Consent, hours and capacity for cloud sandboxes: the one object the rest of the platform asks.

``CloudAllowance`` answers three questions, each with the error code a client explains in words
(ADR-072 decision 6):

* :meth:`consent_on_record`: has the person agreed to the current cloud notice?
  (``cloud_consent_required``)
* :meth:`hours_left`: monthly sandbox hours left for the person or their team, and the
  platform's. (``sandbox_hours_exhausted``)
* :meth:`capacity_available`: may another sandbox run now, platform-wide and for this person?
  (``sandbox_capacity``)

and :meth:`admit` asks all three in that order and raises the first refusal. WP-04's customer gate
calls the three read methods for ``GET /agents`` and ``admit`` before a cloud turn; the workspace
manager calls ``admit`` before every tool call that opens a workspace, which is what makes "a
running command finishes, the next is refused" true.

**Admission is a check, not a reservation.** Two workers that both see room can both boot a
sandbox, so a cap can be overshot by the number of opens racing inside one window. The per-person
running limit bounds that, and the cost of the overshoot is a few sandbox-minutes.

**Who counts as staff.** Staff have no per-person allowance but count towards the platform caps.
The tool layer does not know a caller's role, so the check **fails closed**: a person is a customer
unless something that does know has said otherwise. A caller that knows (WP-04's gate reads the
role) either passes ``staff=`` to :meth:`admit` or, for the tool calls that follow in the same
turn, calls :meth:`vouch` once. A downgraded customer therefore loses access at once: their
workspace's plan no longer includes cloud sessions, and nothing vouches for them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from ..domain.cloud_sandbox import (
    CLOUD_CONSENT_NOTICE_VERSION,
    CloudConsentRequiredError,
    HoursStatus,
    SandboxCapacityError,
    SandboxHoursExhaustedError,
    month_bounds,
)
from ..domain.identifiers import UserId
from ..ports.cloud_limits import (
    CloudConsentStore,
    SandboxScope,
    SandboxScopeResolver,
    SandboxUsageStore,
)

__all__ = ["CloudAllowance", "CloudLimits"]

_HOUR = 3600.0


@dataclass(frozen=True, slots=True)
class CloudLimits:
    """The adopted defaults (ADR-072 "Decisions closed at acceptance", item 4), as settings."""

    hours_per_seat: float = 20.0
    platform_hours: float = 200.0
    platform_max_running: int = 20
    max_running_per_user: int = 1


class CloudAllowance:
    def __init__(
        self, *, consent: CloudConsentStore, usage: SandboxUsageStore, limits: CloudLimits,
        clock: Any, scope_resolver: SandboxScopeResolver | None = None,
        notice_version: str = CLOUD_CONSENT_NOTICE_VERSION,
        telemetry: Any = None,
    ) -> None:
        self._telemetry = telemetry  # CloudTelemetry (WP-11) or None; observation only
        self._consent = consent
        self._usage = usage
        self._limits = limits
        self._clock = clock
        self._resolve = scope_resolver
        self._notice_version = notice_version
        self._vouched: dict[str, tuple[bool, datetime]] = {}

    def _now(self) -> datetime:
        return self._clock.now()

    @property
    def limits(self) -> CloudLimits:
        return self._limits

    #: How long a vouch stands: a turn's tool calls, not a standing exemption.
    _VOUCH_TTL_S = 1800.0

    def vouch(self, user_id: UserId, *, staff: bool) -> None:
        """Record, for this process and for a while, whether the gate found ``user_id`` to be
        staff. The role is known where the request is authenticated and nowhere below it."""
        now = self._now()
        self._vouched[user_id.value] = (staff, now + timedelta(seconds=self._VOUCH_TTL_S))
        if len(self._vouched) > 1024:
            for key in [k for k, (_s, until) in self._vouched.items() if until <= now]:
                del self._vouched[key]
            while len(self._vouched) > 1024:
                self._vouched.pop(next(iter(self._vouched)))

    def _is_staff(self, user_id: UserId, staff: bool | None) -> bool:
        if staff is not None:
            return staff
        vouched = self._vouched.get(user_id.value)
        return vouched is not None and vouched[1] > self._now() and vouched[0]

    # -- the three questions -----------------------------------------------------------------

    async def consent_on_record(self, user_id: UserId) -> bool:
        record = await self._consent.get(user_id)
        return record is not None and record.is_current(self._notice_version)

    async def scope_for(self, user_id: UserId) -> SandboxScope | None:
        if self._resolve is None:
            return SandboxScope(scope_id=f"user:{user_id.value}", seats=1, engineer=True)
        scope = await self._resolve(user_id.value)
        return scope if scope is not None and scope.engineer else None

    async def hours_left(self, user_id: UserId, *, staff: bool | None = None) -> HoursStatus:
        now = self._now()
        start, end, period = month_bounds(now)
        scope = None if self._is_staff(user_id, staff) else await self.scope_for(user_id)
        platform_used = await self._usage.seconds_used(start=start, end=end, now=now) / _HOUR
        used = allowed = left = None
        if scope is not None:
            used = await self._usage.seconds_used(
                start=start, end=end, scope_id=scope.scope_id, now=now) / _HOUR
            allowed = self._limits.hours_per_seat * max(scope.seats, 1)
            left = max(0.0, allowed - used)
        else:
            # Staff: no allowance of their own; their time is still the platform's.
            used = await self._usage.seconds_used(
                start=start, end=end, owner_id=user_id.value, now=now) / _HOUR
        return HoursStatus(
            period=period, resets_at=end, used_hours=round(used, 4),
            allowed_hours=allowed, left_hours=None if left is None else round(left, 4),
            platform_used_hours=round(platform_used, 4),
            platform_allowed_hours=self._limits.platform_hours,
            platform_left_hours=round(max(0.0, self._limits.platform_hours - platform_used), 4),
        )

    async def capacity_available(self, user_id: UserId) -> bool:
        """Whether a sandbox may start now: under the platform running cap. The person's own
        running limit is not a refusal: the manager saves their *own* least-recent workspace."""
        return await self._usage.running_count() < self._limits.platform_max_running

    # -- admission ---------------------------------------------------------------------------

    async def admit(self, user_id: UserId, *, staff: bool | None = None) -> None:
        """Raise the first refusal that applies: consent, then hours, then capacity."""
        try:
            await self._admit(user_id, staff=staff)
        except (CloudConsentRequiredError, SandboxHoursExhaustedError, SandboxCapacityError) as refusal:
            if self._telemetry is not None:
                self._telemetry.refusal(refusal.kind, source="allowance", owner_id=user_id.value)
            raise

    async def _admit(self, user_id: UserId, *, staff: bool | None = None) -> None:
        if not await self.consent_on_record(user_id):
            raise CloudConsentRequiredError()
        is_staff = self._is_staff(user_id, staff)
        scope = None if is_staff else await self.scope_for(user_id)
        if not is_staff and scope is None:
            # A customer none of whose workspaces has a plan with cloud sessions (Free, a downgrade).
            raise SandboxHoursExhaustedError(
                "this plan has no cloud sandbox hours", scope="plan", details={"allowed_hours": 0}
            )
        status = await self.hours_left(user_id, staff=is_staff)
        if status.platform_left_hours <= 0:
            raise SandboxHoursExhaustedError(
                "the platform's cloud sandbox hours for this month are used up; "
                "they come back on " + status.resets_at.date().isoformat(), scope="platform",
                details={"resets_at": status.resets_at.isoformat()},
            )
        if status.left_hours is not None and status.left_hours <= 0:
            raise SandboxHoursExhaustedError(
                "this plan's cloud sandbox hours for the month are used up; "
                "they come back on " + status.resets_at.date().isoformat(), scope="plan",
                details={"resets_at": status.resets_at.isoformat(),
                         "allowed_hours": status.allowed_hours},
            )
        if not await self.capacity_available(user_id):
            raise SandboxCapacityError(
                "no cloud sandbox is free right now; nothing was started, try again shortly"
            )
