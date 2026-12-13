"""A stand-in for Paymob's test-mode API, served through ``httpx.MockTransport``.

It keeps orders and transactions the way Paymob does (an intention makes an order whose
``merchant_order_id`` is our ``special_reference``; a payment makes a transaction on that order),
answers the transaction inquiry from them, and signs callbacks with the documented HMAC field
order -- computed here from the field list, independently of the adapter, so a change to the order
or the formatting in the adapter fails the tests.

No key here is a real Paymob key: they only have Paymob's test-key *shape* (``_test_``).
"""

from __future__ import annotations

import hashlib
import hmac
import itertools
import json
from typing import Any

import httpx

from aura_core.adapters.paymob import PaymobPaymentProvider

BASE = "https://accept.paymob.com/"
CHECKOUT = "https://accept.paymob.com/unifiedcheckout/"
SECRET_KEY = "egy_sk_test_not-a-real-key"
PUBLIC_KEY = "egy_pk_test_not-a-real-key"
API_KEY = "not-a-real-api-key"
HMAC_SECRET = "not-a-real-hmac-secret"
CARD_INTEGRATION, WALLET_INTEGRATION, MOTO_INTEGRATION = 4000001, 4000002, 4000003

# Paymob's documented HMAC field order, written out here rather than imported from the adapter.
_TXN_FIELDS = (
    "amount_cents", "created_at", "currency", "error_occured", "has_parent_transaction", "id",
    "integration_id", "is_3d_secure", "is_auth", "is_capture", "is_refunded", "is_standalone_payment",
    "is_voided", "order.id", "owner", "pending", "source_data.pan", "source_data.sub_type",
    "source_data.type", "success",
)
_TOKEN_FIELDS = ("card_subtype", "created_at", "email", "id", "masked_pan", "merchant_id", "order_id", "token")


def _get(obj: dict, path: str) -> Any:
    for part in path.split("."):
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


def _fmt(value: Any) -> str:
    if value is True:
        return "true"
    if value is False:
        return "false"
    return "" if value is None else str(value)


def sign(obj: dict, fields=_TXN_FIELDS, secret: str = HMAC_SECRET) -> str:
    message = "".join(_fmt(_get(obj, name)) for name in fields)
    return hmac.new(secret.encode(), message.encode(), hashlib.sha512).hexdigest()


