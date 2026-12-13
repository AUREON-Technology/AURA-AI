# 04 — Gap and risk register

Severity levels:
- **P0:** critical.
- **P1:** high. Costs money or entitlement, or blocks the release.
- **P2:** medium.
- **P3:** low.

Evidence is in `aura_backend/` unless another directory is named. **(H)** means the finding was re-checked by hand
during this review. All other findings come from the layer-mapping agents' code reading.

## Release blockers (P1)

| ID | Finding | Evidence | Impact | Recommended correction | Verify by |
|---|---|---|---|---|---|
| F-01 (H) | **A stale checkout can roll back an upgrade.** Checkout voids only pending *renewal* references. Older unpaid *initial* references stay payable. `apply_payment` takes the plan and seats from whichever payment is paid. | `billing/service.py:102`, `:525-531`; `domain/billing.py:167-170` | A customer who checked out for Pro×1, then Team×5, and pays the old reference ends on the cheaper plan with an extra month. They lose paid entitlement, or the reverse. | Void every older pending payment on checkout. Decide what happens when a voided reference is paid anyway (see decision Q1). | A unit test: two checkouts, then pay the first one. |
| F-02 (H) | **Concurrent checkouts both get a reference.** The lock is released before `_issue`, so two concurrent checkouts each create a payable reference, and both extend the period when paid. | `service.py:103-105` | Double charge. | Issue the payment while the lock is held, or keep a "one pending initial per workspace" invariant (for example a partial unique index). | A concurrency test on real Postgres (`tests/load`). |
| F-03 (H) | **Production can silently use Fawry staging.** When `AURA_FAWRY_BASE_URL` is unset it falls back to Fawry staging. The production start-up check only verifies credentials. | `config/settings.py:2762`, `:2828`, `:3217-3220` | A misconfigured production either fails every checkout, or (with staging credentials) grants paid plans for fake payments. | In staging and production, refuse to start when billing is on and the URL is the sandbox URL, unless explicitly allowed. | A settings unit test. |
| F-04 | **Never proven against a provider.** There has been no Fawry staging run, the `cardToken` path is assumed (CB-48), first card capture is not built, and there is no Apple or Google sandbox purchase. | `adapters/fawry.py:3-6`; `docs/deployment/launch-readiness.md:35-42`; `docs/roadmaps/AURA_CRITICAL_BACKLOG.md:228` | Signature or field mismatches would only surface with real customers' money. | Do a staging run for both flows and one sandbox purchase per store, and commit the evidence. | A committed evidence report. |
| F-05 | **No billing test has ever run in CI** (CB-44, GitHub Actions billing block). | `docs/status/BACKEND_STATUS.md:156-158` | Regressions go unnoticed, and `main` ships straight to Railway. | Restore CI, or record a local run of the full suite before billing is enabled. | A CI run link. |
| F-06 | **Owner decisions still open:** prices and limits (placeholders), Pro trial, VAT and ETA e-invoicing, in-app versus web prices, legal URLs, email provider. | spec §8, lines 391-401 | Cannot charge real customers lawfully or correctly. | The owner decides; see `02-business-interview-and-decisions.md`. | The decision log. |

## Required before general availability (P2)

