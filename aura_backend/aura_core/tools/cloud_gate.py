"""The per-request eligibility check for cloud sessions (ADR-072 decision 2, WP-04).

One rule, read by every place a person reaches the server-side sandbox: the cloud routes, the
workspace routes and the engineer tools' server fallback. It replaces a startup switch (the
sandbox clause of ``AURA_ENGINEER_FOR_CUSTOMERS``), so a mistake here is one customer's repository
reaching another: the gate is **fail-closed**. A fact that cannot be read, a plug-in that is not
wired and a check that raises all refuse a customer; none of them grants.

Order, so the client explains the first thing the person can act on:

1. ``engineer_not_entitled``    -- neither the role nor the plan has the Engineer
2. ``cloud_unavailable``        -- the sandbox is off, or so is ``AURA_SANDBOX_CUSTOMERS_ENABLED`` for a
                                 customer whose account is not in ``AURA_SANDBOX_TEST_ACCOUNTS``
3. ``cloud_not_in_plan``        -- (customer) no workspace of theirs has a plan with cloud sessions
4. ``github_not_connected``     -- the person's *own* GitHub (a shared operator token never counts)
5. ``cloud_consent_required``   -- the cloud notice is not on record
6. ``sandbox_hours_exhausted``  -- the monthly allowance is spent (plug-in, WP-05)
7. ``sandbox_capacity``         -- the platform cap leaves no room (plug-in, WP-05)

Layering: domain and ports only. The facts come in through ``ports/cloud_gate.py``.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Callable, Collection

from ..domain.errors import CloudRefusedError
from ..ports.cloud_gate import (
    CloudConsentLookup,
    CloudPlanLookup,
    CloudSubject,
    GithubConnectionLookup,
    SandboxAllowanceLookup,
    SandboxCapacityLookup,
)

logger = logging.getLogger(__name__)

__all__ = ["CloudGate", "CloudDecision", "ENGINEER_VIA_PLAN"]

#: Stamped on a turn's capabilities by ``admit_turn`` when the Engineer comes from the workspace's
#: plan and not from a role. A role-holder never carries it, so the tool layer can tell a customer
#: from staff without a new field on the kernel's request.
ENGINEER_VIA_PLAN = "engineer_via_plan"

_MESSAGES = {
    "engineer_not_entitled": "The Engineer is not part of this account's plan.",
    "cloud_unavailable": "Cloud sessions are not available right now.",
    "cloud_not_in_plan": "Cloud sessions are not part of this account's plan.",
    "github_not_connected": "Connect your own GitHub account to use cloud sessions.",
    "cloud_consent_required": "Accept the cloud sessions notice to continue.",
    "sandbox_hours_exhausted": "This month's cloud sandbox hours are used up.",
    "sandbox_capacity": "Cloud sessions are at capacity. Try again shortly.",
}


@dataclass(frozen=True, slots=True)
class CloudDecision:
    """The outcome plus the facts a client may show. ``None`` means "not known / not wired"."""

    eligible: bool
    code: str | None = None
    reason: str | None = None
    customer: bool = False
    github_connected: bool | None = None
    consent_required: bool | None = None
    hours_left: float | None = None

    def raise_if_refused(self) -> None:
        if not self.eligible:
            assert self.code is not None
            raise CloudRefusedError(
                self.code, _MESSAGES[self.code], details={"reason": self.reason} if self.reason else None
            )


class CloudGate:
    def __init__(
        self,
        *,
        sandbox_available: Callable[[], bool],
        customers_enabled: bool = False,
        test_accounts: Collection[str] = (),
        plan: CloudPlanLookup | None = None,
        github: GithubConnectionLookup | None = None,
        consent: CloudConsentLookup | None = None,
        allowance: SandboxAllowanceLookup | None = None,
        capacity: SandboxCapacityLookup | None = None,
        observe: Callable[[CloudSubject], None] | None = None,
        on_refusal: Callable[[CloudDecision, CloudSubject], None] | None = None,
    ) -> None:
        self._sandbox_available = sandbox_available
        self._customers_enabled = customers_enabled
        #: Account ids the owner named to try cloud sessions while customers are kept out. A test
        #: account is still a customer: it skips the customer switch and no other step.
        self._test_accounts = frozenset(test_accounts)
        self._plan = plan
        self._github = github
        self._consent = consent
        self._allowance = allowance
        self._capacity = capacity
        #: Called with every subject the gate evaluates: how the limits learn who is staff.
        self._observe = observe
        #: Called when :meth:`require` refuses (an action was blocked), not for every ``evaluate``
        #: (a capability probe such as ``GET /agents`` is not a refusal). Telemetry only (WP-11).
        self._on_refusal = on_refusal

    async def evaluate(self, subject: CloudSubject) -> CloudDecision:
        customer = subject.customer
        if self._observe is not None:
            try:
                self._observe(subject)
            except Exception:  # never let bookkeeping decide an eligibility
                logger.warning("cloud gate observer failed", exc_info=True)
        if not subject.entitled:
            return CloudDecision(False, "engineer_not_entitled", customer=customer)
        if not self._sandbox_available():
            return CloudDecision(False, "cloud_unavailable", "sandbox_off", customer=customer)
        if customer and not self._customers_enabled and subject.user_id.value not in self._test_accounts:
            return CloudDecision(False, "cloud_unavailable", "customers_off", customer=customer)

        # The Engineer comes with every plan; the server sandbox does not. Asked before the steps a
        # person could take (GitHub, the notice), so nobody does them for a plan without it.
        if customer:
            included = await self._read("plan", self._plan, lambda p: p.has_cloud_sessions(subject))
            if included is _UNKNOWN:
                return CloudDecision(False, "cloud_unavailable", "plan_unavailable", customer=True)
            if not included:
                return CloudDecision(False, "cloud_not_in_plan", customer=True)

        # Facts, read once. A lookup that raises is an unknown, and an unknown refuses a customer.
        github = await self._read("github", self._github, lambda p: p.is_connected(subject.user_id))
        consent = await self._read("consent", self._consent, lambda p: p.has_current_consent(subject.user_id))
        hours = await self._read("allowance", self._allowance, lambda p: p.hours_left(subject))
        room = await self._read("capacity", self._capacity, lambda p: p.has_capacity(subject))
        facts = dict(
            customer=customer,
            github_connected=None if github is _UNKNOWN else bool(github),
            consent_required=None if consent is _UNKNOWN else not consent,
            hours_left=None if hours in (_UNKNOWN, None) else float(hours),
        )

        def refuse(code: str, why: str | None = None) -> CloudDecision:
            return CloudDecision(False, code, why, **facts)

        # A customer needs every plug-in wired; staff skip a plug-in that is not (their operator
        # path predates these checks), but are refused by one that answers no.
        for name, value in (("github", github), ("consent", consent), ("allowance", hours), ("capacity", room)):
            if value is _UNKNOWN and customer:
                return refuse("cloud_unavailable", f"{name}_unavailable")
        if github is not _UNKNOWN and not github:
            return refuse("github_not_connected")
        if consent is not _UNKNOWN and not consent:
            return refuse("cloud_consent_required")
        if hours not in (_UNKNOWN, None) and float(hours) <= 0:
            return refuse("sandbox_hours_exhausted")
        if hours is None and customer:
            # A customer always has an allowance; "no allowance" would be unmetered spend.
            return refuse("cloud_unavailable", "allowance_unavailable")
        if room is not _UNKNOWN and not room:
            return refuse("sandbox_capacity")
        return CloudDecision(True, **facts)

    async def require(self, subject: CloudSubject) -> CloudDecision:
        decision = await self.evaluate(subject)
        if not decision.eligible and self._on_refusal is not None:
            try:
                self._on_refusal(decision, subject)
            except Exception:  # observation never changes an eligibility decision
                logger.warning("cloud gate refusal hook failed", exc_info=True)
        decision.raise_if_refused()
        return decision

    async def require_for_server_sandbox(self, subject: CloudSubject) -> None:
        """The backstop at the places that open the server sandbox outside a cloud route.

        Staff keep today's behaviour exactly (they were never refused here); a customer gets the
        full rule."""
        if subject.by_role:
            return
        await self.require(subject)

    @staticmethod
    async def _read(name: str, plugin, call):
        if plugin is None:
            return _UNKNOWN
        try:
            return await call(plugin)
        except Exception:
            logger.warning("cloud gate could not read %s", name, exc_info=True)
            return _UNKNOWN


class _Unknown:
    def __repr__(self) -> str:  # pragma: no cover
        return "<unknown>"

    def __bool__(self) -> bool:
        return False

    def __eq__(self, other: object) -> bool:
        return other is self

    def __hash__(self) -> int:
        return 0


_UNKNOWN = _Unknown()
