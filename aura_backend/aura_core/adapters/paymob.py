"""Paymob (Accept, Egypt) :class:`~aura_core.ports.billing.PaymentProvider`.

The second direct payment provider, beside Fawry (``fawry.py``), chosen with
``AURA_PAYMENT_PROVIDER=paymob``. Wire format, from Paymob's developer docs
(``developers.paymob.com``); re-confirm each against the merchant's own test account before go-live
(``docs/deployment/billing-paymob.md``):

* **checkout**  ``POST v1/intention/`` with ``Authorization: Token <secret key>``. ``amount`` is in
  piastres (EGP cents), ``special_reference`` is our payment id (it comes back as the order's
  ``merchant_order_id``), and the answer's ``client_secret`` opens Paymob's hosted Unified Checkout:
  ``<checkout url>?publicKey=<public key>&clientSecret=<client secret>``. That link is what the payer
  opens; it is kept as the payment's ``reference_number`` with method ``PAYMOB``.
* **callbacks**  Paymob POSTs a JSON body (``type`` ``TRANSACTION`` or ``TOKEN``) and puts an
  HMAC-SHA512 of chosen ``obj`` fields, keyed with the HMAC secret, in the ``hmac`` query
  parameter. ``merchant_order_id`` is *not* among the signed fields, so the payment a callback is
  about is read from Paymob itself, by the signed ``order.id`` / ``order_id`` (transaction
  inquiry), never from the body.
* **status**  ``POST api/auth/tokens`` with the API key gives a short-lived bearer token;
  ``POST api/ecommerce/orders/transaction_inquiry`` then answers by ``merchant_order_id`` (our id)
  or ``order_id``.
* **saved cards**  a payer who ticks "save card" in the checkout produces a ``TOKEN`` callback.
  A renewal charges it as a merchant-initiated payment: an intention on the **MOTO** integration,
  then ``POST api/acceptance/payments/pay`` with ``source = {identifier: token, subtype: TOKEN}``
  and the intention's ``payment_keys[0].key``. Without ``AURA_PAYMOB_MOTO_INTEGRATION_ID`` no card is
  ever kept, and every renewal is a new checkout link.

Secrets (secret key, API key, HMAC secret) never leave this object: they are not logged, not put in
an error's details, and not in ``repr``.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
from datetime import datetime, timezone
from typing import Any, Iterable
from urllib.parse import quote

from ..domain.billing import Payment, PaymentStatus
from ..domain.errors import AuthenticationError, DependencyUnavailableError, ValidationError
from ..ports.billing import ProviderCharge, ProviderNotification, ProviderStatus

__all__ = ["PaymobPaymentProvider", "PAYMOB_BASE_URL", "PAYMOB_CHECKOUT_URL", "transaction_hmac", "token_hmac"]

PAYMOB_BASE_URL = "https://accept.paymob.com/"
#: Egypt's Unified Checkout host. Test and live share it; the keys decide which one runs.
PAYMOB_CHECKOUT_URL = "https://accept.paymob.com/unifiedcheckout/"

#: The ``obj`` fields of a TRANSACTION callback the HMAC covers, in Paymob's order.
TRANSACTION_HMAC_FIELDS = (
    "amount_cents", "created_at", "currency", "error_occured", "has_parent_transaction", "id",
    "integration_id", "is_3d_secure", "is_auth", "is_capture", "is_refunded", "is_standalone_payment",
    "is_voided", "order.id", "owner", "pending", "source_data.pan", "source_data.sub_type",
    "source_data.type", "success",
)
#: The ``obj`` fields of a TOKEN (saved card) callback the HMAC covers, in Paymob's order.
TOKEN_HMAC_FIELDS = ("card_subtype", "created_at", "email", "id", "masked_pan", "merchant_id", "order_id", "token")

#: Paymob's bearer token lasts an hour; ask again a little before.
_AUTH_TOKEN_TTL_S = 50 * 60


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() == "true"
    return value is True


def _field(obj: dict, path: str) -> Any:
    value: Any = obj
    for part in path.split("."):
        if isinstance(value, dict):
            value = value.get(part)
        elif part == "id" and not isinstance(value, (dict, list)) and value is not None:
            # ``order`` is sometimes the order's id itself rather than an object.
            return value
        else:
            return None
    return value


def _text(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def _digest(secret: str, obj: dict, fields: Iterable[str]) -> str:
    message = "".join(_text(_field(obj, name)) for name in fields)
    return hmac.new(secret.encode("utf-8"), message.encode("utf-8"), hashlib.sha512).hexdigest()


def transaction_hmac(secret: str, obj: dict) -> str:
    """The HMAC Paymob sends with a TRANSACTION callback (lower-case hex)."""
    return _digest(secret, obj, TRANSACTION_HMAC_FIELDS)


def token_hmac(secret: str, obj: dict) -> str:
    """The HMAC Paymob sends with a TOKEN (saved card) callback (lower-case hex)."""
    return _digest(secret, obj, TOKEN_HMAC_FIELDS)


def _order_id(txn: dict) -> str | None:
    order = txn.get("order")
    if isinstance(order, dict):
        value = order.get("id")
    else:
        value = order if order is not None else txn.get("order_id")
    return _text(value) or None


def _amount(value: Any) -> int:
    try:
        amount = int(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError("amount is not a number") from exc
    if amount < 0:
        raise ValidationError("amount is negative")
    return amount


class PaymobPaymentProvider:
    name = "paymob"
    #: What a subscription paid through this provider records as its provider.
    subscription_provider = "paymob"
    #: ``Payment.method`` of a payment the payer completes on Paymob's hosted checkout.
    reference_method = "PAYMOB"
    #: An unpaid checkout link stops working at its expiry, and Paymob keeps answering "no
    #: successful payment" rather than "expired": the service expires it itself (see ``run_cycle``).
    expires_links_locally = True

    def __init__(self, *, secret_key: str, public_key: str, api_key: str, hmac_secret: str,
                 integration_ids: Iterable[int], moto_integration_id: int | None = None,
                 base_url: str = PAYMOB_BASE_URL, checkout_url: str = PAYMOB_CHECKOUT_URL,
                 notification_url: str = "", redirection_url: str = "", http: Any = None,
                 timeout_s: float = 20.0, clock: Any = None) -> None:
        self._base = base_url if base_url.endswith("/") else base_url + "/"
        self._checkout = checkout_url if checkout_url.endswith("/") else checkout_url + "/"
        self._secret_key = secret_key
        self._public_key = public_key
        self._api_key = api_key
        self._hmac = hmac_secret
        self._integrations = [int(i) for i in integration_ids]
        self._moto = int(moto_integration_id) if moto_integration_id else None
        self._notification_url = notification_url
        self._redirection_url = redirection_url
        self._http = http
        self._timeout = timeout_s
        self._clock = clock
        self._auth: tuple[str, float] | None = None
        self._auth_lock = asyncio.Lock()

    def __repr__(self) -> str:  # never show a key
        return f"PaymobPaymentProvider(base={self._base!r}, integrations={self._integrations!r}, moto={self._moto!r})"

    @property
    def saves_cards(self) -> bool:
        """Whether a saved card is kept for renewals: only with a MOTO integration to charge it."""
        return self._moto is not None

    def _client(self) -> Any:
        if self._http is None:
            import httpx

            self._http = httpx.AsyncClient(timeout=self._timeout)
        return self._http

    def _now(self) -> datetime:
        return self._clock.now() if self._clock is not None else datetime.now(timezone.utc)

    # -- charging -------------------------------------------------------------------------

    def _intention_body(self, payment: Payment, integrations: list[int], email: str | None) -> dict:
        seats = f"{payment.seats} seat{'s' if payment.seats != 1 else ''}"
        body: dict[str, Any] = {
            "amount": payment.amount_piastres,
            "currency": "EGP",
            "payment_methods": integrations,
            "items": [{
                "name": f"AURA {payment.plan_id}"[:50],
                "amount": payment.amount_piastres,
                "description": f"AURA {payment.plan_id} plan ({seats})"[:255],
                "quantity": 1,
            }],
            # Paymob requires billing data; AURA keeps no name or phone for a payer, and "NA" is
            # Paymob's own placeholder for a value the merchant does not have.
            "billing_data": {
                "first_name": "AURA", "last_name": "Customer", "email": email or "NA", "phone_number": "NA",
                "apartment": "NA", "floor": "NA", "street": "NA", "building": "NA", "city": "NA",
                "country": "EG", "state": "NA", "postal_code": "NA",
            },
            "special_reference": payment.id,
            "extras": {"payment_id": payment.id, "purpose": payment.purpose},
        }
        if email:
            body["customer"] = {"first_name": "AURA", "last_name": "Customer", "email": email}
        if payment.expires_at is not None:
            body["expiration"] = max(60, int((payment.expires_at - self._now()).total_seconds()))
        if self._notification_url:
            body["notification_url"] = self._notification_url
        if self._redirection_url:
            body["redirection_url"] = self._redirection_url
        return body

    async def _intention(self, payment: Payment, integrations: list[int], email: str | None) -> dict:
        data = await self._request("POST", "v1/intention/", json=self._intention_body(payment, integrations, email),
                                   headers={"Authorization": f"Token {self._secret_key}"})
        if not data.get("client_secret"):
            raise DependencyUnavailableError("Paymob refused the request", dependency="paymob",
                                             details={"refused": True, "description": "no client secret"})
        return data

    def checkout_link(self, client_secret: str) -> str:
        return f"{self._checkout}?publicKey={quote(self._public_key, safe='')}&clientSecret={quote(client_secret, safe='')}"

    async def create_reference(self, payment: Payment, *, customer_profile_id: str, email: str | None) -> ProviderCharge:
        """A Paymob hosted-checkout link for ``payment`` (card or wallet, per the integration ids)."""
        data = await self._intention(payment, self._integrations, email)
        order = data.get("intention_order_id")
        return ProviderCharge(
            reference_number=self.checkout_link(str(data["client_secret"])),
            provider_ref=str(order) if order is not None else None,
        )

    async def charge_card(self, payment: Payment, *, customer_profile_id: str, card_token: str) -> ProviderCharge:
        """Charge a saved card without the payer (merchant-initiated, MOTO). The result is settled
        by the TRANSACTION callback or by ``status``, like every other payment."""
        if self._moto is None:
            raise DependencyUnavailableError("Paymob saved-card renewals are not configured", dependency="paymob",
                                             details={"refused": True, "description": "no MOTO integration"})
        data = await self._intention(payment, [self._moto], None)
        keys = data.get("payment_keys")
        key = keys[0].get("key") if isinstance(keys, list) and keys and isinstance(keys[0], dict) else None
        if not key:
            raise DependencyUnavailableError("Paymob refused the request", dependency="paymob",
                                             details={"refused": True, "description": "no payment key"})
        answer = await self._request("POST", "api/acceptance/payments/pay", json={
            "source": {"identifier": card_token, "subtype": "TOKEN"},
            "payment_token": key,
        })
        txn = answer.get("obj") if isinstance(answer.get("obj"), dict) else answer
        if not _truthy(txn.get("pending")) and not _truthy(txn.get("success")):
            # Declined: Paymob looked and said no, so no money moved.
            raise DependencyUnavailableError(
                "Paymob declined the saved card", dependency="paymob",
                details={"refused": True, "description": str((txn.get("data") or {}).get("message", ""))[:200]
                         if isinstance(txn.get("data"), dict) else ""},
            )
        order = data.get("intention_order_id") or _order_id(txn)
        return ProviderCharge(reference_number=None, provider_ref=str(order) if order is not None else None)

    # -- what happened --------------------------------------------------------------------

    def _status(self, txn: dict) -> PaymentStatus:
        if _truthy(txn.get("is_refunded")) or _truthy(txn.get("is_voided")):
            return PaymentStatus.REFUNDED
        if _truthy(txn.get("has_parent_transaction")) and _truthy(txn.get("success")) and not _truthy(txn.get("is_capture")):
            # A refund or void of an earlier transaction: its own success is the money going back.
            return PaymentStatus.REFUNDED
        if _truthy(txn.get("pending")):
            return PaymentStatus.PENDING
        if _truthy(txn.get("success")):
            return PaymentStatus.PAID
        if self._moto is not None and _text(txn.get("integration_id")) == str(self._moto):
            # A declined saved-card charge has no second try: it failed.
            return PaymentStatus.FAILED
        # A declined attempt on the hosted checkout: the payer can try again (another card, a
        # wallet) on the same link until it expires, so the payment is still open.
        return PaymentStatus.PENDING

    async def status(self, payment_id: str) -> ProviderStatus:
        txn = await self._inquire({"merchant_order_id": payment_id})
        if txn is None:
            return ProviderStatus(PaymentStatus.PENDING, None, None)
        status = self._status(txn)
        amount = txn.get("amount_cents")
        return ProviderStatus(
            status=status,
            amount_piastres=_amount(amount) if amount is not None and status is PaymentStatus.PAID else None,
            provider_ref=_order_id(txn),
        )

    async def parse_notification(self, body: bytes, *, signature: str | None = None) -> ProviderNotification:
        """Verify and parse a Paymob callback. ``signature`` is the ``hmac`` query parameter."""
        try:
            note = json.loads(body)
        except (ValueError, UnicodeDecodeError, RecursionError) as exc:
            raise ValidationError("notification is not JSON") from exc
        if not isinstance(note, dict) or not isinstance(note.get("obj"), dict):
            raise ValidationError("notification is not a Paymob callback")
        kind = str(note.get("type") or "").upper()
        obj = note["obj"]
        if kind not in ("TRANSACTION", "TOKEN"):
            raise ValidationError("notification type is not handled", details={"type": kind[:20]})
        if not signature:
            raise AuthenticationError("notification is not signed")
        expected = transaction_hmac(self._hmac, obj) if kind == "TRANSACTION" else token_hmac(self._hmac, obj)
        if not hmac.compare_digest(expected, str(signature).strip().lower()):
            raise AuthenticationError("notification signature does not match")
        if kind == "TRANSACTION":
            currency = str(obj.get("currency") or "").upper()
            if currency != "EGP":
                raise ValidationError("notification is not in EGP")
            order_id = _order_id(obj)
            status = self._status(obj)
            amount = _amount(obj.get("amount_cents"))
            card_token = None
        else:
            order_id = _text(obj.get("order_id")) or None
            card_token = (str(obj.get("token") or "").strip() or None) if self.saves_cards else None
            status, amount = PaymentStatus.PENDING, 0
        if order_id is None:
            raise ValidationError("notification names no order")
        # Which of our payments: Paymob's own record of the signed order, never the body's
        # unsigned ``merchant_order_id``.
        txn = await self._inquire({"order_id": int(order_id) if order_id.isdigit() else order_id})
        merchant_ref = _text(_field(txn, "order.merchant_order_id")) if txn is not None else ""
        if kind == "TOKEN" and txn is not None:
            # A saved card arrives on its own: settle the payment from Paymob's record of it, so the
            # card is kept with the payment that saved it (or attached if that is already applied).
            status = self._status(txn)
            amount = _amount(txn.get("amount_cents")) if txn.get("amount_cents") is not None else 0
        return ProviderNotification(
            # An order of no payment of ours (a dashboard payment link, say) is an unknown
            # payment: the service ignores and audits it.
            payment_id=merchant_ref or f"paymob-order:{order_id}"[:64],
            status=status,
            amount_piastres=amount,
            provider_ref=order_id,
            card_token=card_token,
        )

    # -- the wire -------------------------------------------------------------------------

    async def _bearer(self) -> str:
        async with self._auth_lock:
            if self._auth is not None and self._auth[1] > time.monotonic():
                return self._auth[0]
            data = await self._request("POST", "api/auth/tokens", json={"api_key": self._api_key})
            token = data.get("token")
            if not token:
                raise DependencyUnavailableError("Paymob refused the request", dependency="paymob",
                                                 details={"refused": True, "description": "no auth token"})
            self._auth = (str(token), time.monotonic() + _AUTH_TOKEN_TTL_S)
            return self._auth[0]

    async def _inquire(self, query: dict) -> dict | None:
        """The order's latest transaction, or None when Paymob has none for it yet."""
        token = await self._bearer()
        try:
            data = await self._request("POST", "api/ecommerce/orders/transaction_inquiry", json=query,
                                       headers={"Authorization": f"Bearer {token}"}, not_found_ok=True)
        except DependencyUnavailableError as exc:
            if exc.details.get("status_code") == 401:
                self._auth = None  # an expired token: ask again next time
            raise
        if data is None:
            return None
        txn = data.get("obj") if isinstance(data.get("obj"), dict) else data
        return txn if isinstance(txn, dict) and txn.get("id") is not None else None

    async def _request(self, method: str, path: str, *, not_found_ok: bool = False, **kwargs: Any) -> Any:
        try:
            response = await self._client().request(method, self._base + path, **kwargs)
        except Exception as exc:
            raise DependencyUnavailableError("Paymob did not answer", dependency="paymob", cause=exc) from exc
        if not_found_ok and response.status_code == 404:
            return None
        try:
            data = response.json()
        except Exception as exc:
            raise DependencyUnavailableError("Paymob did not answer", dependency="paymob", cause=exc) from exc
        if response.status_code >= 400 or not isinstance(data, dict):
            # A definitive answer: Paymob looked at the request and said no, so no money moved.
            detail = data.get("detail") if isinstance(data, dict) else None
            raise DependencyUnavailableError(
                "Paymob refused the request", dependency="paymob",
                details={"status_code": response.status_code, "refused": 400 <= response.status_code < 500,
                         "description": str(detail or "")[:200]},
            )
        return data
