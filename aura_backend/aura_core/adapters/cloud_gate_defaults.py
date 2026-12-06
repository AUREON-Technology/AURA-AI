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
    "GithubIdentityConnection",
    "InMemoryCloudConsent",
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
