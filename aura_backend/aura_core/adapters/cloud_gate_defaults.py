"""Adapters for the cloud gate's ports (``ports/cloud_gate.py``).

``GithubIdentityConnection`` reads the person's own connected GitHub identity -- the same store
the engineer's GitHub tools use, so "connected" means what the tools mean. The ``InMemory*``
classes are real, empty-by-default stand-ins for the consent, allowance and capacity data the
Railway limits package (WP-05) supplies: they answer exactly what they were told and nothing
else, which is also how the gate tests drive every refusal.
"""

from __future__ import annotations

from typing import Any

from ..domain.identifiers import UserId
from ..ports.cloud_gate import CloudSubject

__all__ = [
    "CloudAllowanceLookups",
    "GithubIdentityConnection",
    "InMemoryCloudConsent",
    "InMemoryCloudPlans",
    "InMemorySandboxAllowance",
    "InMemorySandboxCapacity",
]


class GithubIdentityConnection:
    """Connected means: this person has their own OAuth identity and its token is still usable.
    A shared operator token never makes anyone "connected"."""

    def __init__(self, identities: Any, clock: Any) -> None:
        self._identities = identities
        self._clock = clock

    async def is_connected(self, user_id: UserId) -> bool:
        from ..domain.github_identity import token_usability

        identity = await self._identities.get(user_id)
        if identity is None:
            return False
        usable, _ = token_usability(
            token_expires_at=identity.token_expires_at,
            has_refresh_token=bool(identity.refresh_token),
            refresh_token_expires_at=identity.refresh_token_expires_at,
            now=self._clock.now(),
        )
        return bool(usable)


class CloudAllowanceLookups:
    """The gate's plan, consent, hours and capacity ports, answered by WP-05's ``CloudAllowance``
    (``tools/cloud_limits.py``), the same object the workspace manager asks when a sandbox starts,
    so the gate and the manager cannot disagree."""

    def __init__(self, allowance: Any) -> None:
        self._allowance = allowance

    def vouch(self, subject: CloudSubject) -> None:
        """Tell the limits who is staff: the role is known here and nowhere below, and its
        fail-closed default is "customer"."""
        self._allowance.vouch(subject.user_id, staff=subject.by_role)

    async def has_cloud_sessions(self, subject: CloudSubject) -> bool:
        return await self._allowance.scope_for(subject.user_id) is not None

    async def has_current_consent(self, user_id: UserId) -> bool:
        return await self._allowance.consent_on_record(user_id)

    async def hours_left(self, subject: CloudSubject) -> float | None:
        status = await self._allowance.hours_left(subject.user_id, staff=subject.by_role)
        if status.platform_left_hours <= 0:
            return 0.0  # the platform's cap is spent: refused for staff and customers alike
        return status.left_hours  # None for staff: no allowance of their own

    async def has_capacity(self, subject: CloudSubject) -> bool:
        return await self._allowance.capacity_available(subject.user_id)


class InMemoryCloudPlans:
    """Who has a plan with cloud sessions: nobody until :meth:`include` says so."""

    def __init__(self, *users: UserId) -> None:
        self._included = {u.value for u in users}

    def include(self, user_id: UserId) -> None:
        self._included.add(user_id.value)

    def exclude(self, user_id: UserId) -> None:
        self._included.discard(user_id.value)

    async def has_cloud_sessions(self, subject: CloudSubject) -> bool:
        return subject.user_id.value in self._included


class InMemoryCloudConsent:
    def __init__(self) -> None:
        self._accepted: set[str] = set()

    def grant(self, user_id: UserId) -> None:
        self._accepted.add(user_id.value)

    def revoke(self, user_id: UserId) -> None:
        self._accepted.discard(user_id.value)

    async def has_current_consent(self, user_id: UserId) -> bool:
        return user_id.value in self._accepted


class InMemorySandboxAllowance:
    """Hours per person. A person nobody set has none: ``0.0``, which the gate reads as used up."""

    def __init__(self, *, staff_unmetered: bool = True) -> None:
        self._hours: dict[str, float] = {}
        self._staff_unmetered = staff_unmetered

    def set_hours(self, user_id: UserId, hours: float) -> None:
        self._hours[user_id.value] = hours

    async def hours_left(self, subject: CloudSubject) -> float | None:
        if subject.by_role and self._staff_unmetered:
            return None
        return self._hours.get(subject.user_id.value, 0.0)


class InMemorySandboxCapacity:
    def __init__(self, *, room: bool = True) -> None:
        self.room = room

    async def has_capacity(self, subject: CloudSubject) -> bool:
        return self.room
