# 01 — As-is system map

Paths are relative to `aura_backend/` unless they name another top-level directory.

## Payment methods by platform

Each row is how a customer pays on that platform.

| Platform | How they pay | Plans sold | Client evidence |
|---|---|---|---|
| Web app (`/app/`) | Fawry: card, wallet or cash reference code | Pro, Team | `aura_client/lib/features/workspaces/presentation/plan_page.dart:195-312` |
| Windows / Linux desktop | Fawry (same flow as web) | Pro, Team | `plan_page.dart:26-30` |
| macOS, direct download (`DIRECT_DISTRIBUTION=true`) | Fawry | Pro, Team | `plan_page.dart:19-20,30` |
| macOS, App Store build | Nothing is sold; the page says "Upgrades are not available yet" | none | `plan_page.dart:158-159` |
| Android | Google Play subscription | Pro only, personal workspace only | `store_gateway.dart:133-140`, `store_purchase.dart:130-152` |
| iOS | App Store subscription (StoreKit) | Pro only, personal workspace only | same files |

There is no Stripe, Paddle or international card processor. The market is Egypt and the currency is EGP only
(spec `docs/superpowers/specs/2026-11-16-saas-phase1-design.md` lines 19 and 44).

## Plans and limits

The limits below are code defaults (`aura_core/domain/plans.py:75-80`). They can be overridden with
`AURA_PLAN_CATALOGUE`. Prices come from `aura_core/domain/billing.py:44` and can be overridden with
`AURA_PLAN_PRICES`. All of these values are marked as placeholders.

| Plan | Price per month | Messages | Storage | Tokens per user | Seats | Engineer |
|---|---|---|---|---|---|---|
| Free | 0 | 50 | 25 MiB | 200k | 1–3 | no |
| Pro | 150 EGP (15000 piastres) | 1500 | 1 GiB | 3M | 1, personal only | yes |
| Team | 120 EGP per seat | 1500 × seats, pooled | 5 GiB | 3M | 2–50, team only | yes |

## Paying with Fawry, step by step

1. **Checkout request.** The client calls `POST /api/v3/workspaces/{id}/billing/checkout` (`api/billing.py:126`).
   The caller must be the workspace Owner with a verified email, and is limited to 5 requests per minute.
2. **Checks under the workspace lock** (`billing/service.py:81-104`). The service refuses a plan the workspace
   already has, refuses while a store subscription is live, computes proration, and voids pending *renewal*
   references.
3. **Lock released, then the charge is issued** (`_issue`, `service.py:533-558`). The payment row is saved as
   `pending` first, and only then is Fawry called (`payments/charge`, SHA-256 signed, `adapters/fawry.py:89-120`).
4. **Customer pays.** They pay the reference code at Fawry, or a saved card is charged.
5. **Fawry notifies AURA.** Fawry calls `POST /billing/fawry/notify`. The signature is checked with a constant-time
   compare (`fawry.py:144-173`), and the body is capped at 16 KB.
6. **Payment settled** (`_settle`, `service.py:269-325`), under a Postgres advisory lock:
   - The amount must match. If it does not, the payment becomes `mismatch` and nothing is activated.
   - The payment moves from `pending` to `received` exactly once (`postgres_billing.py:137-145`).
   - `_apply` then updates the subscription, sets the plan, marks the payment `paid`, audits it, and sends a receipt
     email.
7. **Hourly cycle** (`scripts/run_billing_cycle.py`, a Railway cron service):
   - issues renewals inside the 3-day lead window, charging the saved card or emailing a new reference;
   - moves unpaid subscriptions active → past_due → grace (7 days, full access) → expired (Free);
   - reconciles payments still pending after 10 minutes and re-drives payments stuck in `received`.

## Paying in the app stores, step by step

1. **Binding token.** The client calls `POST /billing/store-token` (`stores.py:89-98`). Only the Owner of a personal
   workspace can do this, and it is refused while a Fawry payment can still be paid. The token travels with the
   purchase as StoreKit's `appAccountToken` or Play's `obfuscatedExternalAccountId`.
2. **Apple notifies AURA** (`/billing/apple/notify`). The JWS chain must be pinned to Apple Root CA G3, with the OID
   markers, a P-256 key, and matching bundle and environment (`adapters/apple_store.py:144-226`).
3. **Google notifies AURA** (`/billing/google/notify`). The Pub/Sub OIDC token is checked (`google_play.py:140-153`),
   and the purchase state is then read from the Play API `subscriptionsv2.get`.
4. **Same subscription row.** Store events update the same `aura_subscriptions` row (`stores.py:198-261`). They are
   de-duplicated on the pair (provider, event_id). A refund or revoke returns the workspace to Free.

## Entitlement enforcement (server-side only)

- **Chat and agent turns.** `admit_turn` (`api/v3.py:498-533`) runs on `/chat`, `/chat/stream` and agent tasks. It
  checks tokens first, then atomically takes one message unit with an `INSERT … ON CONFLICT … WHERE`
  (`adapters/postgres_plans.py:59-75`).
- **Storage.** Checked when knowledge is added; credit is returned on delete.
- **Seats.** Checked on invite and on accept.
- **Over the limit.** The request is refused with HTTP 402 `plan_limit`, carrying used, allowed and reset values. The
  client maps this to a "See plans" card.
- **No client-side gating.** The client never decides entitlements itself.

## Data (Alembic)

| Migration | Tables and notes |
|---|---|
| `0024` | `aura_workspace_entitlements`, `aura_usage_counters` |
| `0025` | `aura_subscriptions` (one per workspace; `card_token` stored as plain text), `aura_payments` (`amount_piastres BIGINT > 0`) |
| `0026` | `aura_store_bindings`, `aura_store_events` (primary key is provider + event_id) |
| `0027` | `aura_billing_contacts` |
| `0030` | `aura_payments.workspace_id` changed to `ON DELETE SET NULL`, so the payment ledger survives erasure |

## Operator console

`aura_admin/app/(console)/customers/page.tsx` is gated to SuperAdmin. It lists customers and offers extend-grace
(1–30 days, Fawry subscriptions only, sent with an Idempotency-Key).

The console does not cover:
- manual plan set (`PUT /admin/workspaces/{id}/plan`), even though the route exists;
- running the billing cycle by hand;
- per-customer payment history;
- a review queue for `mismatch` and `needs_review` payments.

Refunds are made in the Fawry and store dashboards, not in AURA.

## Tests (by name; none were run in this review)

- **Backend:**
  - `tests/unit/test_billing_{domain,service,review_fixes,b2_fixes,notifications}.py`
  - `test_fawry_adapter.py`, `test_fawry_card_token_b2.py`
  - `test_apple_store_verifier.py`, `test_google_play_adapter.py`, `test_store_billing_service.py`
  - the store contract tests
  - `tests/integration/test_billing_api.py`, `test_store_billing_api.py`, `test_customers_admin_api.py`, `test_plan_enforcement.py`
  - `tests/load/test_billing_lock_timeout_postgres.py`
- **Client:** `test/workspaces/plan_page_test.dart`, `store_purchase_test.dart`, `workspaces_client_test.dart`, `test/plan_limit_failure_test.dart`
- **Console:** `aura_admin/tests/e2e/customers.spec.ts`, run against the mock gateway

## Status per project records (`docs/status/`)

| Part | Status |
|---|---|
| P1-C plans, P1-D1 Fawry, P1-D2 stores | BUILT and TESTED locally; not CI-run, not deployed, not proven against any provider sandbox. `AURA_BILLING_ENABLED` defaults to false. |
| Mobile in-app purchase | Tested with a fake store only. No device run and no sandbox purchase. |
