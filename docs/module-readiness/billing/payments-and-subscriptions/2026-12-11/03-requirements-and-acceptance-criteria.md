# 03 — Requirements and acceptance criteria

**Sources.** `D-BILL-n` = a user decision in `02`. `E-n` = an existing approved spec. `REC` = an agent recommendation
on a technical matter.

**Release class.** `RB` = release blocker. `GA` = needed before general availability. `POST` = after launch.

This file covers only what changes or what must be proven. Behaviour the code already gets right is listed in `04`
("already sound").

## Checkout and payments (Fawry)

| ID | Requirement | Source | Acceptance criteria | Class |
|---|---|---|---|---|
| BR-001 | A new checkout MUST void every earlier pending payment of the workspace (initial and renewal). | D-BILL-1 | Two checkouts → the first payment's status becomes `expired` (voided) and Fawry's reference is no longer used by AURA; audited `billing.payment_voided`. | RB |
| BR-002 | A voided payment that is later paid MUST NOT change plan or seats. If a subscription is live (active, past_due, grace or canceled-not-ended), it MUST extend `period_end` by `floor(amount ÷ current monthly price × days in current period)` days and return past_due/grace to active. If none is live, it MUST activate the paid plan for one period from now. | D-BILL-1, D-BILL-2 | Pro reference (15000) paid on Team×5 (60000) in a 30-day period → +7 days, still Team×5. The same after expiry → Pro, active, one period. Replaying the callback → credits once. Audited `billing.late_payment_credited` with days and source id. Receipt says "applied as N extra days". | RB |
| BR-003 | At most one payable checkout MUST exist per workspace at any time, including under concurrent requests. | REC (F-02) | Two concurrent checkouts on real Postgres → exactly one pending initial payment survives. | RB |
| SEC-001 | In staging/production with billing enabled, startup MUST refuse the Fawry sandbox URL unless `AURA_FAWRY_ALLOW_SANDBOX=true`. | REC (F-03) | Settings test: production + enabled + sandbox URL → validation problem; with the explicit flag → OK. | RB |
| SEC-002 | `card_token` and `customer_profile_id` MUST be stored encrypted at rest using the project's field-encryption mechanism. | REC (F-11) | Real-Postgres test: the raw column is not the plaintext; the service reads it back. Migration with a working downgrade. | GA |
| INT-001 | Both Fawry flows (reference code, card) MUST be run once in Fawry staging, with the signatures, `cardToken` path and notify payload confirmed, and the evidence committed. | E (CB-48) | A report under `docs/reports/` with request/response shapes (secrets redacted). | RB |
| INT-002 | First-time card capture on Fawry MUST exist (needed for the web trial). | D-BILL-15 | Staging run: the card is saved and later charged by the cycle. | RB (for web trial) |

## Cancel, resume, card retention

| ID | Requirement | Source | Acceptance criteria | Class |
|---|---|---|---|---|
| FR-001 | Cancel MUST void pending renewal payments. Any later payment of them follows BR-002. | REC, D-BILL-4 | Cancel during the renewal window → the renewal is voided; paying it → credit, status stays canceled until the period ends. | GA |
| FR-002 | A canceled subscription MUST keep its card until `period_end`. At expiry the cycle MUST clear `card_token` (audit `billing.card_forgotten`, reason `canceled_expired`). | D-BILL-4 | Cycle test at period end. | GA |
| FR-003 | The Owner MUST be able to resume a canceled subscription before `period_end`: status → active, renewals charge the kept card. | D-BILL-4 | New route `POST /workspaces/{id}/billing/resume` (Owner, 5/min, 409 if not canceled or ended). Client "Resume" button. Tests on both sides. | GA |

## Trial

| ID | Requirement | Source | Acceptance criteria | Class |
|---|---|---|---|---|
| FR-010 | Pro MUST offer a 7-day trial that requires a payment method up front: the store's intro offer on iOS and Android, a saved Fawry card on web and desktop. | D-BILL-9, D-BILL-15 | `trialing` status set from a store trial event and from a web trial start. | RB (feature) |
| BR-010 | Eligibility: one trial per person (Firebase uid) and only for a workspace that has never had a paid payment. The stores additionally enforce one trial per store account. | D-BILL-15 | Second trial attempt → 409. A workspace with any `paid` payment → 409. | RB (feature) |
| FR-011 | Day 5: reminder email and in-app notification with the amount (VAT-inclusive) and the date. Day 7: the saved card is charged automatically. Cancel during the trial → no charge, Free at day 7. A failed charge → past_due → grace → expired. | D-BILL-16 | Cycle tests at day 5, day 7, cancel-in-trial, and failed charge. | RB (feature) |
| UX-010 | Before starting a trial, the client MUST show the charge date and amount. | D-BILL-15 | Widget test. | RB (feature) |

## Plan limits: read-only over-limit state

