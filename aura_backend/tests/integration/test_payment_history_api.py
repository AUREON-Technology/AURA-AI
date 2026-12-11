"""WP-11 (FR-052) and WP-12 (F-21): an operator reads one workspace's payment history and the
payments held for a person; every SuperAdmin customer route respects the billing kill switch; the
store-token check sees every payment that can still be paid, not the newest ten."""

from __future__ import annotations

from dataclasses import replace
from datetime import timedelta

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_core.domain.billing import Payment, PaymentStatus
from aura_service import _build_authenticator

ROLES = {"sa": "SuperAdmin", "adm": "Admin"}


@pytest.fixture(autouse=True)
def _people(monkeypatch):
    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: ROLES.get(claims.get("uid"), "User"))


@pytest.fixture
def client(container, clock):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    container.plans.clock = container.tenancy.clock = container.clock = container.billing.clock = clock
    container.store_billing.clock = clock
    container.billing.settings = replace(container.billing.settings, enabled=True)
    authenticator = _build_authenticator(container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    with TestClient(build_app(container, authenticator=authenticator)) as test_client:
        yield test_client


def _as(person: str) -> dict:
    return {"authorization": f"Bearer {person}"}


async def _workspace(container, user: str) -> str:
    return (await container.tenancy.ensure_personal(user)).id


async def _paid(container, clock, user: str) -> tuple[str, str]:
    billing = container.billing
    ws = await _workspace(container, user)
    checkout = await billing.checkout(user, ws, "pro", 1, email=None)
    await billing.handle_notification(billing.provider.notification(checkout["payment_id"], "paid", checkout["amount_piastres"]))
    clock.advance(60)
    return ws, checkout["payment_id"]


# -- one workspace's history ------------------------------------------------------------------


async def test_history_lists_every_payment_newest_first_with_its_pricing(client, container, clock) -> None:
    ws = await _workspace(container, "ann")
    first = (await container.billing.checkout("ann", ws, "pro", 1, email=None))["payment_id"]
    clock.advance(1)
    ws, second = await _paid(container, clock, "ann")  # a newer checkout voids the first reference
    body = client.get(f"/api/v3/admin/customers/{ws}/payments", headers=_as("sa"))
    assert body.status_code == 200, body.text
    body = body.json()
    assert body["workspace_id"] == ws and body["next"] is None
    assert [p["id"] for p in body["payments"]] == [second, first]
    paid, voided = body["payments"]
    assert voided["status"] == "failed" and voided["expires_at"] and voided["paid_at"] is None
    assert paid["status"] == "paid" and paid["paid_at"] and paid["held"] is False
    assert paid["purpose"] == "initial" and paid["plan"] == "pro" and paid["seats"] == 1
    assert paid["amount_piastres"] > 0 and paid["method"] and paid["reference"]
    # WP-17 snapshot: how the amount was made travels with the payment.
    assert paid["pricing"] is not None and paid["pricing"]["gross_piastres"] == paid["amount_piastres"]


async def test_history_pages_back_by_payment_id_and_refuses_another_workspaces_cursor(client, container, clock) -> None:
    ws = await _workspace(container, "ann")
    ids = []
    for _ in range(5):
        ids.append((await container.billing.checkout("ann", ws, "pro", 1, email=None))["payment_id"])
        clock.advance(1)
    first = client.get(f"/api/v3/admin/customers/{ws}/payments?limit=2", headers=_as("sa")).json()
    assert [p["id"] for p in first["payments"]] == [ids[4], ids[3]]
    second = client.get(f"/api/v3/admin/customers/{ws}/payments?limit=2&before={first['next']}", headers=_as("sa")).json()
    third = client.get(f"/api/v3/admin/customers/{ws}/payments?limit=2&before={second['next']}", headers=_as("sa")).json()
    assert [p["id"] for p in second["payments"]] == [ids[2], ids[1]]
    assert [p["id"] for p in third["payments"]] == [ids[0]] and third["next"] is None

    _other, other_payment = await _paid(container, clock, "bob")
    refused = client.get(f"/api/v3/admin/customers/{ws}/payments?before={other_payment}", headers=_as("sa"))
    assert refused.status_code == 422
    assert client.get(f"/api/v3/admin/customers/{ws}/payments?before=nope", headers=_as("sa")).status_code == 422


async def test_history_of_a_workspace_without_payments_is_empty(client, container) -> None:
    ws = await _workspace(container, "cat")
    body = client.get(f"/api/v3/admin/customers/{ws}/payments", headers=_as("sa")).json()
    assert body["workspace_id"] == ws and body["payments"] == [] and body["next"] is None


# -- held for a person ------------------------------------------------------------------------


async def test_held_lists_a_mismatch_and_a_late_payment_credited_newest_first(client, container, clock) -> None:
    billing = container.billing
    # A payment of the wrong amount is held as ``mismatch``.
    short_ws = await _workspace(container, "ann")
    short = await billing.checkout("ann", short_ws, "pro", 1, email=None)
    assert await billing.handle_notification(billing.provider.notification(short["payment_id"], "paid", 100)) == "mismatch"
    clock.advance(60)
    # A checkout voided by a newer one, paid after the newer one: extra days, not a rollback.
    late_ws = await _workspace(container, "bob")
    old = await billing.checkout("bob", late_ws, "pro", 1, email=None)
    clock.advance(1)
    new = await billing.checkout("bob", late_ws, "pro", 1, email=None)
    await billing.handle_notification(billing.provider.notification(new["payment_id"], "paid", new["amount_piastres"]))
    clock.advance(60)
    result = await billing.handle_notification(billing.provider.notification(old["payment_id"], "paid", old["amount_piastres"]))
    assert result == "credited"

    body = client.get("/api/v3/admin/billing/held", headers=_as("sa"))
    assert body.status_code == 200, body.text
    held = body.json()["held"]
    assert [(h["kind"], h["workspace_id"], h["payment_id"]) for h in held] == [
        ("credited", late_ws, old["payment_id"]),
        ("mismatch", short_ws, short["payment_id"]),
    ]
    credited, mismatch = held
    assert credited["detail"]["days"] > 0 and credited["payment"]["status"] == "paid"
    assert mismatch["detail"] == {"expected": short["amount_piastres"], "paid": 100}
    assert mismatch["payment"]["held"] is True and mismatch["payment"]["status"] == "mismatch"
    assert body.json()["next"] is None

    # The same payment shows as held in its workspace's history.
    history = client.get(f"/api/v3/admin/customers/{short_ws}/payments", headers=_as("sa")).json()
    assert history["payments"][0]["held"] is True


async def test_held_pages_back_by_time(client, container, clock) -> None:
    billing = container.billing
    paid = []
    for person in ("p1", "p2", "p3"):
        ws = await _workspace(container, person)
        checkout = await billing.checkout(person, ws, "pro", 1, email=None)
        await billing.handle_notification(billing.provider.notification(checkout["payment_id"], "paid", 1))
        paid.append(checkout["payment_id"])
        clock.advance(10)
    first = client.get("/api/v3/admin/billing/held?limit=2", headers=_as("sa")).json()
    assert [h["payment_id"] for h in first["held"]] == [paid[2], paid[1]] and first["next"]
    rest = client.get("/api/v3/admin/billing/held", headers=_as("sa"), params={"limit": 2, "before": first["next"]}).json()
    assert [h["payment_id"] for h in rest["held"]] == [paid[0]] and rest["next"] is None


async def test_held_survives_a_payment_whose_workspace_was_erased(client, container) -> None:
    """``billing.needs_review`` for an erased workspace names no workspace: shown, not a 500."""
    billing = container.billing
    ws = await _workspace(container, "gone")
    checkout = await billing.checkout("gone", ws, "pro", 1, email=None)
    payment = await billing.payments.get(checkout["payment_id"])
    await billing.payments.put(replace(payment, workspace_id=None))
    note = billing.provider.notification(payment.id, "paid", payment.amount_piastres)
    assert await billing.handle_notification(note) == "needs_review"
    [row] = client.get("/api/v3/admin/billing/held", headers=_as("sa")).json()["held"]
    assert row["kind"] == "needs_review" and row["workspace_id"] is None and row["detail"] == {"reason": "workspace erased"}


async def test_only_a_super_admin_reads_payments(client, container) -> None:
    ws = await _workspace(container, "ann")
    for who in ("adm", "ann"):
        assert client.get(f"/api/v3/admin/customers/{ws}/payments", headers=_as(who)).status_code == 403
        assert client.get("/api/v3/admin/billing/held", headers=_as(who)).status_code == 403


# -- WP-12: the kill switch -------------------------------------------------------------------


async def test_every_super_admin_customer_route_is_503_while_billing_is_off(client, container) -> None:
    ws = await _workspace(container, "ann")
    container.billing.settings = replace(container.billing.settings, enabled=False)
    reads = ["/api/v3/admin/customers", f"/api/v3/admin/customers/{ws}/payments", "/api/v3/admin/billing/held"]
    for path in reads:
        answer = client.get(path, headers=_as("sa"))
        assert answer.status_code == 503 and answer.json()["error"] == "billing_unavailable", path
        assert client.get(path, headers=_as("adm")).status_code == 403, path  # never a hint to a non-SuperAdmin
    grace = client.post(f"/api/v3/admin/customers/{ws}/extend-grace", headers=_as("sa"), json={"days": 3})
    assert grace.status_code == 503
    assert client.post(f"/api/v3/admin/customers/{ws}/extend-grace", headers=_as("adm"), json={"days": 3}).status_code == 403
    assert client.post("/api/v3/admin/billing/run-cycle", headers=_as("sa")).status_code == 503


# -- WP-12: the store-token check -------------------------------------------------------------


async def test_store_token_sees_a_payable_reference_behind_ten_newer_ones(client, container, clock) -> None:
    billing = container.billing
    ws = await _workspace(container, "ann")
    now = clock.now()
    waiting = Payment(id="pay-old-but-payable", workspace_id=ws, plan_id="pro", seats=1, amount_piastres=17100,
                      method="PAYATFAWRY", purpose="initial", status=PaymentStatus.PENDING, provider_ref=None,
                      reference_number="9001", created_at=now - timedelta(hours=2), expires_at=now + timedelta(days=1))
    await billing.payments.put(waiting)
    for n in range(12):  # newer, all expired: the old check read only these
        await billing.payments.put(replace(waiting, id=f"pay-expired-{n:02}", status=PaymentStatus.EXPIRED,
                                           created_at=now - timedelta(minutes=60 - n), expires_at=now - timedelta(minutes=1)))
    answer = client.post(f"/api/v3/workspaces/{ws}/billing/store-token", headers=_as("ann"))
    assert answer.status_code == 409, answer.text

    await billing.payments.mark(waiting.id, PaymentStatus.EXPIRED, provider_ref=None, paid_at=None)
    assert client.post(f"/api/v3/workspaces/{ws}/billing/store-token", headers=_as("ann")).status_code == 201

