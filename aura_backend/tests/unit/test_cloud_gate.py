"""ADR-072 decision 2: the per-request cloud eligibility rule, one test per refusal code, plus the
fail-closed behaviour a customer boundary needs (an unwired or failing plug-in never grants)."""

from __future__ import annotations

import pytest

from aura_core.adapters.cloud_gate_defaults import (
    InMemoryCloudConsent,
    InMemoryCloudPlans,
    InMemorySandboxAllowance,
    InMemorySandboxCapacity,
)
from aura_core.domain import UserId
from aura_core.domain.errors import CLOUD_REFUSAL_CODES, CloudRefusedError
from aura_core.ports.cloud_gate import CloudSubject
from aura_core.tools.cloud_gate import CloudGate

ALICE = UserId("alice")
BOB = UserId("bob")


class _Github:
    def __init__(self, *connected: UserId) -> None:
        self.connected = {u.value for u in connected}

    async def is_connected(self, user_id: UserId) -> bool:
        return user_id.value in self.connected


class _Boom:
    async def has_cloud_sessions(self, subject):  # noqa: ANN001
        raise RuntimeError("store down")

    async def is_connected(self, user_id):  # noqa: ANN001
        raise RuntimeError("store down")

    async def has_current_consent(self, user_id):  # noqa: ANN001
        raise RuntimeError("store down")

    async def hours_left(self, subject):  # noqa: ANN001
        raise RuntimeError("store down")

    async def has_capacity(self, subject):  # noqa: ANN001
        raise RuntimeError("store down")


def _gate(*, sandbox=True, customers=True, testers=(), plan=None, github=None, consent=None, allowance=None, capacity=None):
    consent = consent if consent is not None else InMemoryCloudConsent()
    allowance = allowance if allowance is not None else InMemorySandboxAllowance()
    capacity = capacity if capacity is not None else InMemorySandboxCapacity()
    return CloudGate(
        sandbox_available=lambda: sandbox, customers_enabled=customers, test_accounts=testers,
        plan=plan if plan is not None else InMemoryCloudPlans(ALICE, BOB),
        github=github if github is not None else _Github(ALICE, BOB),
        consent=consent, allowance=allowance, capacity=capacity,
    )


def _ready_customer_gate():
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 5.0)
    return _gate(consent=consent, allowance=allowance)


CUSTOMER = CloudSubject(ALICE, by_role=False, plan_engineer=True)
STAFF = CloudSubject(ALICE, by_role=True)


async def _code(gate, subject):
    return (await gate.evaluate(subject)).code


async def test_a_ready_customer_is_eligible_and_sees_the_facts() -> None:
    decision = await _ready_customer_gate().evaluate(CUSTOMER)
    assert decision.eligible and decision.code is None
    assert (decision.github_connected, decision.consent_required, decision.hours_left) == (True, False, 5.0)


@pytest.mark.parametrize("subject", [
    CloudSubject(ALICE), CloudSubject(ALICE, by_role=False, plan_engineer=False),
])
async def test_no_role_and_no_plan_is_not_entitled(subject) -> None:
    assert await _code(_ready_customer_gate(), subject) == "engineer_not_entitled"


async def test_sandbox_off_is_unavailable_for_everyone() -> None:
    gate = _gate(sandbox=False)
    assert await _code(gate, CUSTOMER) == "cloud_unavailable"
    assert await _code(gate, STAFF) == "cloud_unavailable"


async def test_customers_flag_off_refuses_customers_only() -> None:
    consent = InMemoryCloudConsent()
    consent.grant(ALICE)
    gate = _gate(customers=False, consent=consent)
    decision = await gate.evaluate(CUSTOMER)
    assert (decision.code, decision.reason) == ("cloud_unavailable", "customers_off")
    assert await _code(gate, STAFF) is None  # staff are never governed by the customer flag


async def test_a_test_account_passes_the_customer_switch_and_stays_a_customer() -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    for person in (ALICE, BOB):
        consent.grant(person)
        allowance.set_hours(person, 5.0)
    gate = _gate(customers=False, testers=(ALICE.value,), consent=consent, allowance=allowance)
    decision = await gate.evaluate(CUSTOMER)
    assert (decision.eligible, decision.customer, decision.hours_left) == (True, True, 5.0)
    # Bob has everything Alice has except his name on the list.
    other = await gate.evaluate(CloudSubject(BOB, plan_engineer=True))
    assert (other.eligible, other.code, other.reason) == (False, "cloud_unavailable", "customers_off")


