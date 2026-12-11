"""WP-17: prices, VAT and discounts edited by a SuperAdmin (owner decisions D-BILL-18..25)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from aura_core.adapters.billing import FakePaymentProvider, InMemoryBillingLocks, InMemoryPaymentStore, InMemorySubscriptionStore
from aura_core.adapters.pricing import InMemoryPricingStore
from aura_core.billing import BillingService
from aura_core.billing.pricing import PricingService
from aura_core.config.settings import BillingSettings
from aura_core.domain.billing import DEFAULT_PRICES
from aura_core.domain.errors import ConflictError, NotFoundError, ValidationError
from aura_core.domain.pricing import Sale, WorkspaceDiscount, best_discount, gross_of, quote

DAY = timedelta(days=1)


# -- domain arithmetic ---------------------------------------------------------------------------


def test_gross_rounds_half_up_to_the_piastre() -> None:
    assert gross_of(15000, 1400) == 17100
    assert gross_of(13300, 1400) == 15162       # 151.62 EGP (D-BILL-23)
    assert gross_of(1, 5000) == 2               # 1.5 rounds up
    assert gross_of(15000, 0) == 15000


def test_quote_discounts_the_net_then_adds_vat() -> None:
    q = quote(plan_id="team", seats=3, unit_net=12000, vat_rate_bp=1400, discount_percent=25, discount_source="workspace")
    assert (q.list_net, q.net, q.vat, q.gross) == (36000, 27000, 3780, 30780)
    assert q.net + q.vat == q.gross


def test_the_larger_discount_wins_and_they_never_stack(clock) -> None:
    now = clock.now()
    sale = Sale(id="s1", plan_id=None, percent=30, starts_at=now - DAY, ends_at=now + DAY, created_at=now, created_by="sa")
    deal = WorkspaceDiscount(workspace_id="w", percent=20, set_at=now, set_by="sa")
    assert best_discount("pro", now, [sale], deal) == (30, "sale:s1")
    assert best_discount("pro", now, [sale], WorkspaceDiscount("w", 40, now, "sa")) == (40, "workspace")
    assert best_discount("pro", now + 2 * DAY, [sale], deal) == (20, "workspace")     # the sale ended
    assert best_discount("pro", now, [], None) == (0, "")


# -- the service ---------------------------------------------------------------------------------


@pytest.fixture
def pricing(container, clock):
    return PricingService(store=InMemoryPricingStore(), clock=clock, audit=container.audit, fallback_prices=DEFAULT_PRICES)


async def test_the_setting_is_the_net_fallback_and_vat_starts_at_zero(pricing) -> None:
    q = await pricing.quote("pro", 1, workspace_id=None, existing=False)
    assert (q.net, q.vat_rate_bp, q.gross) == (15000, 0, 15000)


async def test_new_checkouts_pay_an_increase_at_once_existing_after_thirty_days(pricing, clock) -> None:
    await pricing.set_vat("sa", 1400)
    version = await pricing.set_price("sa", "pro", 20000)
    assert version.existing_from == clock.now() + timedelta(days=30)
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=False)).net == 20000
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=True)).net == 15000
    clock.advance(30 * 86400)
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=True)).net == 20000


async def test_a_decrease_reaches_existing_subscribers_at_once(pricing) -> None:
    version = await pricing.set_price("sa", "pro", 10000)
    assert version.existing_from == version.created_at
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=True)).net == 10000


async def test_a_vat_increase_waits_for_existing_subscribers_too(pricing, clock) -> None:
    first = await pricing.set_vat("sa", 1400)          # up from 0: existing subscribers get notice too
    assert first.existing_from == first.created_at + timedelta(days=30)
    clock.advance(31 * 86400)
    await pricing.set_vat("sa", 1500)
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=True)).vat_rate_bp == 1400
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=False)).vat_rate_bp == 1500


async def test_sales_and_discounts_are_bounded_and_audited(pricing, container, clock) -> None:
    now = clock.now()
    with pytest.raises(ValidationError):
        await pricing.create_sale("sa", None, 91, now, now + DAY)
    with pytest.raises(ValidationError):
        await pricing.set_discount("sa", "w", 0)
    with pytest.raises(ValidationError):
        await pricing.create_sale("sa", None, 10, now + DAY, now)
    with pytest.raises(ValidationError):
        await pricing.set_price("sa", "free", 100)      # Free has no price to set
    await pricing.set_price("sa", "pro", 16000)
    sale = await pricing.create_sale("sa", "pro", 25, now, now + DAY)
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=False)).discount_source == f"sale:{sale.id}"
    await pricing.cancel_sale("sa", sale.id)
    with pytest.raises(ConflictError):
        await pricing.cancel_sale("sa", sale.id)
    assert (await pricing.quote("pro", 1, workspace_id=None, existing=False)).discount_percent == 0
    with pytest.raises(NotFoundError):
        await pricing.clear_discount("sa", "nobody")
    for action in ("pricing.sale_created", "pricing.sale_canceled", "pricing.plan_set"):
        assert await container.audit.query(action=action), action


# -- billing charges what pricing says -----------------------------------------------------------


@pytest.fixture
def billing(container, clock, pricing):
    container.plans.clock = clock
    container.tenancy.clock = clock
    container.clock = clock
    return BillingService(
        subscriptions=InMemorySubscriptionStore(), payments=InMemoryPaymentStore(), provider=FakePaymentProvider(),
        plans=container.plans, tenancy=container.tenancy, clock=clock, audit=container.audit,
        settings=BillingSettings(enabled=True), prices=DEFAULT_PRICES, locks=InMemoryBillingLocks(), pricing=pricing,
    )


async def _paid_pro(billing, container, user):
    ws = (await container.tenancy.ensure_personal(user)).id
    checkout = await billing.checkout(user, ws, "pro", 1, email=None)
    await billing.handle_notification(billing.provider.notification(checkout["payment_id"], "paid", checkout["amount_piastres"]))
    return ws


async def test_checkout_charges_net_less_discount_plus_vat_and_keeps_the_snapshot(billing, pricing, container) -> None:
    await pricing.set_vat("sa", 1400)
    team = (await container.tenancy.create_team("own", "T")).id
    await pricing.set_discount("sa", team, 10)
    checkout = await billing.checkout("own", team, "team", 2, email=None)
    # 2 x 12000 = 24000 net, less 10% = 21600, plus 14% VAT = 24624.
    assert checkout["amount_piastres"] == 24624
    snap = (await billing.payments.get(checkout["payment_id"])).pricing
    assert (snap["net_piastres"], snap["vat_piastres"], snap["discount_source"]) == (21600, 3024, "workspace")
    assert checkout["pricing"]["gross_piastres"] == 24624


async def test_a_running_sale_applies_to_renewals_too(billing, pricing, container, clock) -> None:
    ws = await _paid_pro(billing, container, "ann")
    sub = await billing.subscriptions.get(ws)
    clock.advance((sub.period_end - clock.now()).total_seconds() - 86400)
    now = clock.now()
    await pricing.create_sale("sa", "pro", 20, now - DAY, now + 5 * DAY)
    await billing.run_cycle()
    renewal = [p for p in await billing.payments.pending(before=None) if p.purpose == "renewal"][0]
    assert renewal.amount_piastres == 12000 and renewal.pricing["discount_source"].startswith("sale:")


async def test_renewals_keep_the_old_price_inside_the_notice(billing, pricing, container, clock) -> None:
    ws = await _paid_pro(billing, container, "bo")
    await pricing.set_price("sa", "pro", 20000)
    sub = await billing.subscriptions.get(ws)
    clock.advance((sub.period_end - clock.now()).total_seconds() - 2 * 86400)   # 29 days on: inside the notice
    await billing.run_cycle()
    renewal = [p for p in await billing.payments.pending(before=None) if p.purpose == "renewal"][0]
    assert renewal.amount_piastres == 15000


async def test_existing_subscribers_are_told_of_an_increase(billing, pricing, container) -> None:
    await _paid_pro(billing, container, "cy")
    version = await pricing.set_price("sa", "pro", 20000)
    assert await billing.notify_price_change("pro", version.existing_from) == 1
    assert await billing.notify_price_change("team", version.existing_from) == 0
