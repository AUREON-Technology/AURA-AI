# Plan: Super Admin user directory and offline-payment recording

Status: **built and tested locally, not deployed, not proven live** (2026-12-04). Owner decisions are
in section 6; section 8 says what was built and what was verified.

## 1. What the console does today

| Question | Answer | Evidence |
|---|---|---|
| Can the Super Admin see all current users? | **No.** The Users page finds one person by exact email. A person who has never signed in gets a 404. There is no list route. | `aura_backend/api/admin_platform.py:318` (`/users/lookup`), `aura_admin/app/(console)/users/page.tsx` |
| Can they change a user's plan? | **Yes**, per workspace: Users page, then "Change plan", then `PUT /admin/workspaces/{id}/plan`. The entitlement is stored with `source="manual"`, audited as `plan.set`, and takes effect on the next request. | `aura_core/api/admin_plans.py:34`, `aura_core/plans/service.py:228` |
| Can they add a customer and record a payment made outside the system? | **No.** No route creates a user, a workspace or a subscription from the console. A payment can only arrive through Fawry or a store notification. `apply_payment` hard-codes `provider="fawry"`. | `aura_core/domain/billing.py:157-182`, `aura_core/api/billing.py` |
| What happens if the operator uses "Change plan" as a workaround? | A manual plan has no expiry, no payment row, no amount and no reference, and does not appear on the Customers page. | `customers()` lists `aura_subscriptions` rows only |

## 2. Goals

1. The Super Admin can browse and search every user, then open the existing plan panel from the row.
2. The Super Admin can record "this workspace paid X outside the system" with a method, a reference and a date. The plan then behaves like a paid subscription: it appears on Customers, has a period end, and expires or goes through grace like any other.
3. Everything is audited, keyed for idempotency, and SuperAdmin-only.

## 3. Design

### Phase A: user directory (read-only, low risk)

- **API:** `GET /api/v3/admin/users?q=&limit=&after=`, SuperAdmin only, in `api/admin_platform.py` next to `lookup_user`.
  - Keyset pagination on the user's primary key. `limit` is capped at 200, and `q` is a case-insensitive prefix or substring match on email or display name.
  - Returns `email`, `subject`, `display_name`, `role` and `last_seen`.
- **Console:** the Users page gets a searchable, paged table above the email lookup. A row opens the same plan panel (`loadPlans(subject)`).
- **Batching rule:** fetch each page's workspace and plan summaries in one query, not one per row. This avoids repeating CUS-03.
- **Tests:** a backend integration test (a user and a non-SuperAdmin get 403, a paged list, a search), a Playwright case on the mock gateway, and a real-Postgres run, as CLAUDE.md asks of any Postgres-backed change.

### Phase B: record an offline payment (the core change)

**Route:** `POST /api/v3/admin/customers/{workspace_id}/record-payment`, SuperAdmin only, `dependencies=idempotent`.

Request (`extra="forbid"`):

| Field | Rule |
|---|---|
| `plan`, `seats` | validated by `plans.validate_plan` |
| `amount_piastres` | greater than 0, which the DB `CHECK` requires. It defaults to the list price from `price_for`. An amount different from the list price is allowed and is flagged in the audit detail. |
| `method` | one of `cash`, `bank_transfer`, `instapay`, `other` |
| `reference` | 1 to 200 characters, such as a receipt or transfer number |
| `paid_on` | a date, not in the future and not older than 60 days |
| `note` | optional, up to 500 characters |

**Service (`BillingService.record_offline_payment`):**

1. Take the workspace lock, as `checkout` and `extend_grace` do.
2. Refuse with 409 if an active, past-due or in-grace Apple or Google subscription holds the workspace. This is the same rule as `checkout`.
3. Build a `Payment` row with `method="OFFLINE:<method>"` and `provider_ref=reference`, then settle it through the existing `_apply` path, so the period and plan logic is not duplicated.
4. Parameterise `apply_payment` with a `provider` argument, so an offline payment creates a subscription with `provider="manual"` instead of `"fawry"`.
5. Write an audit event `billing.offline_payment_recorded` with the actor, amount, method, reference and whether the amount differed from the list price.

**Cycle changes for `provider="manual"`:**

- `_cycle_one` must not issue Fawry renewals. Add `"manual"` to the `provider not in ("apple", "google")` guards at `service.py:465` and `:497`.
- Check what the past-due notice says. It mentions a payment reference, so it probably needs an offline-specific wording.
- Expiry still downgrades the plan.
- A manual customer renews by the operator recording the next payment. That extends from `period_end`, because `apply_payment` already does this.
- The notice that tells the customer how to pay needs a decision from the owner (see section 6).

**Corrections:** `POST .../void-payment` (Phase C). It marks the offline payment `refunded`, downgrades the plan, and is audited. It is only for fixing a mistaken entry. The existing refund repair (`_end_refunded`) is Fawry-specific and would need the same generalisation.

**Migration:** none expected. `aura_subscriptions.provider` and `aura_payments.method` are free-text columns. Confirm this against the live schema before relying on it.

### Phase C: add customer from the console

A user must exist before they have a workspace. Accounts are created by signing in, and the lookup says so ("they must sign in once first"). So "add customer" is a wizard on the Customers page, not an account-creation route:

1. **Find the person:** pick them from the Phase A directory or enter an email. An unknown email shows a clear message that the person has to sign in once first.
2. **Pick the workspace:** their personal workspace, or one of their team workspaces. `GET /admin/users/{id}/plans` already lists them.
3. **Enter the payment:** plan, seats, amount, method, reference and date.
4. **Confirm by typing, then submit.** It uses the existing `ConfirmDialog`, which already carries an idempotency key, and the row then appears on the Customers list.