@pytest.mark.parametrize("broken, code", [
    (dict(sandbox=False), "cloud_unavailable"),
    (dict(plan=InMemoryCloudPlans()), "cloud_not_in_plan"),
    (dict(github=_Github()), "github_not_connected"),
    (dict(consent=InMemoryCloudConsent()), "cloud_consent_required"),
    (dict(allowance=InMemorySandboxAllowance()), "sandbox_hours_exhausted"),
    (dict(plan=_Boom()), "cloud_unavailable"),
    (dict(github=_Boom()), "cloud_unavailable"),
    (dict(consent=_Boom()), "cloud_unavailable"),
    (dict(allowance=_Boom()), "cloud_unavailable"),
    (dict(capacity=_Boom()), "cloud_unavailable"),
])
async def test_a_test_account_still_needs_every_other_step(broken, code) -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 5.0)
    gate = _gate(**{"customers": False, "testers": (ALICE.value,), "consent": consent,
                    "allowance": allowance, **broken})
    assert await _code(gate, CUSTOMER) == code


async def test_a_test_account_with_no_hours_or_no_engineer_is_refused() -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 0.0)
    gate = _gate(customers=False, testers=(ALICE.value,), consent=consent, allowance=allowance)
    assert await _code(gate, CUSTOMER) == "sandbox_hours_exhausted"
    assert await _code(gate, CloudSubject(ALICE)) == "engineer_not_entitled"


@pytest.mark.parametrize("entry", ["", "*", "ali", "ALICE", "alice ", "alice@example.com"])
async def test_only_the_exact_account_id_matches(entry) -> None:
    assert ALICE.value == "alice"
    decision = await _gate(customers=False, testers=(entry,)).evaluate(CUSTOMER)
    assert decision.reason == "customers_off"


async def test_a_plan_with_the_engineer_but_no_cloud_sessions_is_refused_first() -> None:
    """Free: the Engineer on the person's own computer, no server sandbox."""
    gate = _gate(plan=InMemoryCloudPlans(), github=_Github())
    decision = await gate.evaluate(CUSTOMER)
    assert (decision.eligible, decision.code) == (False, "cloud_not_in_plan")
    # Nothing is asked of them that would lead nowhere.
    assert (decision.github_connected, decision.consent_required, decision.hours_left) == (None, None, None)
    with pytest.raises(CloudRefusedError) as exc:
        await gate.require(CUSTOMER)
    assert (exc.value.kind, exc.value.http_status) == ("cloud_not_in_plan", 403)


async def test_switched_off_is_said_before_the_plan() -> None:
    """Nobody is told a bigger plan would help while cloud sessions are off for everyone."""
    gate = _gate(plan=InMemoryCloudPlans(), customers=False)
    assert await _code(gate, CUSTOMER) == "cloud_unavailable"


async def test_the_plan_rule_never_applies_to_staff() -> None:
    consent = InMemoryCloudConsent()
    consent.grant(ALICE)
    assert await _code(_gate(plan=InMemoryCloudPlans(), consent=consent), STAFF) is None
    assert await _code(_gate(plan=_Boom(), consent=consent), STAFF) is None


async def test_github_not_connected() -> None:
    gate = _gate(github=_Github())  # nobody connected
    assert await _code(gate, CUSTOMER) == "github_not_connected"


async def test_a_different_persons_github_connection_does_not_count() -> None:
    gate = _gate(github=_Github(BOB))
    assert await _code(gate, CUSTOMER) == "github_not_connected"


async def test_consent_required() -> None:
    allowance = InMemorySandboxAllowance()
    allowance.set_hours(ALICE, 5.0)
    gate = _gate(allowance=allowance)  # no consent on record
    decision = await gate.evaluate(CUSTOMER)
    assert (decision.code, decision.consent_required) == ("cloud_consent_required", True)


async def test_revoked_consent_blocks_again() -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 5.0)
    gate = _gate(consent=consent, allowance=allowance)
    assert await _code(gate, CUSTOMER) is None
    consent.revoke(ALICE)
    assert await _code(gate, CUSTOMER) == "cloud_consent_required"


async def test_hours_exhausted() -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 0.0)
    assert await _code(_gate(consent=consent, allowance=allowance), CUSTOMER) == "sandbox_hours_exhausted"


async def test_capacity() -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 3.0)
    gate = _gate(consent=consent, allowance=allowance, capacity=InMemorySandboxCapacity(room=False))
    assert await _code(gate, CUSTOMER) == "sandbox_capacity"


async def test_first_failing_check_wins_in_the_documented_order() -> None:
    gate = _gate(sandbox=True, github=_Github(), capacity=InMemorySandboxCapacity(room=False))
    assert await _code(gate, CUSTOMER) == "github_not_connected"  # before consent, hours, capacity


async def test_staff_have_no_allowance_but_still_need_their_github() -> None:
    gate = _gate(github=_Github(), consent=InMemoryCloudConsent())
    assert await _code(gate, STAFF) == "github_not_connected"


# -- fail closed ----------------------------------------------------------------------------------


@pytest.mark.parametrize("missing", ["plan", "github", "consent", "allowance", "capacity"])
async def test_an_unwired_plugin_refuses_a_customer(missing) -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 5.0)
    parts = dict(plan=InMemoryCloudPlans(ALICE), github=_Github(ALICE), consent=consent, allowance=allowance, capacity=InMemorySandboxCapacity())
    parts[missing] = None
    gate = CloudGate(sandbox_available=lambda: True, customers_enabled=True, **parts)
    decision = await gate.evaluate(CUSTOMER)
    assert (decision.eligible, decision.code) == (False, "cloud_unavailable")


