"""Billing readiness, Group 1 (docs/module-readiness/billing/payments-and-subscriptions/2026-12-11).

* BR-001/BR-003 (F-01, F-02): one payable checkout per workspace, even under concurrent requests.
* BR-002 (owner decisions D-BILL-1, D-BILL-2): a superseded reference paid anyway never changes the
  plan; it buys value-equivalent extra days, or activates its own plan when nothing is running.
* SEC-001 (F-03): production never charges against Fawry's sandbox by accident.
* FR-001..003 (D-BILL-4): cancel voids renewals and keeps the card until the period ends; resume.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

import pytest

from aura_core.adapters.billing import FakePaymentProvider, InMemoryBillingLocks, InMemoryPaymentStore, InMemorySubscriptionStore
from aura_core.billing import BillingService
from aura_core.config.settings import AuraSettings, BillingSettings
from aura_core.domain.billing import DEFAULT_PRICES, PaymentStatus, Subscription, SubscriptionStatus, credit_days
from aura_core.domain.errors import AuthorizationError, ConfigurationError, ConflictError
from aura_core.domain.tenancy import Membership, WorkspaceRole

DAY = 86400


@pytest.fixture
def provider():
    return FakePaymentProvider()


@pytest.fixture
def billing(container, provider, clock):
    container.plans.clock = clock
    container.tenancy.clock = clock
    container.clock = clock
    return BillingService(
        subscriptions=InMemorySubscriptionStore(), payments=InMemoryPaymentStore(), provider=provider,
        plans=container.plans, tenancy=container.tenancy, clock=clock, audit=container.audit,
        settings=BillingSettings(enabled=True), prices=DEFAULT_PRICES, locks=InMemoryBillingLocks(),
    )


async def _team(container, owner="own"):
    return (await container.tenancy.create_team(owner, "T")).id


async def _pay(billing, provider, payment_id, amount, **kw):
    return await billing.handle_notification(provider.notification(payment_id, "paid", amount, **kw))


def _sub(clock, plan="team", seats=5, days=31) -> Subscription:
    start = clock.now()
    return Subscription(workspace_id="w", plan_id=plan, seats=seats, status=SubscriptionStatus.ACTIVE,
                        provider="fawry", period_start=start, period_end=start + timedelta(days=days), updated_at=start)


# -- domain: the credit arithmetic (D-BILL-2) --------------------------------------------------


def test_credit_days_is_value_equivalent_and_rounds_down(clock) -> None:
    sub = _sub(clock)
    assert credit_days(DEFAULT_PRICES, sub, 36000, sub.period_start) == 18     # 36000 / 60000 x 31 = 18.6
    assert credit_days(DEFAULT_PRICES, sub, 15000, sub.period_start) == 7      # a Pro reference on Team x5: 7.75
    assert credit_days(DEFAULT_PRICES, sub, 60000, sub.period_start) == 31     # a full price buys the full period
    assert credit_days(DEFAULT_PRICES, sub, 1, sub.period_start) == 0


def test_credit_days_is_zero_for_a_plan_without_a_price(clock) -> None:
    assert credit_days(DEFAULT_PRICES, _sub(clock, plan="enterprise", seats=1, days=30), 15000, clock.now()) == 0


# -- BR-001 / BR-003: one payable checkout -----------------------------------------------------


async def test_a_new_checkout_voids_the_earlier_unpaid_one(billing, container) -> None:
    team = await _team(container)
    first = await billing.checkout("own", team, "team", 3, email=None)
    second = await billing.checkout("own", team, "team", 5, email=None)
    assert (await billing.payments.get(first["payment_id"])).status is PaymentStatus.FAILED
    assert (await billing.payments.get(second["payment_id"])).status is PaymentStatus.PENDING
    voided = await container.audit.query(action="billing.payment_voided")
    assert [e.detail["payment_id"] for e in voided] == [first["payment_id"]]


async def test_concurrent_checkouts_leave_one_payable_reference(billing, provider, container) -> None:
    """F-02: the reference used to be issued after the lock was released, so both survived."""
    team = await _team(container)
    original = provider.create_reference

    async def yielding(payment, **kwargs):
        for _ in range(3):
            await asyncio.sleep(0)
        return await original(payment, **kwargs)

    provider.create_reference = yielding
    await asyncio.gather(billing.checkout("own", team, "team", 3, email=None),
                         billing.checkout("own", team, "team", 4, email=None))
    payable = [p for p in await billing.payments.pending(before=None) if p.workspace_id == team]
    assert len(payable) == 1


# -- BR-002: a superseded reference paid anyway ------------------------------------------------


async def test_a_stale_reference_paid_after_an_upgrade_buys_days_not_a_downgrade(billing, provider, container) -> None:
    """F-01: it used to set the plan back to Team x3 and add a month."""
    team = await _team(container)
    stale = await billing.checkout("own", team, "team", 3, email=None)
    upgrade = await billing.checkout("own", team, "team", 5, email=None)
    assert await _pay(billing, provider, upgrade["payment_id"], 60000) == "applied"
    before = await billing.subscriptions.get(team)

    assert await _pay(billing, provider, stale["payment_id"], 36000) == "credited"

    after = await billing.subscriptions.get(team)
    assert (after.plan_id, after.seats, after.status) == ("team", 5, SubscriptionStatus.ACTIVE)
    assert after.period_end == before.period_end + timedelta(days=16)   # 0.6 of February's 28 days
    assert after.last_payment_id == before.last_payment_id      # the period still belongs to its payment
    assert (await container.plans.entitlement(team))[0].id == "team"
    assert (await billing.payments.get(stale["payment_id"])).status is PaymentStatus.PAID
    credited = await container.audit.query(action="billing.late_payment_credited")
    assert credited and credited[0].detail["days"] == 16 and credited[0].detail["payment_id"] == stale["payment_id"]


async def test_a_credited_payment_is_credited_once(billing, provider, container) -> None:
    team = await _team(container)
    stale = await billing.checkout("own", team, "team", 3, email=None)
    upgrade = await billing.checkout("own", team, "team", 5, email=None)
    await _pay(billing, provider, upgrade["payment_id"], 60000)
    await _pay(billing, provider, stale["payment_id"], 36000)
    end = (await billing.subscriptions.get(team)).period_end
    assert await _pay(billing, provider, stale["payment_id"], 36000) == "duplicate"
    await billing.run_cycle()
    assert (await billing.subscriptions.get(team)).period_end == end


async def test_a_stale_reference_paid_after_expiry_activates_its_own_plan(billing, provider, container) -> None:
    """D-BILL-2: with nothing running, the money buys what it was for."""
    team = await _team(container)
    stale = await billing.checkout("own", team, "team", 3, email=None)
    upgrade = await billing.checkout("own", team, "team", 5, email=None)
    await _pay(billing, provider, upgrade["payment_id"], 60000)
    await billing.cancel("own", team)
    sub = await billing.subscriptions.get(team)
    container.clock.advance((sub.period_end - container.clock.now()).total_seconds() + DAY)
    await billing.run_cycle()
    assert (await billing.subscriptions.get(team)).status is SubscriptionStatus.EXPIRED

    assert await _pay(billing, provider, stale["payment_id"], 36000) == "applied"

    after = await billing.subscriptions.get(team)
    assert (after.plan_id, after.seats, after.status) == ("team", 3, SubscriptionStatus.ACTIVE)
    assert after.period_start == container.clock.now()


async def test_credit_in_grace_brings_the_subscription_back_to_active(billing, provider, container) -> None:
    team = await _team(container)
    stale = await billing.checkout("own", team, "team", 3, email=None)
    upgrade = await billing.checkout("own", team, "team", 5, email=None)
    await _pay(billing, provider, upgrade["payment_id"], 60000)
    sub = await billing.subscriptions.get(team)
    container.clock.advance((sub.period_end - container.clock.now()).total_seconds() + 2 * DAY)
    await billing.run_cycle()
    assert (await billing.subscriptions.get(team)).status is SubscriptionStatus.GRACE

    assert await _pay(billing, provider, stale["payment_id"], 36000) == "credited"

    after = await billing.subscriptions.get(team)
    assert after.status is SubscriptionStatus.ACTIVE and after.grace_until is None
    assert after.period_end == container.clock.now() + timedelta(days=16)   # from now, not the lapsed end


async def test_a_stale_reference_paid_over_a_store_subscription_is_held(billing, provider, container) -> None:
    """The store owns that period: crediting it would be overwritten. Money held for a person."""
    ws = (await container.tenancy.ensure_personal("pat")).id
    stale = await billing.checkout("pat", ws, "pro", 1, email=None)
    await billing.checkout("pat", ws, "pro", 1, email=None)
    now = container.clock.now()
    await billing.subscriptions.put(Subscription(
        workspace_id=ws, plan_id="pro", seats=1, status=SubscriptionStatus.ACTIVE, provider="apple",
        period_start=now, period_end=now + timedelta(days=30), updated_at=now))

    assert await _pay(billing, provider, stale["payment_id"], 15000) == "needs_review"

    assert (await billing.payments.get(stale["payment_id"])).status is PaymentStatus.MISMATCH
    assert (await billing.subscriptions.get(ws)).period_end == now + timedelta(days=30)
    held = await container.audit.query(action="billing.needs_review")
    assert held and held[-1].detail["payment_id"] == stale["payment_id"]


async def test_the_only_reference_paid_late_is_still_applied_normally(billing, provider, container) -> None:
    """Nothing newer superseded it: an expired reference is ordinary money, applied as before."""
    ws = (await container.tenancy.ensure_personal("lou")).id
    checkout = await billing.checkout("lou", ws, "pro", 1, email=None)
    await billing.handle_notification(provider.notification(checkout["payment_id"], "expired", 15000))
    assert await _pay(billing, provider, checkout["payment_id"], 15000) == "applied"
    assert (await container.plans.entitlement(ws))[0].id == "pro"


# -- FR-001..003: cancel, the kept card, resume -------------------------------------------------


async def _pro(billing, provider, container, user="kim", card=None):
    ws = (await container.tenancy.ensure_personal(user)).id
    checkout = await billing.checkout(user, ws, "pro", 1, email=None)
    await _pay(billing, provider, checkout["payment_id"], 15000, card_token=card)
    return ws


async def _into_renewal_window(billing, container, ws, days_before=1):
    sub = await billing.subscriptions.get(ws)
    container.clock.advance((sub.period_end - container.clock.now()).total_seconds() - days_before * DAY)


async def _pending_renewal(billing, ws):
    return [p for p in await billing.payments.pending(before=None) if p.workspace_id == ws and p.purpose == "renewal"][0]


async def test_cancel_voids_a_pending_renewal_reference(billing, provider, container) -> None:
    ws = await _pro(billing, provider, container)
    await _into_renewal_window(billing, container, ws)
    await billing.run_cycle()
    renewal = await _pending_renewal(billing, ws)
    await billing.cancel("kim", ws)
    assert (await billing.payments.get(renewal.id)).status is PaymentStatus.FAILED


async def test_a_renewal_paid_after_cancel_extends_but_stays_canceled(billing, provider, container) -> None:
    """F-10: it used to set the subscription back to active, undoing the cancel."""
    ws = await _pro(billing, provider, container)
    await _into_renewal_window(billing, container, ws)
    await billing.run_cycle()
    renewal = await _pending_renewal(billing, ws)
    end = (await billing.subscriptions.get(ws)).period_end
    await billing.cancel("kim", ws)

    assert await _pay(billing, provider, renewal.id, 15000) == "credited"

    after = await billing.subscriptions.get(ws)
    assert after.status is SubscriptionStatus.CANCELED
    assert after.period_end == end + timedelta(days=28)   # a full price buys the month from Feb 1


async def test_a_card_renewal_in_flight_at_cancel_does_not_reactivate(billing, provider, container) -> None:
    """A card charge may already have moved money, so cancel cannot void it; if it lands, it is credit."""
    ws = await _pro(billing, provider, container, card="tok")
    await _into_renewal_window(billing, container, ws)
    await billing.run_cycle()
    renewal = await _pending_renewal(billing, ws)
    assert renewal.method == "CARD"
    await billing.cancel("kim", ws)
    assert (await billing.payments.get(renewal.id)).status is PaymentStatus.PENDING

    assert await _pay(billing, provider, renewal.id, 15000) == "credited"
    assert (await billing.subscriptions.get(ws)).status is SubscriptionStatus.CANCELED


async def test_cancel_keeps_the_card_until_the_period_ends(billing, provider, container) -> None:
    ws = await _pro(billing, provider, container, card="tok")
    await billing.cancel("kim", ws)
    assert (await billing.subscriptions.get(ws)).card_token == "tok"
    sub = await billing.subscriptions.get(ws)
    container.clock.advance((sub.period_end - container.clock.now()).total_seconds() + 60)
    await billing.run_cycle()
    after = await billing.subscriptions.get(ws)
    assert after.status is SubscriptionStatus.EXPIRED and after.card_token is None
    forgotten = await container.audit.query(action="billing.card_forgotten")
    assert forgotten and forgotten[-1].detail["reason"] == "canceled_expired"


async def test_resume_before_the_period_ends(billing, provider, container) -> None:
    ws = await _pro(billing, provider, container, card="tok")
    await billing.cancel("kim", ws)
    await billing.resume("kim", ws)
    after = await billing.subscriptions.get(ws)
    assert after.status is SubscriptionStatus.ACTIVE and after.card_token == "tok"
    assert await container.audit.query(action="billing.resume")
    await _into_renewal_window(billing, container, ws)
    await billing.run_cycle()
    assert [kind for kind, _ in provider.calls].count("card") == 1   # renewals charge the kept card again


async def test_resume_is_refused_after_the_period_ended(billing, provider, container) -> None:
    ws = await _pro(billing, provider, container)
    await billing.cancel("kim", ws)
    sub = await billing.subscriptions.get(ws)
    container.clock.advance((sub.period_end - container.clock.now()).total_seconds() + 60)
    with pytest.raises(ConflictError):
        await billing.resume("kim", ws)


async def test_resume_needs_a_canceled_subscription(billing, provider, container) -> None:
    ws = await _pro(billing, provider, container)
    with pytest.raises(ConflictError):
        await billing.resume("kim", ws)
    empty = (await container.tenancy.ensure_personal("nobody")).id
    with pytest.raises(ConflictError):
        await billing.resume("nobody", empty)


async def test_only_the_owner_resumes(billing, provider, container) -> None:
    team = await _team(container, owner="boss")
    checkout = await billing.checkout("boss", team, "team", 2, email=None)
    await _pay(billing, provider, checkout["payment_id"], 24000)
    await billing.cancel("boss", team)
    await container.tenancy.store.add_member(Membership(workspace_id=team, user_id="adm", role=WorkspaceRole.ADMIN,
                                                        joined_at=container.clock.now()))
    with pytest.raises(AuthorizationError):
        await billing.resume("adm", team)


# -- security review of the first commit --------------------------------------------------------


def test_a_stretched_period_does_not_make_credit_worth_more(clock) -> None:
    """An earlier credit lengthens the stored period; the next credit must not be priced over it."""
    stretched = _sub(clock, days=59)                       # Jan 1 -> Mar 1 after a 28-day credit
    assert credit_days(DEFAULT_PRICES, stretched, 60000, stretched.period_end) == 31   # March, not 59


async def test_resume_refuses_a_subscription_the_store_canceled(billing, container) -> None:
    ws = (await container.tenancy.ensure_personal("sam")).id
    now = container.clock.now()
    await billing.subscriptions.put(Subscription(
        workspace_id=ws, plan_id="pro", seats=1, status=SubscriptionStatus.CANCELED, provider="apple",
        period_start=now, period_end=now + timedelta(days=30), updated_at=now))
    with pytest.raises(ConflictError):
        await billing.resume("sam", ws)
    assert (await billing.subscriptions.get(ws)).status is SubscriptionStatus.CANCELED


async def test_refunding_a_credited_payment_is_flagged_for_review(billing, provider, container) -> None:
    """The refund leaves the credited days in place, so a person must decide; it used to pass silently."""
    team = await _team(container)
    stale = await billing.checkout("own", team, "team", 3, email=None)
    upgrade = await billing.checkout("own", team, "team", 5, email=None)
    await _pay(billing, provider, upgrade["payment_id"], 60000)
    await _pay(billing, provider, stale["payment_id"], 36000)
    end = (await billing.subscriptions.get(team)).period_end

    assert await billing.handle_notification(provider.notification(stale["payment_id"], "refunded", 36000)) == "refunded"

    after = await billing.subscriptions.get(team)
    assert after.status is SubscriptionStatus.ACTIVE and after.period_end == end   # the paid period stands
    held = await container.audit.query(action="billing.needs_review")
    assert held and held[-1].detail["payment_id"] == stale["payment_id"]


# -- SEC-001: never the sandbox by accident in production ---------------------------------------


@pytest.fixture
def env(monkeypatch):
    import os

    for key in [k for k in os.environ if k.startswith("AURA_")]:
        monkeypatch.delenv(key, raising=False)
    monkeypatch.delenv("TESTING", raising=False)
    return monkeypatch


def _problems(settings: AuraSettings) -> list[str]:
    try:
        settings.validate()
    except ConfigurationError as exc:
        return exc.details["problems"]
    return []


def _billing_on(env, environment: str, **extra) -> AuraSettings:
    env.setenv("AURA_ENVIRONMENT", environment)
    env.setenv("AURA_BILLING_ENABLED", "true")
    env.setenv("AURA_FAWRY_MERCHANT_CODE", "m")
    env.setenv("AURA_FAWRY_SECURE_KEY", "k")
    for key, value in extra.items():
        env.setenv(key, value)
    return AuraSettings.from_env()


def test_production_refuses_the_fawry_sandbox_by_default(env) -> None:
    assert any("sandbox" in p for p in _problems(_billing_on(env, "production")))


def test_production_accepts_a_real_fawry_address(env) -> None:
    settings = _billing_on(env, "production", AURA_FAWRY_BASE_URL="https://www.atfawry.com/ECommerceWeb/Fawry/")
    assert not any("sandbox" in p for p in _problems(settings))


def test_production_may_use_the_sandbox_when_told_to(env) -> None:
    settings = _billing_on(env, "production", AURA_FAWRY_ALLOW_SANDBOX="true")
    assert not any("sandbox" in p for p in _problems(settings))


def test_staging_uses_the_sandbox_freely(env) -> None:
    assert not any("sandbox" in p for p in _problems(_billing_on(env, "staging")))


def test_production_without_billing_does_not_care(env) -> None:
    env.setenv("AURA_ENVIRONMENT", "production")
    assert not any("sandbox" in p for p in _problems(AuraSettings.from_env()))
