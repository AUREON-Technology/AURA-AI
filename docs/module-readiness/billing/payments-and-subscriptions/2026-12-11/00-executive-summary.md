# Billing — Payments & Subscriptions: Executive Summary

**Date:** 2026-12-11 · **Mode:** DISCOVER (read-only; no application code changed) · **Branch:** `main` @ `5895dde2`

## Scope

How customers pay for AURA and hold a plan: the plan catalogue and limits, Fawry checkout on the web, Apple and
Google in-app subscriptions, the subscription lifecycle (renew, grace, expire, cancel, refund), server-side
entitlement enforcement, the customer UI in the Flutter app (mobile, web, desktop), and the operator Customers
page in the console. Out of scope: GitHub Actions billing (CB-44), LLM provider cost quotas (`llm/quota.py`).

## Detected stack (layers in scope)

| Layer | Path | Stack | Verify with |
|---|---|---|---|
| Billing backend | `aura_backend/aura_core/{domain,billing,plans,adapters,api}` | Python 3.11 / FastAPI, Postgres (Alembic 0024–0027, 0030) | `pytest` (not run in this review) |
| Customer client | `aura_client/lib/features/workspaces/` | Flutter, Riverpod, `in_app_purchase` | `flutter analyze && flutter test` (not run) |
| Operator console | `aura_admin/app/(console)/customers/` | Next.js | `npm run test:e2e` (not run) |
| Public web | `aura_web/` | static nginx | no pricing page exists |

## Executive result

**Readiness: NO-SHIP.** Billing is not enabled anywhere, and that is the right state for now.

The design is serious and mostly sound:
- AURA owns the subscription state; providers only collect money.
- Money is stored as integer piastres.
- Callbacks are signature-checked: Fawry SHA-256 with a constant-time compare, Apple JWS pinned to Root CA G3, Google OIDC plus a server-side Play API read.
- Callbacks are de-duplicated.
- Every plan limit is enforced on the server and refused with HTTP 402.
- There is broad local test coverage.

Three things block a release:

1. **Never proven against a real provider.** Every billing claim is "built and tested locally". No Fawry staging run has
   happened, the Fawry `cardToken` path is still an assumption (CB-48), and there has been no Apple or Google sandbox
   purchase. No billing test has ever run in CI (CB-44).
2. **Defects that cost money or entitlement** (P1, confirmed in code). A stale unpaid checkout can be paid after an
   upgrade and roll the plan back. Concurrent checkouts each create a payable reference, and both extend the period.
   An unset `AURA_FAWRY_BASE_URL` silently points production at Fawry staging.
3. **Owner decisions still open:**
   - prices and limits (both placeholders)
   - Pro trial
   - VAT and ETA e-invoicing
   - in-app prices versus web prices
   - the legal URLs (terms, privacy, refunds)
   - the email provider

The customer experience also has gaps:
- no price is shown before checkout
- a pending Fawry reference cannot be found again once the dialog closes
- there is no "Restore purchases" control, which risks App Store review
- there is no public pricing page

See `04-gap-and-risk-register.md` for the 24 findings and `02-business-interview-and-decisions.md` for the decision log.

## Interview outcome (2026-12-11)

The user decided **D-BILL-1…17**. Prices and limits (O-1) are **deferred**, and that deferral is a release blocker. The
decisions that grow scope:

- **Trial.** A 7-day Pro trial with a card up front everywhere, auto-charged at day 7 after a reminder at day 5. On the
  web this needs Fawry card capture, which is not built yet.
- **Tax.** 14% VAT included in listed prices, with Egyptian ETA e-invoicing. This is a new integration and needs the
  owner's ETA registration.
- **Read-only over limits.** A workspace over the Free seat **or** storage limit becomes read-only, with Owner escape
  actions.
- **Resume.** Undo-cancel within the paid period. The card is kept until then.
- **Late payments.** A late-paid stale reference becomes value-equivalent credit days.
- **Workspace deletion.** Deleting a workspace with a live store subscription is allowed, with a warning in the app and
  by email. The user accepted the risk.
- **Email.** Google Workspace SMTP relay. The user accepted its sending-limit risk.

Accepted risks:
- token-limit overshoot (D-BILL-8);
- store charges continuing after deletion (D-BILL-3);
- Workspace SMTP sending limits (D-BILL-14).

Requirements: `03-requirements-and-acceptance-criteria.md`. Plan (16 work packages, PROPOSED, awaiting approval):
`05-implementation-plan.md`.

**Verdict unchanged: NO-SHIP.**

## What was and was not verified

- **Verified by reading code:** every file and line cited in these reports. Three agents mapped the layers, and the
  P1 backend findings F-01, F-02 and F-03 were re-read by hand.
- **Not run:** the backend `pytest` suite, client `flutter test`, the console e2e suite, any provider sandbox, and any
  live environment. Nothing here claims a test passes.
