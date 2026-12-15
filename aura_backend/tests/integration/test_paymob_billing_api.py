"""Billing over HTTP with Paymob as the provider: checkout answers a link, and Paymob's callback
route verifies the HMAC in its ``hmac`` query parameter."""

from __future__ import annotations

from dataclasses import replace

import pytest

import services.jwt_auth as jwt_auth
import services.rbac as rbac
from aura_service import _build_authenticator
from tests.paymob_fake import CHECKOUT, FakePaymob

NOTIFY = "/api/v3/billing/paymob/notify"


@pytest.fixture(autouse=True)
def _people(monkeypatch):
    async def verify(request, credentials):
        person = credentials.credentials
        return {"uid": person, "email": f"{person}@example.com", "email_verified": True}

    monkeypatch.setattr(jwt_auth, "verify_access_token", verify)
    monkeypatch.setattr(rbac, "get_user_role", lambda claims: "User")


@pytest.fixture
def paymob() -> FakePaymob:
    return FakePaymob()


@pytest.fixture
def enabled(container, paymob):
    container.billing.settings = replace(container.billing.settings, enabled=True, payment_provider="paymob")
    container.billing.provider = paymob.provider(clock=container.billing.clock)
    return container.billing


@pytest.fixture
def client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import build_app

    authenticator = _build_authenticator(container.settings, service_keys=container.service_keys, tenancy=container.tenancy)
    with TestClient(build_app(container, authenticator=authenticator)) as test_client:
        yield test_client


def _as(person: str) -> dict:
    return {"authorization": f"Bearer {person}"}


def _checkout(client, person="ann") -> tuple[str, dict]:
    ws = next(w["id"] for w in client.get("/api/v3/workspaces", headers=_as(person)).json()["workspaces"]
              if w["kind"] == "personal")
    answer = client.post(f"/api/v3/workspaces/{ws}/billing/checkout", headers=_as(person), json={"plan": "pro", "seats": 1})
    assert answer.status_code == 201, answer.text
    return ws, answer.json()


def test_checkout_then_signed_callback_makes_the_plan_pro(client, enabled, paymob) -> None:
    ws, checkout = _checkout(client)
    assert checkout["provider"] == "paymob" and checkout["checkout_url"].startswith(CHECKOUT)
    assert checkout["reference_number"] is None
    body, signature = paymob.callback(paymob.pay(checkout["payment_id"]))
    answer = client.post(NOTIFY, params={"hmac": signature}, content=body)
    assert answer.status_code == 200 and answer.json()["result"] == "applied"
    assert client.post(NOTIFY, params={"hmac": signature}, content=body).json()["result"] == "duplicate"
    status = client.get(f"/api/v3/workspaces/{ws}/billing", headers=_as("ann")).json()
    assert status["subscription"]["status"] == "active" and status["subscription"]["provider"] == "paymob"


def test_bad_callbacks_are_refused_without_a_state_change(client, enabled, paymob) -> None:
    ws, checkout = _checkout(client)
    body, signature = paymob.callback(paymob.pay(checkout["payment_id"]))
    assert client.post(NOTIFY, content=body).status_code == 403                       # unsigned
    assert client.post(NOTIFY, params={"hmac": "0" * 128}, content=body).status_code == 403
    assert client.post(NOTIFY, params={"hmac": signature}, content=b"not json").status_code == 400
    assert client.post(NOTIFY, params={"hmac": signature}, content=b"x" * 20000).status_code == 413
    assert client.get(f"/api/v3/workspaces/{ws}/billing", headers=_as("ann")).json()["subscription"] is None


def test_paymob_unreachable_answers_503_so_the_callback_comes_again(client, enabled, paymob) -> None:
    _ws, checkout = _checkout(client)
    body, signature = paymob.callback(paymob.pay(checkout["payment_id"]))
    paymob.down = True
    assert client.post(NOTIFY, params={"hmac": signature}, content=body).status_code == 503
    paymob.down = False
    assert client.post(NOTIFY, params={"hmac": signature}, content=body).json()["result"] == "applied"


def test_only_the_configured_providers_route_is_served(client, container, enabled) -> None:
    assert client.post("/api/v3/billing/fawry/notify", content=b"{}").status_code == 404


def test_the_paymob_route_is_404_while_fawry_is_the_provider(client, container) -> None:
    container.billing.settings = replace(container.billing.settings, enabled=True)
    assert client.post(NOTIFY, params={"hmac": "x"}, content=b"{}").status_code == 404


def test_the_paymob_route_is_503_while_billing_is_off(client, container) -> None:
    assert client.post(NOTIFY, params={"hmac": "x"}, content=b"{}").status_code == 503