@pytest.mark.parametrize("broken", ["plan", "github", "consent", "allowance", "capacity"])
async def test_a_failing_plugin_refuses_a_customer_never_grants(broken) -> None:
    consent, allowance = InMemoryCloudConsent(), InMemorySandboxAllowance()
    consent.grant(ALICE)
    allowance.set_hours(ALICE, 5.0)
    parts = dict(plan=InMemoryCloudPlans(ALICE), github=_Github(ALICE), consent=consent, allowance=allowance, capacity=InMemorySandboxCapacity())
    parts[broken] = _Boom()
    gate = CloudGate(sandbox_available=lambda: True, customers_enabled=True, **parts)
    decision = await gate.evaluate(CUSTOMER)
    assert (decision.eligible, decision.code) == (False, "cloud_unavailable")


async def test_require_raises_the_matching_error_kind_and_status() -> None:
    gate = _gate(github=_Github())
    with pytest.raises(CloudRefusedError) as exc:
        await gate.require(CUSTOMER)
    assert exc.value.kind == "github_not_connected" and exc.value.http_status == 403
    assert exc.value.to_dict()["error"] == "github_not_connected"


def test_every_code_has_a_status_and_only_capacity_is_retryable() -> None:
    assert set(CLOUD_REFUSAL_CODES) == {
        "engineer_not_entitled", "cloud_unavailable", "cloud_not_in_plan", "github_not_connected",
        "cloud_consent_required", "sandbox_hours_exhausted", "sandbox_capacity",
    }
    assert [c for c in CLOUD_REFUSAL_CODES if CloudRefusedError(c, "x").retryable] == ["sandbox_capacity"]


async def test_the_backstop_leaves_staff_alone_and_holds_a_customer() -> None:
    gate = _gate(customers=False, github=_Github())
    await gate.require_for_server_sandbox(STAFF)  # unchanged behaviour for staff
    with pytest.raises(CloudRefusedError):
        await gate.require_for_server_sandbox(CUSTOMER)


# -- over WP-05's real limits (consent store, usage store, CloudAllowance) -----------------------


def _real_limits(*, platform_hours: float = 200.0):
    from aura_core.adapters.cloud_gate_defaults import CloudAllowanceLookups
    from aura_core.adapters.memory_cloud_limits import InMemoryCloudConsentStore, InMemorySandboxUsageStore
    from aura_core.tools.cloud_limits import CloudAllowance, CloudLimits
    from aura_core.adapters.runtime import SystemClock

    consent, usage = InMemoryCloudConsentStore(), InMemorySandboxUsageStore()
    allowance = CloudAllowance(consent=consent, usage=usage, clock=SystemClock(), limits=CloudLimits(platform_hours=platform_hours))
    return allowance, CloudAllowanceLookups(allowance), consent


async def test_the_gate_reads_wp05s_real_consent_and_hours_and_vouches_staff() -> None:
    from datetime import datetime, timezone

    from aura_core.domain.cloud_sandbox import CLOUD_CONSENT_NOTICE_VERSION

    allowance, lookups, consent = _real_limits()
    gate = CloudGate(sandbox_available=lambda: True, customers_enabled=True, github=_Github(ALICE),
                     plan=lookups, consent=lookups, allowance=lookups, capacity=lookups, observe=lookups.vouch)
    assert await _code(gate, CUSTOMER) == "cloud_consent_required"  # nothing on record
    await consent.accept(ALICE, CLOUD_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc))
    assert await _code(gate, CUSTOMER) is None
    # Staff: no allowance of their own, and the gate told the limits so (their role is known here).
    assert await _code(gate, STAFF) is None
    assert allowance._is_staff(ALICE, None) is True
    await consent.withdraw(ALICE, at=datetime.now(timezone.utc))
    assert await _code(gate, CUSTOMER) == "cloud_consent_required"  # revoking blocks new turns


async def test_the_platform_cap_refuses_staff_and_customers_alike() -> None:
    from datetime import datetime, timezone

    from aura_core.domain.cloud_sandbox import CLOUD_CONSENT_NOTICE_VERSION

    _allowance, lookups, consent = _real_limits(platform_hours=0.0)
    await consent.accept(ALICE, CLOUD_CONSENT_NOTICE_VERSION, at=datetime.now(timezone.utc))
    gate = CloudGate(sandbox_available=lambda: True, customers_enabled=True, github=_Github(ALICE),
                     plan=lookups, consent=lookups, allowance=lookups, capacity=lookups, observe=lookups.vouch)
    assert await _code(gate, CUSTOMER) == "sandbox_hours_exhausted"
    assert await _code(gate, STAFF) == "sandbox_hours_exhausted"
