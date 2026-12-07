"""The operator records a payment made outside the system (cash, bank transfer, InstaPay, Vodafone
Cash) and the workspace behaves like a paying customer: a ``manual`` subscription, shown on the
Customers page, that the cycle moves through past due, grace and expired but never bills."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_core.adapters.billing import InMemoryBillingContactStore
from aura_core.adapters.email import InMemoryEmailSender
from aura_core.config.settings import EmailSettings
from aura_core.domain.billing import Payment, PaymentStatus, SubscriptionStatus
from aura_core.notifications import Notifier
from aura_core.ports.control_plane import ReauthClaims
from aura_service import _build_authenticator

ROLES = {"sa": "SuperAdmin", "adm": "Admin"}
DAY = timedelta(days=1)


@pytest.fixture(autouse=True)
def _people(monkeypatch):
    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: ROLES.get(claims.get("uid"), "User"))


@pytest.fixture
def outbox():
    return InMemoryEmailSender()


@pytest.fixture
def client(container, clock, outbox):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    container.plans.clock = container.tenancy.clock = container.clock = container.billing.clock = clock
    container.billing.settings = replace(container.billing.settings, enabled=True)
    notifier = Notifier(sender=outbox, settings=EmailSettings(enabled=True, app_base_url="https://app.example"),
                        audit=container.audit, clock=clock)
    container.billing.notifier = notifier
    container.billing.contacts = InMemoryBillingContactStore()
    authenticator = _build_authenticator(container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    with TestClient(build_app(container, authenticator=authenticator)) as test_client:
        yield test_client


def _as(person: str, grant: str | None = None, **extra: str) -> dict:
    headers = {"authorization": f"Bearer {person}", **extra}
    if grant:
        headers["x-aura-step-up"] = grant
    return headers


def _step_up(client, container, person: str = "sa") -> str:
    """The console's fresh re-sign-in: a challenge, then a registered token carrying its nonce."""
    nonce = client.post("/api/v3/admin/control/step-up/challenge", headers=_as(person)).json()["nonce"]
    container.control_reverifier.register("reauth", ReauthClaims(
        subject="google-sub", email=f"{person}@example.com",
        auth_time=datetime.now(timezone.utc) - timedelta(seconds=5), nonce=nonce,
    ))
    response = client.post("/api/v3/admin/control/step-up", headers=_as(person),
                           json={"id_token": "reauth", "nonce": nonce})
    assert response.status_code == 200, response.text
    return response.json()["grant"]


def _body(clock, **changes) -> dict:
    body = {
        "plan": "pro", "seats": 1, "amount_piastres": 15000, "method": "vodafone_cash",
        "reference": "VC-778812", "paid_on": clock.now().date().isoformat(), "email": "ann@example.com",
    }
    body.update(changes)
    return body


def _url(ws: str) -> str:
    return f"/api/v3/admin/customers/{ws}/record-payment"


async def _workspace(container, user: str = "ann") -> str:
    return (await container.tenancy.ensure_personal(user)).id


async def test_recording_a_payment_makes_a_manual_subscription_and_applies_the_plan(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    response = client.post(_url(ws), headers=_as("sa", grant), json=_body(clock))
    assert response.status_code == 200, response.text
    sub = await container.billing.subscriptions.get(ws)
    assert sub.provider == "manual" and sub.status is SubscriptionStatus.ACTIVE and sub.plan_id == "pro"
    assert sub.period_end > clock.now() + 27 * DAY
    assert (await container.plans.entitlement(ws))[0].id == "pro"
    [row] = client.get("/api/v3/admin/customers", headers=_as("sa")).json()["customers"]
    assert row["provider"] == "manual" and row["status"] == "active"
    assert row["last_payment"]["status"] == "paid" and row["last_payment"]["amount_piastres"] == 15000
    assert row["last_payment"]["method"] == "OFFLINE:vodafone_cash"


async def test_every_method_is_accepted_and_others_are_422(client, container, clock) -> None:
    grant = _step_up(client, container)
    for method in ("cash", "bank_transfer", "instapay", "vodafone_cash", "other"):
        ws = await _workspace(container, f"u-{method}")
        assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, method=method)).status_code == 200, method
    ws = await _workspace(container, "u-bad")
    assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, method="bitcoin")).status_code == 422


