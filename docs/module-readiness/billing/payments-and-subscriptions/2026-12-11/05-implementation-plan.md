# 05 — Implementation plan

**Status: PROPOSED.** No work starts without explicit approval (module-readiness IMPLEMENT mode).

Affected files are *estimates* until each package is implemented. Paths are under `aura_backend/` unless prefixed.

**Verification** per CLAUDE.md:

- **Backend:** `pytest` + legacy `unittest`. Postgres-backed changes are also run on a real Postgres via
  `tests/postgres_migrations.py`.
- **Client:** `flutter analyze && flutter test`.
- **Console:** `npm run lint && npm run test:e2e`.

CI is blocked (CB-44), so every package records a local run with its counts.

## Group 1 — Release blockers in code (do first; backend only)

| WP | Requirements | Scope | Likely files | Tests | Notes |
|---|---|---|---|---|---|
| WP-1 | BR-001, BR-003 | Issue the payment **inside** the workspace lock. Void every pending payment (initial + renewal) on checkout. Add a partial unique index "one pending initial per workspace" as a backstop. | `billing/service.py` (`checkout`, `_issue`, `_void_pending_renewals`→`_void_pending`), new migration `00NN` | two checkouts → first voided; concurrent checkouts on real Postgres (`tests/load`) | **Risk:** `_issue` calls Fawry while holding the lock. The lock timeout (30 s) and the Fawry HTTP timeout must fit. |
| WP-2 | BR-002 | Paying a voided payment gives a late-payment credit (D-BILL-2). Add a `credit_days` domain function next to `proration_for`. `_settle` branches when the payment is voided. | `domain/billing.py`, `billing/service.py` (`_settle`, `_apply`), email template | the domain table tests from `03`, replay, expired case | Depends on WP-1. |
| WP-3 | SEC-001 | Refuse the sandbox Fawry URL in staging/production unless `AURA_FAWRY_ALLOW_SANDBOX=true`. | `config/settings.py` | settings unit test | Independent. |
| WP-4 | FR-001, FR-002, FR-003 | Cancel voids renewals. The cycle clears the card at the expiry of a canceled subscription. New `POST …/billing/resume`. | `billing/service.py`, `api/billing.py` | service + API tests | Depends on WP-1 (shared void helper). |

## Group 2 — Needed before GA

| WP | Requirements | Scope | Likely files | Dependencies |
|---|---|---|---|---|
| WP-5 | BR-020, BR-021, FR-020, NFR-020 | Read-only over-limit state (seats **or** storage), checked in `admit_turn`/`admit_storage`/Engineer pairing. Owner escape actions stay allowed. `/chat/plan-feedback` is metered for tokens only. Document the soft token cap. | `plans/service.py`, `domain/plans.py`, `api/v3.py`, `api/host_agent.py`, `docs/deployment/plans-and-limits.md` | none |
| WP-6 | UX-020 | Client banner for `over_seats`/`over_storage` (en/ar); localize the plan-limit text (F-18). | `aura_client/lib/core/network/aura_failure.dart`, plan page, l10n | WP-5 contract |
| WP-7 | FR-030, FR-031 | Workspace deletion with a live store subscription: pre-flight field, warning email before the cascade, audit flag. Clients show the warning. | `tenancy/service.py`, `api/workspaces.py`, client delete dialog | none |
| WP-8 | SEC-002 | Encrypt `card_token` and `customer_profile_id` (existing field-encryption pattern, cf. `tests/load/test_field_encryption_postgres.py`). Migration with backfill and downgrade. | `adapters/postgres_billing.py`, new migration | Real-Postgres verification required. |
| WP-9 | INT-050 | Google staleness via `linked_purchase_token`. | `billing/stores.py`, `adapters/google_play.py` | none |
| WP-10 | FR-040, UX-030, UX-031 | `/plans` returns prices. The client renders the catalogue, shows the price before checkout and the proration, keeps pending references visible, and adds "Restore purchases". | `api/usage.py`, `aura_client/lib/features/workspaces/**` | Contract change: older clients ignore the new fields (additive). |
| WP-11 | FR-052 | Console: payment history and a held-payments view per customer. A new read-only admin route lists a workspace's payments. | `api/billing.py`, `aura_admin/app/(console)/customers/`, mock gateway | none |
| WP-12 | — (F-21, F-24) | Store-token check covers all payable payments; admin customer routes respect the kill switch; reconcile the docs drift. | `api/billing.py`, docs | none |

## Group 3 — New features decided in the interview (larger; each needs its own design pass)

| WP | Requirements | Scope | Hard dependencies |
|---|---|---|---|
| WP-13 | BR-040, INT-040 | VAT split on receipts (`domain/billing.py`). ETA e-receipt integration: a new adapter behind a port, an async queue with retry, alerts. | **Owner:** ETA registration, tax ID, signing certificate, ETA pre-production access. Needs an ADR (new external integration, legal record). |
| WP-14 | INT-002 | First-time Fawry card capture (hosted tokenization or 3-D Secure flow). | Fawry merchant enablement, staging run (INT-001). |
| WP-15 | FR-010, BR-010, FR-011, UX-010 | 7-day Pro trial: `trialing` state, eligibility record (uid + never-paid workspace), day-5 reminder, day-7 charge, store intro-offer mapping, client trial UI. Migration for eligibility. | WP-14 for web. The owner configures the intro offers in App Store Connect and the Play Console. ADR-034 amendment. |
| WP-16 | FR-050 | Terms, privacy and refund pages on `aura_web` (CSP-compliant static pages), linked from checkout and the store listings; set the URL settings. | **Lawyer-reviewed text** (the agent drafts structure only). |