Pre-provisioning an account for someone who has never signed in (an invite claimed on first sign-in) is out of scope here. It is a larger change that touches auth.

### Customers page changes that ship with this

- Show `provider="manual"` as "Offline" in the "Paid through" column.
- Add a "Record payment" action on each row. It renews a manual customer and also collects from one who is past due.
- Fix CUS-01 first: show the last settled payment, because offline payments will make the column more important.
- Add English and Arabic strings, with parity, and translate the status, plan and provider values (CUS-05).

## 4. Tests (written before the code)

- **Unit:** `apply_payment` with `provider="manual"`. A first payment sets a period of one month. An early second payment extends from `period_end`. A late one starts now.
- **Unit:** the cycle issues no Fawry renewal for a manual subscription, moves it to past due, then grace, then expired, and downgrades it on expiry.
- **Integration (`test_customers_admin_api.py` style):**
  - non-SuperAdmin gets 403;
  - a future `paid_on`, an amount of 0 and an unknown plan or method each give 422;
  - a store-held workspace gives 409;
  - a keyed retry records once;
  - the audit event is written;
  - the workspace's plan changes, and the row shows on `GET /admin/customers`.
- **Console e2e (mock gateway):** the wizard end to end, the error shown in the dialog, and a retry that reuses the key.
- **Real Postgres:** the list and record paths through `alembic upgrade head` (`tests/postgres_migrations.py`).

## 5. Rollout

Railway deploys every `main` push with no CI gate, so merge only after the suites below have run locally and their counts are recorded:

- the backend `pytest` suite on the locked Python 3.11 environment;
- the admin typecheck, lint and Playwright e2e.

Update `docs/status/` and mark the feature **built, not proven** until it has been exercised on the live console. No migration means no pre-deploy step.

## 6. Owner decisions (answered 2026-12-04)

1. **Methods:** is `cash`, `bank_transfer`, `instapay`, `other` the right list?
2. **Amount:** may the operator enter any amount, or only the list price? The plan above allows any amount and flags it in the audit.
3. **Backdating:** is 60 days too long or too short?
4. **Extra approval:** should recording a payment need the console's step-up check (ADR-037), since it grants paid access without Fawry's signature? The plan assumes SuperAdmin plus audit only, as `extend-grace` does.
5. **Customer email:** should the customer get a receipt email when a payment is recorded? The plan assumes no.
6. **Past-due notice:** should offline customers get one at all, and with what wording?
7. **Pre-provisioning:** is "the customer must sign in once first" acceptable?

## 7. Order of work

1. Phase A, which is independent and read-only.
2. Phase B backend with tests, covering the `provider` parameter, the cycle guards and the route.
3. The Customers page changes, which include CUS-01.
4. Phase C wizard and the console e2e.
5. Phase C void action, then the status docs.

## 8. As built (2026-12-04)

Decisions: (1) methods are cash, bank transfer, InstaPay, **Vodafone Cash** and other; (2) any amount,
flagged in the audit when it differs from the list price; (3) 60 days of backdating; (4) **step-up
required** (a fresh sign-in, as the control center does); (5) a receipt email to the address the
operator gives; (6) offline customers get a past-due notice with offline wording; (7) **no
pre-provisioning**: for an email with no account the console offers to email them to sign in.

What exists:

- `POST /admin/customers/{workspace_id}/record-payment` (SuperAdmin + step-up + `Idempotency-Key`).
  The step-up check runs before the idempotency guard, so a refusal for a missing grant is never
  stored under the key. `BillingService.record_offline_payment` goes through the same `_apply` as a
  Fawry notification. The subscription is `provider="manual"`: the cycle never bills it, but still
  moves it through past due, grace and expired, and expiry downgrades it.
- `GET /admin/customers` also returns the sellable `plans` with list prices; its "last payment" is now
  the payment that bought the current period (audit CUS-01). Extend grace and owner cancel accept
  `manual` subscriptions.
- `GET /admin/users?q=&limit=&after=` (everyone who signed in) and `POST /admin/users/invite-signin`.
- Console: Users directory, Customers "Add customer" and per-row "Record payment", invitation for
  unknown emails; English and Arabic strings.
- No migration: `aura_subscriptions.provider` and `aura_payments.method` are free text.

Verified: new backend tests (`test_offline_payments_api.py`, `test_admin_user_directory.py`, additions
to `test_billing_notifications.py`), the opt-in real-Postgres test `tests/load/test_offline_payment_postgres.py`
(passed against PostgreSQL 16 built with `alembic upgrade head`), the console's type check, lint and
Playwright suite on the mock gateway. Not verified: the live console, a real email delivery, the
step-up popup against real Google (the mock gateway uses the dev token), and Arabic layout by eye.

Void (added 2026-12-05): `POST /admin/customers/{workspace_id}/void-payment` (SuperAdmin + step-up +
`Idempotency-Key`, body `payment_id` and a required `reason`). Only the payment holding the current
period of a `manual` subscription can be voided (a 409 otherwise, so a later period never stands on
taken-back money). The payment becomes `refunded`, the plan returns to Free and the subscription to
expired; audited as `billing.offline_payment_voided`. The Customers row shows "Void payment" while the
last payment is a paid offline one. Tested the same way as the rest (backend integration tests, console
Playwright on the mock gateway); not run against a live gateway.

Not done: a plan column in the directory (the
plan shows when a person is opened); the CUS-02..05 findings other than CUS-01.
