"""The Paymob adapter speaks Paymob's test-mode API as documented (httpx.MockTransport).

Expected HMACs are computed in ``tests/paymob_fake.py`` from Paymob's field list, independently of
the adapter, so a change to the field order or to how values are written fails here.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import pytest

from aura_core.adapters.paymob import PaymobPaymentProvider, transaction_hmac
from aura_core.domain.billing import Payment, PaymentStatus
from aura_core.domain.errors import AuthenticationError, DependencyUnavailableError, ValidationError
from tests.paymob_fake import (
    CARD_INTEGRATION,
    CHECKOUT,
    HMAC_SECRET,
    MOTO_INTEGRATION,
    PUBLIC_KEY,
    SECRET_KEY,
    WALLET_INTEGRATION,
    FakePaymob,
    sign,
)

T0 = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)


class _Clock:
    def now(self) -> datetime:
        return T0


def _payment(**overrides) -> Payment:
    fields = dict(id="pay-abc", workspace_id="w" * 32, plan_id="pro", seats=1, amount_piastres=15000,
                  method="PAYMOB", purpose="initial", status=PaymentStatus.PENDING, provider_ref=None,
                  reference_number=None, created_at=T0, expires_at=T0 + timedelta(hours=72))
    fields.update(overrides)
    return Payment(**fields)


@pytest.fixture
def paymob() -> FakePaymob:
    return FakePaymob()


async def test_checkout_creates_an_intention_and_a_hosted_checkout_link(paymob) -> None:
    provider = paymob.provider(clock=_Clock(), notification_url="https://api.example.test/api/v3/billing/paymob/notify",
                               redirection_url="https://web.example.test/app/")
    charge = await provider.create_reference(_payment(), customer_profile_id="w" * 32, email="ann@example.com")
    request = paymob.requests[0]
    assert request.method == "POST" and str(request.url) == "https://accept.paymob.com/v1/intention/"
    assert request.headers["authorization"] == f"Token {SECRET_KEY}"
    body = json.loads(request.content)
    assert body["amount"] == 15000 and body["currency"] == "EGP"            # piastres, never pounds
    assert body["payment_methods"] == [CARD_INTEGRATION, WALLET_INTEGRATION]
    assert body["items"][0]["amount"] == 15000 and body["items"][0]["quantity"] == 1
    assert body["special_reference"] == "pay-abc"
    assert body["billing_data"]["email"] == "ann@example.com" and body["billing_data"]["country"] == "EG"
    assert body["expiration"] == 72 * 3600
    assert body["notification_url"].endswith("/billing/paymob/notify")
    assert body["redirection_url"] == "https://web.example.test/app/"
    order = paymob.order_of("pay-abc")
    assert charge.provider_ref == str(order)
    link = urlparse(charge.reference_number)
    assert charge.reference_number.startswith(CHECKOUT)
    assert parse_qs(link.query) == {"publicKey": [PUBLIC_KEY], "clientSecret": [f"egy_csk_test_{order}"]}
    # The secret key goes only in the header, never in the link the payer opens.
    assert SECRET_KEY not in charge.reference_number


async def test_no_email_is_paymobs_placeholder_and_no_urls_are_sent_unless_configured(paymob) -> None:
    await paymob.provider().create_reference(_payment(expires_at=None), customer_profile_id="w", email=None)
    body = paymob.intentions[0]
    assert body["billing_data"]["email"] == "NA" and "customer" not in body
    assert "expiration" not in body and "notification_url" not in body and "redirection_url" not in body


async def test_a_refused_intention_is_a_definitive_refusal(paymob) -> None:
    provider = paymob.provider(secret_key="egy_sk_test_wrong")
    with pytest.raises(DependencyUnavailableError) as raised:
        await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    assert raised.value.details["refused"] is True and raised.value.details["status_code"] == 401
    assert "egy_sk_test_wrong" not in repr(raised.value.details)


async def test_an_unreachable_paymob_is_not_a_refusal(paymob) -> None:
    paymob.down = True
    with pytest.raises(DependencyUnavailableError) as raised:
        await paymob.provider().create_reference(_payment(), customer_profile_id="w", email=None)
    assert not raised.value.details.get("refused")


def test_repr_shows_no_key(paymob) -> None:
    text = repr(paymob.provider())
    assert SECRET_KEY not in text and HMAC_SECRET not in text and "not-a-real-api-key" not in text


async def test_hmac_matches_paymobs_documented_concatenation(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    txn = paymob.pay("pay-abc")
    obj = json.loads(json.dumps(txn))
    assert transaction_hmac(HMAC_SECRET, obj) == sign(obj)
    # Paymob's own worked example: these fields, in this order, booleans lower-case.
    sample = {"amount_cents": 100000, "created_at": "2024-06-13T11:33:44.592345", "currency": "EGP",
              "error_occured": False, "has_parent_transaction": False, "id": 192036465, "integration_id": 4097558,
              "is_3d_secure": True, "is_auth": False, "is_capture": False, "is_refunded": False,
              "is_standalone_payment": True, "is_voided": False, "order": {"id": 217503754}, "owner": 302852,
              "pending": False, "source_data": {"pan": "2346", "sub_type": "MasterCard", "type": "card"},
              "success": True}
    import hashlib
    import hmac as _hmac

    concatenated = ("1000002024-06-13T11:33:44.592345EGPfalsefalse1920364654097558truefalsefalsefalsetrue"
                    "false217503754302852false2346MasterCardcardtrue")
    assert transaction_hmac("k", sample) == _hmac.new(b"k", concatenated.encode(), hashlib.sha512).hexdigest()


async def test_processed_callback_is_verified_and_bound_through_paymob(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    body, signature = paymob.callback(paymob.pay("pay-abc"))
    note = await provider.parse_notification(body, signature=signature)
    assert note.payment_id == "pay-abc" and note.status is PaymentStatus.PAID and note.amount_piastres == 15000
    assert note.provider_ref == str(paymob.order_of("pay-abc")) and note.card_token is None
    # Upper-case hex is the same signature.
    assert (await provider.parse_notification(body, signature=signature.upper())).payment_id == "pay-abc"


async def test_forged_unsigned_or_tampered_callbacks_are_refused(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    body, signature = paymob.callback(paymob.pay("pay-abc"))
    with pytest.raises(AuthenticationError):
        await provider.parse_notification(body, signature=None)
    with pytest.raises(AuthenticationError):
        await provider.parse_notification(body, signature="0" * 128)
    tampered = json.loads(body)
    tampered["obj"]["amount_cents"] = 1
    with pytest.raises(AuthenticationError):
        await provider.parse_notification(json.dumps(tampered).encode(), signature=signature)
    wrong_key = paymob.provider(hmac_secret="another-secret")
    with pytest.raises(AuthenticationError):
        await wrong_key.parse_notification(body, signature=signature)


async def test_the_unsigned_merchant_order_id_cannot_redirect_a_payment(paymob) -> None:
    """``merchant_order_id`` is outside the HMAC: a valid callback for one payment, edited to name
    another, still settles only the payment Paymob itself has on that order."""
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    await provider.create_reference(_payment(id="pay-victim"), customer_profile_id="w2", email=None)
    body, signature = paymob.callback(paymob.pay("pay-abc"), merchant_order_id="pay-victim")
    note = await provider.parse_notification(body, signature=signature)
    assert note.payment_id == "pay-abc"


async def test_malformed_callbacks_are_validation_errors(paymob) -> None:
    provider = paymob.provider()
    for body in (b"not json", b"[]", json.dumps({"type": "TRANSACTION"}).encode(),
                 json.dumps({"type": "DELIVERY_STATUS", "obj": {}}).encode()):
        with pytest.raises(ValidationError):
            await provider.parse_notification(body, signature="x")


async def test_a_callback_in_another_currency_is_refused(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    txn = paymob.pay("pay-abc")
    txn["currency"] = "USD"
    body, signature = paymob.callback(txn)
    with pytest.raises(ValidationError):
        await provider.parse_notification(body, signature=signature)


async def test_an_order_that_is_none_of_ours_names_no_payment(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(id=""), customer_profile_id="w", email=None)
    body, signature = paymob.callback(paymob.pay(""))
    note = await provider.parse_notification(body, signature=signature)
    assert note.payment_id.startswith("paymob-order:")


async def test_status_mapping(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    assert (await provider.status("pay-abc")).status is PaymentStatus.PENDING      # nothing tried yet
    paymob.pay("pay-abc", success=False)
    declined = await provider.status("pay-abc")
    assert declined.status is PaymentStatus.PENDING and declined.amount_piastres is None  # can try again
    paymob.pay("pay-abc", pending=True, success=False)
    assert (await provider.status("pay-abc")).status is PaymentStatus.PENDING
    paymob.pay("pay-abc")
    paid = await provider.status("pay-abc")
    assert paid.status is PaymentStatus.PAID and paid.amount_piastres == 15000
    paymob.pay("pay-abc", refunded=True)
    assert (await provider.status("pay-abc")).status is PaymentStatus.REFUNDED
    assert (await provider.status("never-issued")).status is PaymentStatus.PENDING


async def test_the_bearer_token_is_reused_and_renewed_after_a_401(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    await provider.status("pay-abc")
    await provider.status("pay-abc")
    assert paymob.auth_calls == 1
    provider._auth = ("expired-token", provider._auth[1])
    with pytest.raises(DependencyUnavailableError):
        await provider.status("pay-abc")
    await provider.status("pay-abc")
    assert paymob.auth_calls == 2


async def test_a_wrong_api_key_refuses_status(paymob) -> None:
    provider = paymob.provider(api_key="wrong")
    with pytest.raises(DependencyUnavailableError) as raised:
        await provider.status("pay-abc")
    assert raised.value.details["refused"] is True


async def test_a_saved_card_comes_in_its_token_callback_only_with_a_moto_integration(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    paymob.pay("pay-abc")
    body, signature = paymob.token_callback("pay-abc")
    note = await provider.parse_notification(body, signature=signature)
    assert note.payment_id == "pay-abc" and note.card_token == "card-tok-1"
    assert note.status is PaymentStatus.PAID and note.amount_piastres == 15000
    no_moto = paymob.provider(moto=False)
    assert (await no_moto.parse_notification(body, signature=signature)).card_token is None
    tampered = json.loads(body)
    tampered["obj"]["token"] = "someone-elses-card"
    with pytest.raises(AuthenticationError):
        await provider.parse_notification(json.dumps(tampered).encode(), signature=signature)


async def test_saved_card_renewal_is_a_moto_payment_with_the_token(paymob) -> None:
    provider = paymob.provider()
    renewal = _payment(id="pay-renew", method="CARD", purpose="renewal", expires_at=None)
    charge = await provider.charge_card(renewal, customer_profile_id="w", card_token="card-tok-1")
    intention, pay = paymob.requests[0], paymob.requests[1]
    assert json.loads(intention.content)["payment_methods"] == [MOTO_INTEGRATION]
    assert str(pay.url).endswith("api/acceptance/payments/pay")
    sent = json.loads(pay.content)
    assert sent["source"] == {"identifier": "card-tok-1", "subtype": "TOKEN"}
    assert sent["payment_token"].startswith("paykey-")
    assert charge.reference_number is None and charge.provider_ref == str(paymob.order_of("pay-renew"))
    assert (await provider.status("pay-renew")).status is PaymentStatus.PAID


async def test_a_declined_saved_card_is_refused_and_a_failed_status(paymob) -> None:
    provider = paymob.provider()
    paymob.decline_saved_card = True
    renewal = _payment(id="pay-renew", method="CARD", purpose="renewal", expires_at=None)
    with pytest.raises(DependencyUnavailableError) as raised:
        await provider.charge_card(renewal, customer_profile_id="w", card_token="card-tok-1")
    assert raised.value.details["refused"] is True
    assert (await provider.status("pay-renew")).status is PaymentStatus.FAILED


async def test_no_moto_integration_means_no_card_charge(paymob) -> None:
    provider = paymob.provider(moto=False)
    assert provider.saves_cards is False
    with pytest.raises(DependencyUnavailableError) as raised:
        await provider.charge_card(_payment(method="CARD"), customer_profile_id="w", card_token="t")
    assert raised.value.details["refused"] is True and paymob.requests == []


async def test_an_unreachable_paymob_while_binding_a_callback_is_retryable(paymob) -> None:
    provider = paymob.provider()
    await provider.create_reference(_payment(), customer_profile_id="w", email=None)
    body, signature = paymob.callback(paymob.pay("pay-abc"))
    paymob.down = True
    with pytest.raises(DependencyUnavailableError):
        await provider.parse_notification(body, signature=signature)


def test_provider_identity() -> None:
    assert PaymobPaymentProvider.name == "paymob" and PaymobPaymentProvider.subscription_provider == "paymob"
    assert PaymobPaymentProvider.reference_method == "PAYMOB" and PaymobPaymentProvider.expires_links_locally