class FakePaymob:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.orders: dict[int, dict] = {}            # order id -> {merchant_order_id, amount}
        self.transactions: dict[int, list[dict]] = {}  # order id -> transactions, oldest first
        self.keys: dict[str, int] = {}               # payment key -> order id
        self.intentions: list[dict] = []
        self.decline_saved_card = False
        self.down = False
        self.auth_calls = 0
        self._ids = itertools.count(900001)

    # -- what a payer does --------------------------------------------------------------

    def order_of(self, payment_id: str) -> int:
        return next(oid for oid, order in self.orders.items() if order["merchant_order_id"] == payment_id)

    def pay(self, payment_id: str, *, success: bool = True, pending: bool = False, amount: int | None = None,
            integration: int = CARD_INTEGRATION, refunded: bool = False) -> dict:
        oid = self.order_of(payment_id)
        return self._transaction(oid, success=success, pending=pending, integration=integration,
                                 amount=self.orders[oid]["amount"] if amount is None else amount, refunded=refunded)

    def _transaction(self, oid: int, *, success: bool, pending: bool, integration: int, amount: int,
                     refunded: bool = False) -> dict:
        txn = {
            "id": next(self._ids), "pending": pending, "amount_cents": amount, "success": success,
            "is_auth": False, "is_capture": False, "is_standalone_payment": True, "is_voided": False,
            "is_refunded": refunded, "is_3d_secure": True, "integration_id": integration,
            "has_parent_transaction": False, "created_at": "2026-12-11T12:00:00.000001", "currency": "EGP",
            "error_occured": False, "owner": 2346,
            "order": {"id": oid, "merchant_order_id": self.orders[oid]["merchant_order_id"]},
            "source_data": {"pan": "2346", "sub_type": "MasterCard", "type": "card"},
            "data": {"message": "Approved" if success else "Do not honour"},
        }
        self.transactions.setdefault(oid, []).append(txn)
        return txn

    def callback(self, txn: dict, *, merchant_order_id: str | None = None) -> tuple[bytes, str]:
        """The TRANSACTION callback Paymob would POST for ``txn``, and its ``hmac``."""
        obj = json.loads(json.dumps(txn))
        if merchant_order_id is not None:  # the body's unsigned copy, which an attacker can change
            obj["order"]["merchant_order_id"] = merchant_order_id
        return json.dumps({"type": "TRANSACTION", "obj": obj}).encode(), sign(obj)

    def token_callback(self, payment_id: str, token: str = "card-tok-1") -> tuple[bytes, str]:
        obj = {"id": 77, "token": token, "masked_pan": "xxxx-xxxx-xxxx-2346", "merchant_id": 2346,
               "card_subtype": "MasterCard", "created_at": "2026-12-11T12:00:01.000001",
               "email": "ann@example.com", "order_id": str(self.order_of(payment_id))}
        return json.dumps({"type": "TOKEN", "obj": obj}).encode(), sign(obj, _TOKEN_FIELDS)

    # -- the API ------------------------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.down:
            raise httpx.ConnectError("paymob is down")
        path = str(request.url).removeprefix(BASE)
        body = json.loads(request.content or b"{}")
        if path == "v1/intention/":
            if request.headers.get("authorization") != f"Token {SECRET_KEY}":
                return httpx.Response(401, json={"detail": "Invalid token."})
            self.intentions.append(body)
            oid = next(self._ids)
            self.orders[oid] = {"merchant_order_id": body["special_reference"], "amount": body["amount"]}
            key = f"paykey-{oid}"
            self.keys[key] = oid
            return httpx.Response(201, json={
                "id": f"pi_test_{oid}", "client_secret": f"egy_csk_test_{oid}", "intention_order_id": oid,
                "payment_keys": [{"integration": i, "key": key} for i in body["payment_methods"]],
                "status": "intended",
            })
        if path == "api/auth/tokens":
            self.auth_calls += 1
            if body.get("api_key") != API_KEY:
                return httpx.Response(403, json={"detail": "Incorrect credentials"})
            return httpx.Response(201, json={"token": "bearer-token"})
        if path == "api/ecommerce/orders/transaction_inquiry":
            if request.headers.get("authorization") != "Bearer bearer-token":
                return httpx.Response(401, json={"detail": "Invalid token"})
            if "merchant_order_id" in body:
                oids = [o for o, order in self.orders.items() if order["merchant_order_id"] == body["merchant_order_id"]]
            else:
                oids = [int(body["order_id"])] if int(body["order_id"]) in self.orders else []
            txns = [t for o in oids for t in self.transactions.get(o, [])]
            if not txns:
                return httpx.Response(404, json={"detail": "Not found."})
            return httpx.Response(200, json=txns[-1])
        if path == "api/acceptance/payments/pay":
            oid = self.keys.get(body.get("payment_token"))
            if oid is None or body.get("source", {}).get("subtype") != "TOKEN":
                return httpx.Response(400, json={"detail": "bad request"})
            txn = self._transaction(oid, success=not self.decline_saved_card, pending=False,
                                    integration=MOTO_INTEGRATION, amount=self.orders[oid]["amount"])
            return httpx.Response(200, json=txn)
        return httpx.Response(404, json={"detail": "Not found."})

    def provider(self, *, moto: bool = True, clock: Any = None, **overrides: Any) -> PaymobPaymentProvider:
        options = dict(
            secret_key=SECRET_KEY, public_key=PUBLIC_KEY, api_key=API_KEY, hmac_secret=HMAC_SECRET,
            integration_ids=[CARD_INTEGRATION, WALLET_INTEGRATION],
            moto_integration_id=MOTO_INTEGRATION if moto else None, base_url=BASE, checkout_url=CHECKOUT,
            http=httpx.AsyncClient(transport=httpx.MockTransport(self.handle)), clock=clock,
        )
        options.update(overrides)
        return PaymobPaymentProvider(**options)