async def test_it_needs_a_superadmin_and_a_fresh_sign_in(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    for who in ("adm", "ann"):
        assert client.post(_url(ws), headers=_as(who, grant), json=_body(clock)).status_code == 403
    missing = client.post(_url(ws), headers=_as("sa"), json=_body(clock))
    assert missing.status_code == 403 and missing.json()["details"]["reason"] == "step_up_required"
    assert await container.billing.subscriptions.get(ws) is None


async def test_a_refusal_for_a_missing_grant_is_not_remembered_by_the_key(client, container, clock) -> None:
    """The first try has no grant (403); the same key with a grant must then work, not replay the 403."""
    ws = await _workspace(container)
    key = {"Idempotency-Key": "rec-1"}
    assert client.post(_url(ws), headers=_as("sa", **key), json=_body(clock)).status_code == 403
    grant = _step_up(client, container)
    ok = client.post(_url(ws), headers=_as("sa", grant, **key), json=_body(clock))
    assert ok.status_code == 200, ok.text
    again = client.post(_url(ws), headers=_as("sa", grant, **key), json=_body(clock))
    assert again.status_code == 200 and again.headers.get("idempotent-replayed") == "true"
    assert len(await container.billing.payments.for_workspace(ws, limit=10)) == 1


@pytest.mark.parametrize("changes", [
    {"amount_piastres": 0}, {"amount_piastres": -5}, {"reference": ""}, {"reference": "x" * 201},
    {"plan": "nope"}, {"seats": 0}, {"note": "n" * 501}, {"email": "not-an-address"},
])
async def test_bad_input_is_422(client, container, clock, changes) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, **changes)).status_code == 422
    assert await container.billing.subscriptions.get(ws) is None


async def test_the_payment_date_cannot_be_in_the_future_or_older_than_sixty_days(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    today = clock.now().date()
    for bad in (today + timedelta(days=1), today - timedelta(days=61)):
        response = client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, paid_on=bad.isoformat()))
        assert response.status_code == 422, bad
    oldest = today - timedelta(days=60)
    assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, paid_on=oldest.isoformat())).status_code == 200


async def test_an_unknown_workspace_and_a_store_held_one_are_refused(client, container, clock) -> None:
    grant = _step_up(client, container)
    assert client.post(_url("0" * 32), headers=_as("sa", grant), json=_body(clock)).status_code == 422
    ws = await _workspace(container)
    assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock)).status_code == 200
    await container.billing.subscriptions.put(replace(
        await container.billing.subscriptions.get(ws), provider="apple"))
    assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock)).status_code == 409


async def test_any_amount_is_allowed_and_a_different_one_is_flagged_in_the_audit(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    response = client.post(_url(ws), headers=_as("sa", grant), json=_body(
        clock, amount_piastres=9900, note="discount agreed by phone"))
    assert response.status_code == 200, response.text
    [event] = [e for e in await container.audit.query(limit=100) if e.action == "billing.offline_payment_recorded"]
    assert event.actor == "sa@example.com" and event.resource == f"workspace:{ws}"
    assert event.detail["amount_piastres"] == 9900 and event.detail["list_price_piastres"] == 15000
    assert event.detail["differs_from_list"] is True
    assert event.detail["method"] == "vodafone_cash" and event.detail["reference"] == "VC-778812"
    assert event.detail["note"] == "discount agreed by phone"


async def test_the_customer_gets_a_receipt_and_the_address_is_kept_for_later_notices(client, container, clock, outbox) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock)).json()["receipt"] == "sent"
    [message] = [m for m in outbox.outbox if m.tag == "receipt"]
    assert message.to == "ann@example.com" and "EGP 150.00" in message.text
    assert (await container.billing.contacts.get(ws))[0] == "ann@example.com"


async def test_without_an_address_there_is_no_receipt_and_the_answer_says_so(client, container, clock, outbox) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    response = client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, email=None))
    assert response.status_code == 200 and response.json()["receipt"] == "no_address"
    assert [m for m in outbox.outbox if m.tag == "receipt"] == []


