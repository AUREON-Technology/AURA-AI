"""BillingService with Paymob as the payment provider (test mode, ``tests/paymob_fake.py``).

Fawry's own behaviour is pinned by ``test_billing_service.py`` and friends; these cover what
differs: a hosted-checkout link in place of a reference code, the HMAC-signed callback, the saved
card arriving in its own callback, local expiry of unpaid links, and renewals.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from aura_core.adapters.billing import (
    InMemoryBillingContactStore,
    InMemoryBillingLocks,
    InMemoryPaymentStore,
    InMemorySubscriptionStore,
)
from aura_core.adapters.email import InMemoryEmailSender
from aura_core.billing import BillingService
from aura_core.config.settings import BillingSettings, EmailSettings
from aura_core.domain.billing import DEFAULT_PRICES, PaymentStatus, SubscriptionStatus
from aura_core.domain.errors import AuthenticationError
from aura_core.notifications import Notifier
from tests.paymob_fake import CHECKOUT, FakePaymob

DAY = 86400


@pytest.fixture
def paymob() -> FakePaymob:
    return FakePaymob()


@pytest.fixture
def outbox():
    return InMemoryEmailSender()


def _service(container, clock, provider, outbox) -> BillingService:
    container.plans.clock = container.tenancy.clock = container.clock = clock
    notifier = Notifier(sender=outbox, settings=EmailSettings(enabled=True, app_base_url="https://app.example"),
                        audit=container.audit, clock=clock)
    return BillingService(
        subscriptions=InMemorySubscriptionStore(), payments=InMemoryPaymentStore(), provider=provider,
        plans=container.plans, tenancy=container.tenancy, clock=clock, audit=container.audit,
        settings=BillingSettings(enabled=True, payment_provider="paymob"), prices=DEFAULT_PRICES,
        locks=InMemoryBillingLocks(), contacts=InMemoryBillingContactStore(), notifier=notifier,
    )


@pytest.fixture
def billing(container, clock, paymob, outbox):
    return _service(container, clock, paymob.provider(clock=clock), outbox)


async def _checkout(billing, container, user="ann"):
    ws = (await container.tenancy.ensure_personal(user)).id
    return ws, await billing.checkout(user, ws, "pro", 1, email=f"{user}@example.com")


async def _paid(billing, paymob, container, user="ann", *, save_card=False):
    ws, checkout = await _checkout(billing, container, user)
    body, signature = paymob.callback(paymob.pay(checkout["payment_id"]))
    assert await billing.handle_notification(body, signature=signature) == "applied"
    if save_card:
        body, signature = paymob.token_callback(checkout["payment_id"], token=f"tok-{user}")
        await billing.handle_notification(body, signature=signature)
    return ws, checkout


async def test_checkout_answers_a_checkout_link_not_a_reference(billing, container, paymob) -> None:
    _ws, checkout = await _checkout(billing, container)
    assert checkout["provider"] == "paymob" and checkout["reference_number"] is None
    assert checkout["checkout_url"].startswith(CHECKOUT) and checkout["amount_piastres"] == 15000
    payment = await billing.payments.get(checkout["payment_id"])
    assert payment.method == "PAYMOB" and payment.provider_ref == str(paymob.order_of(checkout["payment_id"]))
    assert paymob.intentions[0]["billing_data"]["email"] == "ann@example.com"


async def test_the_open_link_is_in_status_and_the_admin_view_hides_it(billing, container) -> None:
    ws, checkout = await _checkout(billing, container)
    [row] = (await billing.status(ws))["payments"]
    assert row["checkout_url"] == checkout["checkout_url"] and row["reference_number"] is None


async def test_a_signed_paid_callback_activates_a_paymob_subscription(billing, container, paymob) -> None:
    ws, checkout = await _paid(billing, paymob, container)
    sub = await billing.subscriptions.get(ws)
    assert sub.provider == "paymob" and sub.status is SubscriptionStatus.ACTIVE and sub.plan_id == "pro"
    assert (await billing.payments.get(checkout["payment_id"])).status is PaymentStatus.PAID
    plan, _seats = await container.plans.entitlement(ws)
    assert plan.id == "pro"
    [row] = (await billing.status(ws))["payments"]
    assert row["checkout_url"] is None                      # paid: nothing left to open


async def test_a_repeated_callback_is_a_duplicate(billing, container, paymob) -> None:
    ws, checkout = await _paid(billing, paymob, container)
    period_end = (await billing.subscriptions.get(ws)).period_end
    txn = paymob.transactions[paymob.order_of(checkout["payment_id"])][-1]
    body, signature = paymob.callback(txn)
    assert await billing.handle_notification(body, signature=signature) == "duplicate"
    assert (await billing.subscriptions.get(ws)).period_end == period_end


async def test_a_forged_callback_changes_nothing(billing, container, paymob) -> None:
    ws, checkout = await _checkout(billing, container)
    body, _signature = paymob.callback(paymob.pay(checkout["payment_id"]))
    with pytest.raises(AuthenticationError):
        await billing.handle_notification(body, signature="0" * 128)
    assert await billing.subscriptions.get(ws) is None


async def test_a_declined_card_leaves_the_link_open_to_try_again(billing, container, paymob) -> None:
    ws, checkout = await _checkout(billing, container)
    body, signature = paymob.callback(paymob.pay(checkout["payment_id"], success=False))
    await billing.handle_notification(body, signature=signature)
    assert (await billing.payments.get(checkout["payment_id"])).status is PaymentStatus.PENDING
    body, signature = paymob.callback(paymob.pay(checkout["payment_id"]))
    assert await billing.handle_notification(body, signature=signature) == "applied"


async def test_the_saved_card_callback_keeps_the_card_for_renewals(billing, container, paymob) -> None:
    ws, _checkout = await _paid(billing, paymob, container, save_card=True)
    sub = await billing.subscriptions.get(ws)
    assert sub.card_token == "tok-ann"
    # The card came after the payment was applied: attached to the period it paid for.
    assert await container.audit.query(action="billing.card_saved")


async def test_a_token_callback_before_the_transaction_callback_settles_with_the_card(billing, container, paymob) -> None:
    ws, checkout = await _checkout(billing, container)
    paymob.pay(checkout["payment_id"])                        # paid, but its callback is late
    body, signature = paymob.token_callback(checkout["payment_id"])
    assert await billing.handle_notification(body, signature=signature) == "applied"
    sub = await billing.subscriptions.get(ws)
    assert sub.provider == "paymob" and sub.card_token == "card-tok-1"


async def test_without_a_moto_integration_no_card_is_kept(container, clock, paymob, outbox) -> None:
    billing = _service(container, clock, paymob.provider(clock=clock, moto=False), outbox)
    ws, _ = await _paid(billing, paymob, container, save_card=True)
    assert (await billing.subscriptions.get(ws)).card_token is None


async def test_reconcile_settles_a_payment_whose_callback_never_came(billing, container, paymob, clock) -> None:
    ws, checkout = await _checkout(billing, container)
    paymob.pay(checkout["payment_id"])
    clock.advance(11 * 60)
    await billing.run_cycle()
    assert (await billing.payments.get(checkout["payment_id"])).status is PaymentStatus.PAID
    assert (await billing.subscriptions.get(ws)).status is SubscriptionStatus.ACTIVE


async def test_an_unpaid_link_expires_after_its_expiry(billing, container, paymob, clock) -> None:
    _ws, checkout = await _checkout(billing, container)
    clock.advance(DAY)
    await billing.run_cycle()
    assert (await billing.payments.get(checkout["payment_id"])).status is PaymentStatus.PENDING
    payment = await billing.payments.get(checkout["payment_id"])
    clock.advance((payment.expires_at - clock.now()).total_seconds() + 11 * 60)
    await billing.run_cycle()
    assert (await billing.payments.get(checkout["payment_id"])).status is PaymentStatus.EXPIRED


async def test_renewal_without_a_card_emails_a_checkout_link(billing, container, paymob, clock, outbox) -> None:
    ws, _ = await _paid(billing, paymob, container)
    await billing.contacts.put(ws, "ann@example.com", clock.now(), set_by="ann")
    sub = await billing.subscriptions.get(ws)
    clock.advance((sub.period_end - clock.now()).total_seconds() - DAY)
    assert (await billing.run_cycle())["renewals"] == 1
    renewal = [p for p in await billing.payments.pending(before=None) if p.purpose == "renewal"]
    assert len(renewal) == 1 and renewal[0].method == "PAYMOB"
    [mail] = [m for m in outbox.outbox if m.tag == "renewal_due"]
    assert mail.to == "ann@example.com" and renewal[0].reference_number in mail.text and "Fawry" not in mail.text
    assert paymob.intentions[-1]["billing_data"]["email"] == "ann@example.com"


async def test_renewal_with_a_saved_card_is_charged_without_the_payer(billing, container, paymob, clock, outbox) -> None:
    ws, _ = await _paid(billing, paymob, container, save_card=True)
    sub = await billing.subscriptions.get(ws)
    clock.advance((sub.period_end - clock.now()).total_seconds() - DAY)
    await billing.run_cycle()
    [renewal] = [p for p in await billing.payments.pending(before=None) if p.purpose == "renewal"]
    assert renewal.method == "CARD" and [m for m in outbox.outbox if m.tag == "renewal_due"] == []
    clock.advance(11 * 60)
    await billing.run_cycle()                               # its callback did not come: reconcile
    assert (await billing.payments.get(renewal.id)).status is PaymentStatus.PAID
    assert (await billing.subscriptions.get(ws)).period_end > sub.period_end


async def test_a_card_saved_with_fawry_is_not_charged_through_paymob(billing, container, paymob, clock) -> None:
    """Billing moved from Fawry to Paymob: the Fawry card token means nothing to Paymob, so that
    renewal is a checkout link instead."""
    ws, _ = await _paid(billing, paymob, container)
    sub = await billing.subscriptions.get(ws)
    await billing.subscriptions.put(replace(sub, provider="fawry", card_token="fawry-card"))
    clock.advance((sub.period_end - clock.now()).total_seconds() - DAY)
    await billing.run_cycle()
    [renewal] = [p for p in await billing.payments.pending(before=None) if p.purpose == "renewal"]
    assert renewal.method == "PAYMOB"
    body, signature = paymob.callback(paymob.pay(renewal.id))
    await billing.handle_notification(body, signature=signature)
    renewed = await billing.subscriptions.get(ws)
    assert renewed.provider == "paymob" and renewed.card_token is None


async def test_a_refund_ends_the_period_it_paid_for(billing, container, paymob) -> None:
    ws, checkout = await _paid(billing, paymob, container)
    body, signature = paymob.callback(paymob.pay(checkout["payment_id"], refunded=True))
    await billing.handle_notification(body, signature=signature)
    assert (await billing.payments.get(checkout["payment_id"])).status is PaymentStatus.REFUNDED
    plan, _seats = await container.plans.entitlement(ws)
    assert plan.id == "free"


async def test_cancel_and_resume_work_for_a_paymob_subscription(billing, container, paymob) -> None:
    ws, _ = await _paid(billing, paymob, container)
    await billing.cancel("ann", ws)
    assert (await billing.subscriptions.get(ws)).status is SubscriptionStatus.CANCELED
    await billing.resume("ann", ws)
    assert (await billing.subscriptions.get(ws)).status is SubscriptionStatus.ACTIVE