## WP-17 — Editable prices, VAT and discounts in the Admin console (D-BILL-18…25)

**Status: PROPOSED.** It needs an ADR-034 amendment, because prices move from environment configuration to
SuperAdmin-edited data. It supersedes the VAT-split part of WP-13; the ETA integration stays in WP-13.

| Part | Scope | Likely files |
|---|---|---|
| 17a Data | One migration, with a working downgrade. **New tables:** `aura_price_versions` (plan, net piastres per month, `created_at`, `created_by`, `existing_from`); `aura_vat_versions` (rate in basis points, same timing columns); `aura_sales` (plan or all, percent 1–90, `starts_at`, `ends_at`, created/cancelled by); `aura_workspace_discounts` (workspace, percent 1–90, set by/at, note). **New nullable columns on `aura_payments`:** list net, discount percent and source, net, VAT rate, VAT, so each payment keeps exactly what it got (D-BILL-19). | `alembic/versions/00NN_pricing.py`, Postgres + in-memory adapters, contract tests |
| 17b Pricing domain | A pure `quote(plan, seats, at, workspace, existing_subscriber)` returning list net, discount (the larger of sale and workspace discount, D-BILL-20), net, VAT and gross (`round_half_up`, D-BILL-23). **Version selection:** new checkouts use the newest version. An existing subscriber's renewal uses an increase only after `existing_from` (created + 30 days) and a decrease at once (D-BILL-21/22). `proration_for`, `credit_days` and renewals all price through `quote`. `AURA_PLAN_PRICES` is the fallback when no version exists. | `domain/pricing.py` (new), `billing/service.py` |
| 17c Admin API | SuperAdmin-only, idempotency-keyed, and audited: `GET/PUT /admin/pricing` (net prices, VAT); `GET/POST /admin/sales`, `POST /admin/sales/{id}/cancel`; `PUT/DELETE /admin/workspaces/{id}/discount`. Validation: discount 1–90%, sale end after start, VAT 0–100%. When a change raises existing subscribers' totals, email and in-app notice to each affected Owner. | `api/admin_pricing.py` (new), notifier, IDOR registry, contract snapshot |
| 17d Customer surface | `/plans` returns the VAT-inclusive price and any running sale (Fawry platforms). Checkout returns the net/discount/VAT breakdown. Receipts show net, discount, VAT 14% and total. Apps never show web sale prices (E-6). | `api/usage.py`, notifier |
| 17e Console | A new **Pricing** page: net prices, VAT, sales list, change history, and warnings that "store prices must be updated" (after price or VAT changes) and "store prices differ while this sale runs" (D-BILL-24). A per-customer discount control on **Customers**. Mock gateway + Playwright e2e. | `aura_admin/app/(console)/pricing/`, `customers/`, `src/lib/api.ts`, `tests/e2e/` |

**Tests owed (backend):**
- quote arithmetic: discount winner, rounding, VAT versions;
- 30-day increase rule versus immediate decrease;
- a sale window that covers renewals;
- payment snapshot columns;
- admin route authorization and validation;
- a real-Postgres migration round trip.

**Sequencing:** 17a → 17b → 17c/17d → 17e. Two PRs: backend (17a–d), then console (17e).

## Owner steps (not code)

- **O-1 prices and limits (DEFERRED).** Set `AURA_PLAN_PRICES` and `AURA_PLAN_CATALOGUE` before enabling billing.
- **Store price tiers** matching web prices (D-BILL-11).
- **Store intro offers:** 7-day trial (D-BILL-15).
- **Google Workspace SMTP relay:**
  - turn it on with authentication;
  - add SPF and DKIM for `aureon-ai.tech`;
  - set `AURA_SMTP_*` and `AURA_EMAIL_FROM` on Railway (D-BILL-14).
- **Fawry staging run** for both flows (INT-001).
- **One sandbox purchase per store**, including the trial (NFR-090).
- **ETA registration and certificate** (WP-13).
- **Legal text review** (WP-16).

## Sequencing

1. Group 1, in this order: WP-3 (independent, small); then WP-1 → WP-2 → WP-4. This is one backend PR, or two, with
   the WP-3 settings change in its own PR.
2. Group 2 packages are mostly independent. Order:
   - WP-5 must land before WP-6.
   - WP-7, WP-8 and WP-9 can run in parallel.
   - WP-10 after WP-2, because it shows credited payments.
3. The Fawry staging run (INT-001) should happen **before** WP-14 and WP-15. The `cardToken` path is still an
   assumption.
4. Group 3 needs ADRs and owner prerequisites. Do not start WP-13 or WP-15 until those exist.
5. **Enabling billing for real customers** requires:
   - every RB requirement in `03` is PASS with evidence;
   - O-1 is resolved;
   - the owner steps above are done.