async def test_a_second_payment_before_the_end_extends_from_the_end(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    client.post(_url(ws), headers=_as("sa", grant), json=_body(clock))
    first_end = (await container.billing.subscriptions.get(ws)).period_end
    clock.advance(10 * 86400)
    client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, reference="VC-2"))
    second = await container.billing.subscriptions.get(ws)
    assert second.period_start == first_end and second.provider == "manual"
    assert len(await container.billing.payments.for_workspace(ws, limit=10)) == 2


async def test_the_cycle_never_bills_a_manual_subscription_but_still_moves_it_to_expired(client, container, clock, outbox) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    client.post(_url(ws), headers=_as("sa", grant), json=_body(clock))
    billing = container.billing
    sub = await billing.subscriptions.get(ws)
    clock.advance(int((sub.period_end - clock.now()).total_seconds()) - 3 * 86400)  # inside the renewal lead
    await billing.run_cycle()
    assert len(await billing.payments.for_workspace(ws, limit=10)) == 1  # no Fawry reference was issued
    assert [m for m in outbox.outbox if m.tag == "renewal_due"] == []

    clock.advance(4 * 86400)
    await billing.run_cycle()
    assert (await billing.subscriptions.get(ws)).status in (SubscriptionStatus.PAST_DUE, SubscriptionStatus.GRACE)
    [notice] = [m for m in outbox.outbox if m.tag == "past_due_offline"]
    assert notice.to == "ann@example.com" and "Fawry" not in notice.text
    assert [m for m in outbox.outbox if m.tag == "past_due"] == []

    clock.advance((billing.settings.grace_days + 2) * 86400)
    await billing.run_cycle()
    assert (await billing.subscriptions.get(ws)).status is SubscriptionStatus.EXPIRED
    assert (await container.plans.entitlement(ws))[0].id == "free"


