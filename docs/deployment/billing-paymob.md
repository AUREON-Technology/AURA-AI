# Billing with Paymob: setup and operations (test mode first)

Paymob (Accept, Egypt) is the second way AURA collects payments, beside Fawry
(`billing-fawry.md`). One provider runs at a time, chosen with `AURA_PAYMENT_PROVIDER`
(`fawry` by default, or `paymob`). Fawry's code and settings are untouched and switching back is
one variable.

**Status: built and tested against a stand-in of Paymob's API (`tests/paymob_fake.py`), not yet
run against Paymob's own test account.** Do step 6 before calling it proven.

How it works with Paymob:

1. **Checkout.** A workspace Owner chooses Pro or Team. AURA creates a Paymob *intention* and the
   app opens Paymob's hosted **Unified Checkout** page, where the payer pays by card or mobile
   wallet (whichever integrations are listed in `AURA_PAYMOB_INTEGRATION_IDS`). The link stays
   valid for `AURA_FAWRY_REFERENCE_EXPIRY_HOURS` (72 by default); an unfinished one shows on the
   plan page with a button to go back to it.
2. **Activation.** Paymob's *transaction processed callback*, signed with HMAC-SHA512, activates
   the plan. A declined card does not fail the payment: the payer can try again on the same page.
3. **Renewal.** Before each period ends, the hourly cycle charges a saved card (only with a MOTO
   integration, see below); otherwise it emails the billing contact a new checkout link.
4. **Missed payment.** As with Fawry: 7 days of grace with full access, then Free. Nothing is
   deleted.

## 1. Variables (Railway service `AURA-AI`, and the billing-cycle cron service)

Never put a key's value in the repository, a commit, or a log. Add each secret as a sealed
variable. None of them is ever shown on `/admin/status`.

| Variable | Where to find it in the Paymob dashboard | Notes |
|---|---|---|
| `AURA_PAYMENT_PROVIDER` | - | `paymob` |
| `AURA_PAYMOB_SECRET_KEY` | **Settings → Developers → API Keys → Secret Key → View**, with the mode toggle (top right) on **Test** (`egy_sk_test_...`) | **Secret.** Creates intentions |
| `AURA_PAYMOB_PUBLIC_KEY` | Same page: **Public Key** (`egy_pk_test_...` in test mode) | Not secret: it is part of every checkout link |
| `AURA_PAYMOB_API_KEY` | Same page: **API Key** (the same in test and live) | **Secret.** Used to ask Paymob about a transaction (callback binding, reconciliation) |
| `AURA_PAYMOB_HMAC_SECRET` | The **HMAC** secret, shown with the API keys (older dashboards: **Settings → Account Info → HMAC**) | **Secret.** Verifies every callback |
| `AURA_PAYMOB_INTEGRATION_IDS` | **Settings → Payment Integrations**, Test selected: the **Integration ID** of each integration to offer (online card, mobile wallet), comma-separated, e.g. `4000001,4000002` | Test-mode integrations with test keys |
| `AURA_PAYMOB_MOTO_INTEGRATION_ID` | Not self-service: Paymob support enables a **MOTO** integration for saved-card (merchant-initiated) charges | Optional. Unset: no card is saved and every renewal is a link |
| `AURA_PAYMOB_NOTIFICATION_URL` | - | Recommended: `https://api.aureon-ai.tech/api/v3/billing/paymob/notify` (sent with each payment, so it does not depend on the dashboard setting) |
| `AURA_PAYMOB_REDIRECTION_URL` | - | Optional: where the payer's browser goes after paying, e.g. `https://web.aureon-ai.tech/app/` |
| `AURA_PAYMOB_ALLOW_TEST` | - | Optional, default `false`. **Production refuses to start** with billing on and Paymob test keys unless this is `true` |
| `AURA_PAYMOB_BASE_URL` / `AURA_PAYMOB_CHECKOUT_URL` | - | Optional. Defaults `https://accept.paymob.com/` and `https://accept.paymob.com/unifiedcheckout/`. Paymob's newer docs also show `https://eg.checkout.paymob.com/` for Egypt's checkout; use it here if your account's checkout lives there |

`AURA_BILLING_ENABLED=true` with `AURA_PAYMENT_PROVIDER=paymob` needs the public key, secret key,
API key, HMAC secret and at least one integration id; a staging or production deploy refuses to
start without them. Fawry's merchant code and key are not needed then.

## 2. Callback URL to set in Paymob

In **Settings → Payment Integrations** (Test selected), click each integration's ID (card, wallet,
MOTO) and set its **Webhook URL** (older dashboards: **Transaction processed callback**) to the
address below, then **Save Changes**. Its **Redirect URL** is where the payer's browser returns;
it does not settle anything.

```
https://api.aureon-ai.tech/api/v3/billing/paymob/notify
```

The route:
- verifies the HMAC-SHA512 in the `hmac` query parameter over Paymob's documented fields (403
  otherwise);
- binds the callback to our payment by asking Paymob about the **signed** order id, never by the
  body's `merchant_order_id`, which the HMAC does not cover;
- answers 503 when Paymob could not be asked, so the callback is not lost; 200 for every handled
  or ignored callback;
- applies each payment exactly once;
- also takes the **card token** callback (`type: TOKEN`) Paymob sends when a payer saves a card.

While Fawry is the provider, this route answers 404 (and Fawry's answers 404 while Paymob is).

## 3. Test mode end to end (do this before anything else)

With the test keys and test integrations set and `AURA_BILLING_ENABLED=true` on a **staging or
local** deploy:

1. Buy Pro in the web app; the payment page opens.
2. Pay with Paymob's test card from Paymob's docs (**Test credentials**).
3. Confirm the plan turns Pro, and the payment shows as paid. In Paymob's dashboard, the
   transaction shows its callback answered 200.
4. Try a declined test card: the plan stays Free and the same page still accepts another card.
5. Leave a payment unpaid past its expiry: the hourly cycle marks it expired.

## 4. What still needs Paymob's confirmation

- **Saved-card renewals in test mode.** Paymob's docs describe merchant-initiated payments with a
  saved token on a MOTO integration, and say to ask your Paymob contact for a recurring setup; they
  do not say whether test mode supports it. Until a MOTO id is set, renewals are links.
- **Billing data.** AURA keeps no payer name or phone, so it sends Paymob's `NA` placeholder with
  the name "AURA Customer". Confirm your account accepts that.
- **Refunds.** A refunded or voided transaction ends the period that payment bought. A *partial*
  refund is treated the same as a full one; refund in full from the dashboard.
- **Callback retries.** Whether Paymob retries a callback that got a 503. The hourly
  reconciliation covers a lost callback either way: any payment pending for 10 minutes is asked
  about.
- **A token callback before its payment is visible.** If Paymob's card-token callback arrives
  before the transaction can be looked up, that card is not saved (the payment itself still
  applies, and that subscription renews by link).

## 5. Switching an existing deploy from Fawry

Set `AURA_PAYMENT_PROVIDER=paymob` and the variables above. Subscriptions already paid with Fawry
keep their period. At their next renewal they get a Paymob link (a Fawry saved card cannot be
charged through Paymob) and, once paid, become Paymob subscriptions. Unpaid Fawry references stop
being reconciled with Fawry, so switch when none are waiting.

## 6. Proof

This change is **built and tested, not proven** until one real test-mode payment has gone through
step 3 on a staging deploy.