| ID | Requirement | Source | Acceptance criteria | Class |
|---|---|---|---|---|
| BR-020 | (Since 2026-12-28 storage only pauses uploads: `docs/plans/usable-plan-limits_plan.md`.) A workspace whose members exceed its seat limit **or** whose stored bytes exceed its storage limit MUST be read-only: no chat or agent turns, no uploads, no Engineer pairing. Reading stays allowed. | D-BILL-5, D-BILL-6 | 402 `plan_limit` with `reason: over_seats` / `over_storage`. Derived at request time, not stored. | GA |
| BR-021 | In the read-only state the Owner MUST still be able to pay, renew, remove members, revoke invites and delete documents. | D-BILL-5, D-BILL-6 | Each action succeeds in the read-only state; the state clears immediately when both limits are within bounds or on payment. | GA |
| UX-020 | Clients MUST show a banner naming the exceeded limit, the amount over, and the Owner's next step (localized en/ar). | D-BILL-5, D-BILL-6 | Widget tests for both reasons. | GA |
| FR-020 | `/chat/plan-feedback` MUST pass the token and read-only checks, MUST NOT take a message unit, and MUST record its tokens. | D-BILL-7 | The 4 tests listed under Q7. | GA |
| NFR-020 | The token limit is soft: a turn that starts under it finishes. This MUST be documented. | D-BILL-8 | `plans-and-limits.md` and the 402 help text updated. | GA |

## Workspace deletion with a store subscription

| ID | Requirement | Source | Acceptance criteria | Class |
|---|---|---|---|---|
| FR-030 | Deleting a workspace with an Apple or Google subscription in active, past_due or grace MUST be allowed, but the API MUST expose that state so every client's confirmation can warn that the store keeps charging and where to cancel. | D-BILL-3 | Pre-flight field on the delete/confirm API. Client dialog test. | GA |
| FR-031 | The same warning MUST be emailed to the billing contact before the cascade deletes it. The deletion MUST be audited with `store_subscription_live=true`. | D-BILL-3 | Test: email sent, audit row present, contact gone afterwards. | GA |

## Tax, receipts, prices

| ID | Requirement | Source | Acceptance criteria | Class |
|---|---|---|---|---|
| BR-040 | Listed prices include 14% VAT. Receipts MUST show `net = round_half_up(gross×100/114)` and `vat = gross − net`, in integer piastres. | D-BILL-10, D-BILL-17 | 15000 → net 13158, VAT 1842. Property test: net + vat = gross. | RB |
| INT-040 | Every Fawry payment MUST produce an ETA e-receipt/e-invoice. Submission failures MUST be retried and alerted, never silently dropped. | D-BILL-10 | Integration against the ETA pre-production environment, with evidence committed. Owner steps: registration, tax ID, signing certificate. | RB |
| BR-041 | In-app prices MUST equal web prices (nearest store price tier). | D-BILL-11 | Owner sets the tiers in the store consoles; a checklist item in launch-readiness. | RB |
| FR-040 | `/plans` MUST return each plan's price (VAT-inclusive, piastres) and limits. The client MUST render plans from it, show the price before checkout, and show proration on upgrade. | REC (F-08, F-20) | Contract test; widget test of the price label. | GA |
| FR-041 | Prices and limits are set by the owner. | O-1 DEFERRED | Placeholders must not be live when billing is enabled for real customers. | RB |

## Customer and operator UX

| ID | Requirement | Source | Acceptance criteria | Class |
|---|---|---|---|---|
| UX-030 | A pending Fawry reference MUST stay visible (number, amount, expiry, copy) until it is paid or expires. | REC (F-07) | Widget test. | GA |
| UX-031 | iOS and Android MUST offer "Restore purchases". | REC (F-09) | Calls `restorePurchases`; the server binding re-links. Test with the fake store. | GA |
| FR-050 | Terms, privacy and refund-policy pages MUST exist on `aura_web`, be linked from checkout and the store listings, and be set in `TERMS_URL`/`PRIVACY_URL`/`REFUND_URL`. The legal text needs lawyer review. | D-BILL-12 | Pages are served and the links resolve (smoke test). | RB |
| FR-051 | Receipts and renewal codes are sent through Google Workspace SMTP relay. | D-BILL-14 | One real receipt delivered in staging; SPF/DKIM pass. | RB |
| FR-052 | The console MUST show held payments (`mismatch`, `needs_review`, credited late payments) per customer, with payment history. | REC (F-16) | Playwright e2e against the mock gateway. | GA |
| INT-050 | A Google void/refund of an older order MUST NOT end the current period (the same staleness rule as Apple). | REC (F-13) | Unit test with `linked_purchase_token`. | GA |

## Proof

| ID | Requirement | Class |
|---|---|---|
| NFR-090 | One sandbox purchase per store (including the trial intro offer), with evidence committed. | RB |
| NFR-091 | The full backend suite, client and console suites run in CI (or a recorded local run, if CB-44 persists) on the commit that enables billing. | RB |