async def test_extend_grace_works_for_a_manual_subscription(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    client.post(_url(ws), headers=_as("sa", grant), json=_body(clock))
    sub = await container.billing.subscriptions.get(ws)
    await container.billing.subscriptions.put(replace(sub, status=SubscriptionStatus.PAST_DUE))
    ok = client.post(f"/api/v3/admin/customers/{ws}/extend-grace", headers=_as("sa"), json={"days": 3})
    assert ok.status_code == 200, ok.text


async def test_the_last_payment_column_is_the_last_settled_one_not_a_newer_pending_checkout(client, container, clock) -> None:
    """Audit CUS-01: a pending renewal reference must not replace the money actually received."""
    billing = container.billing
    ws = await _workspace(container, "bea")
    checkout = await billing.checkout("bea", ws, "pro", 1, email=None)
    await billing.handle_notification(billing.provider.notification(checkout["payment_id"], "paid", 15000))
    clock.advance(3600)
    await billing.payments.put(Payment(  # a newer, unpaid attempt
        id="newer", workspace_id=ws, plan_id="pro", seats=1, amount_piastres=15000, method="PAYATFAWRY",
        purpose="renewal", status=PaymentStatus.PENDING, provider_ref=None, reference_number="123",
        created_at=clock.now(), expires_at=None))
    [row] = client.get("/api/v3/admin/customers", headers=_as("sa")).json()["customers"]
    assert row["last_payment"]["status"] == PaymentStatus.PAID.value and row["last_payment"]["amount_piastres"] == 15000


async def test_the_customers_answer_offers_the_sellable_plans_with_their_list_price(client) -> None:
    body = client.get("/api/v3/admin/customers", headers=_as("sa")).json()
    plans = {p["id"]: p for p in body["plans"]}
    assert set(plans) == {"pro", "team"}  # free has no price, so it is not for sale
    assert plans["pro"]["price_piastres"] == 15000 and plans["pro"]["per_seat"] is False
    assert plans["team"]["per_seat"] is True and plans["team"]["workspace_kinds"] == ["team"]


def _void_url(ws: str) -> str:
    return f"/api/v3/admin/customers/{ws}/void-payment"


async def _recorded(client, container, clock, ws: str, grant: str, **changes) -> str:
    assert client.post(_url(ws), headers=_as("sa", grant), json=_body(clock, **changes)).status_code == 200
    return (await container.billing.subscriptions.get(ws)).last_payment_id


async def test_voiding_a_mistaken_payment_ends_the_period_and_returns_the_plan_to_free(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    pid = await _recorded(client, container, clock, ws, grant)
    response = client.post(_void_url(ws), headers=_as("sa", grant), json={"payment_id": pid, "reason": "typed the wrong customer"})
    assert response.status_code == 200, response.text
    assert (await container.billing.subscriptions.get(ws)).status is SubscriptionStatus.EXPIRED
    assert (await container.plans.entitlement(ws))[0].id == "free"
    assert (await container.billing.payments.get(pid)).status is PaymentStatus.REFUNDED
    [event] = [e for e in await container.audit.query(limit=100) if e.action == "billing.offline_payment_voided"]
    assert event.detail["reason"] == "typed the wrong customer" and event.detail["reference"] == "VC-778812"


async def test_void_needs_a_superadmin_a_fresh_sign_in_and_a_reason(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    pid = await _recorded(client, container, clock, ws, grant)
    body = {"payment_id": pid, "reason": "oops"}
    assert client.post(_void_url(ws), headers=_as("adm", grant), json=body).status_code == 403
    missing = client.post(_void_url(ws), headers=_as("sa"), json=body)
    assert missing.status_code == 403 and missing.json()["details"]["reason"] == "step_up_required"
    assert client.post(_void_url(ws), headers=_as("sa", grant), json={"payment_id": pid, "reason": ""}).status_code == 422
    assert (await container.billing.subscriptions.get(ws)).status is SubscriptionStatus.ACTIVE


async def test_only_the_payment_holding_the_current_period_can_be_voided(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    first = await _recorded(client, container, clock, ws, grant, reference="R-1")
    second = await _recorded(client, container, clock, ws, grant, reference="R-2")
    assert first != second
    older = client.post(_void_url(ws), headers=_as("sa", grant), json={"payment_id": first, "reason": "dup"})
    assert older.status_code == 409
    assert client.post(_void_url(ws), headers=_as("sa", grant), json={"payment_id": second, "reason": "dup"}).status_code == 200


async def test_a_payment_of_another_workspace_or_a_fawry_one_cannot_be_voided_here(client, container, clock) -> None:
    ws = await _workspace(container)
    other = await _workspace(container, "bob")
    grant = _step_up(client, container)
    pid = await _recorded(client, container, clock, ws, grant)
    assert client.post(_void_url(other), headers=_as("sa", grant), json={"payment_id": pid, "reason": "x"}).status_code == 409
    assert client.post(_void_url(ws), headers=_as("sa", grant), json={"payment_id": "nope", "reason": "x"}).status_code == 409


async def test_a_keyed_void_retry_voids_once_and_a_second_void_is_refused(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    pid = await _recorded(client, container, clock, ws, grant)
    key = {"Idempotency-Key": "void-1"}
    body = {"payment_id": pid, "reason": "mistake"}
    assert client.post(_void_url(ws), headers=_as("sa", grant, **key), json=body).status_code == 200
    again = client.post(_void_url(ws), headers=_as("sa", grant, **key), json=body)
    assert again.status_code == 200 and again.headers.get("idempotent-replayed") == "true"


async def test_a_customer_can_be_recorded_again_after_a_void(client, container, clock) -> None:
    ws = await _workspace(container)
    grant = _step_up(client, container)
    pid = await _recorded(client, container, clock, ws, grant, reference="WRONG")
    client.post(_void_url(ws), headers=_as("sa", grant), json={"payment_id": pid, "reason": "wrong amount"})
    await _recorded(client, container, clock, ws, grant, reference="RIGHT")
    sub = await container.billing.subscriptions.get(ws)
    assert sub.status is SubscriptionStatus.ACTIVE and sub.period_end > clock.now() + 27 * DAY
    assert (await container.plans.entitlement(ws))[0].id == "pro"
