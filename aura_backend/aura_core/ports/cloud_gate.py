"""Ports the cloud-session gate reads (ADR-072 decision 2).

Stdlib only, like every file in ``ports/``. The gate (``tools/cloud_gate.py``) decides; these are
the facts it needs from elsewhere. Consent, allowance and capacity are built by the Railway
consent/limits package (WP-05); until it plugs in, the in-memory defaults in
``adapters/cloud_gate_defaults.py`` answer "not configured", which the gate treats as a refusal
for a customer, never as permission.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from ..domain.identifiers import UserId

__all__ = [
    "CloudConsentLookup",
    "CloudPlanLookup",
    "GithubConnectionLookup",
    "SandboxAllowanceLookup",
    "SandboxCapacityLookup",
    "CloudSubject",
]


@dataclass(frozen=True, slots=True)
class CloudSubject:
    """Who is asking, as the gate needs to know it.

    ``by_role`` is True when the Engineer capability comes from the person's role (staff);
    ``plan_engineer`` when the active workspace's plan includes ``engineer``. A person with
    neither is not entitled; a person with only the plan is a *customer*. The Engineer does not
    bring cloud sessions with it: that is :class:`CloudPlanLookup`.
    """

    user_id: UserId
    by_role: bool = False
    plan_engineer: bool = False

    @property
    def entitled(self) -> bool:
        return self.by_role or self.plan_engineer

    @property
    def customer(self) -> bool:
        return not self.by_role


@runtime_checkable
class CloudPlanLookup(Protocol):
    async def has_cloud_sessions(self, subject: CloudSubject) -> bool:
        """Whether a workspace of this person's has a plan that includes cloud sessions: the one
        their sandbox hours would count against. Asked for customers only."""


@runtime_checkable
class CloudConsentLookup(Protocol):
    async def has_current_consent(self, user_id: UserId) -> bool:
        """Whether the person has accepted the current cloud notice and not revoked it."""


@runtime_checkable
class GithubConnectionLookup(Protocol):
    async def is_connected(self, user_id: UserId) -> bool:
        """Whether this person has connected **their own** GitHub (per-person OAuth)."""


@runtime_checkable
class SandboxAllowanceLookup(Protocol):
    async def hours_left(self, subject: CloudSubject) -> float | None:
        """Sandbox hours left this month; ``None`` means no per-person allowance (staff)."""


@runtime_checkable
class SandboxCapacityLookup(Protocol):
    async def has_capacity(self, subject: CloudSubject) -> bool:
        """Whether the platform cap and the running-sandbox cap leave room for this person."""