| ID | Finding | Evidence | Recommendation |
|---|---|---|---|
| F-07 | **A pending Fawry reference cannot be found again.** Once the checkout dialog closes, the reference is gone. The payment list shows `paid` only. | `aura_client/.../plan_page.dart:139`, `:287-312` | Show pending references with the amount, expiry and a copy button. |
| F-08 | **No price before purchase.** `/plans` has no prices, and the "Get Pro" and "Get Team" buttons show none. Plan ids are hard-coded in the client. | `api/usage.py:166-183`; `plan_page.dart:217,270-277` | Add prices to `/plans`. The client renders the catalogue. |
| F-09 | **No "Restore purchases" button on iOS or Android.** | no `restorePurchases` in `aura_client/lib/` | Add one. It is an App Store review expectation. |
| F-10 | **Cancel leaves pending renewals and the card.** A renewal paid after cancel reactivates the subscription. | `service.py:116-132` | Void pending renewals on cancel. Decide on card retention (see Q-list). |
| F-11 | **Card token stored as plain text.** | `alembic/versions/0025_billing.py:40` | Encrypt it with the existing field-encryption mechanism. |
| F-12 | **Workspace deletion leaves store subscriptions billing.** Deleting a workspace cascades its subscription and bindings, while Apple or Google keeps charging. | migrations 0025 and 0026 | Block deletion, or warn and require cancelling in the store first. |
| F-13 | **A voided Google purchase can end the current period.** The staleness check is Apple-only, so a void for an older Google order ends the current period. `linked_purchase_token` is unused. | `billing/stores.py:117,156-161,227`; `adapters/google_play.py:230-236` | Apply the same staleness check to Google. |
| F-14 | **The token limit can be overshot.** It is checked by read-then-add, so concurrent turns overshoot it. | `plans/service.py:101-120` | Accept a bounded overshoot (document it) or reserve tokens atomically. |
| F-15 | **One LLM path skips metering.** `/chat/plan-feedback` makes an LLM call without `admit_turn`. | `api/v3.py:1042-1069` | Meter it, or document it as free. |
| F-16 | **No review queue for held payments.** `mismatch` and `needs_review` payments have no operator queue, there is no payment history, and there is no manual-plan UI. | `aura_admin/app/(console)/customers/page.tsx` | Add a held-payments view to Customers. |
| F-17 | **No public pricing page,** and the legal URLs are unset. | `aura_web/site/` | Add a pricing page and terms, privacy and refund pages before launch. |

## Improvements (P3)

| ID | Finding | Evidence |
|---|---|---|
| F-18 | Plan-limit text is English-only (the rest of billing UI has Arabic). | `aura_client/lib/core/network/aura_failure.dart:168-193` |
| F-19 | "Upgrades are not available yet" covers four different causes and hides store errors. | `plan_page.dart:155,159`; `store_purchase.dart:183,185` |
| F-20 | The store purchase stops polling after ~60 s and stays "pending" until the page is reopened. Proration is never shown. | `store_purchase.dart:24,151`; `workspace_models.dart:229-241` |
| F-21 | The store-token check looks at only the last 10 payments. Admin customer routes skip the billing kill switch. | `api/billing.py:178,235-246` |
| F-22 | Multi-table writes are not in one transaction (they rely on replay). Advisory locks hold pooled connections. The cycle filters pending payments in Python. | `service.py:341-347,519-531`; `postgres_billing.py:254-272` |
| F-23 | Downgrading to Free keeps existing members (over 3) and stored data (over 25 MiB). Only new invites and uploads are blocked. | `domain/plans.py`; `tenancy/service.py:84` |
| F-24 | Docs drift: PR #246 merge status, a stale "not built" in `billing-fawry.md:93-97`, the Google field name in ADR-034 versus `billing-stores.md`, a `trialing` status that is never produced. | see the docs agent findings in `00` |

## What is already sound (evidence-backed)

- **Money as integers.** Integer piastres everywhere, with `Decimal` at the Fawry boundary (`fawry.py:53-65`).
- **Signed callbacks.** Fawry signatures use a constant-time compare. Card tokens are confirmed through a signed API
  call, not trusted from the callback (`fawry.py:144-193`).
- **Apple JWS checks.** The chain is pinned to Root CA G3, with OID, key-type, bundle and environment checks
  (`apple_store.py:40,144-226`).
- **Google checks.** OIDC plus an authoritative server-side Play API read.
- **Payments settle exactly once.** `pending→received` is a conditional UPDATE. A wrong amount becomes `mismatch` and
  activates nothing.
- **Payment row first.** The row is written before the provider is called, and stuck payments are reconciled.
- **Server-side entitlements.** Atomic message admission, HTTP 402 with details, no client gating.
- **Kill switch.** `AURA_BILLING_ENABLED` defaults to off. Production refuses to start with billing on and no
  credentials.
- **Audit trail** for checkout, payment, mismatch, refund, expiry, grace, provider switch and plan set.
