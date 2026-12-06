"""billing: payers, versioned plans, payment methods, subscription history, invoices, currency evidence

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-07

Decisions this implements (unified-schema decision register):

* **Subscription history is preserved when a plan changes.** ``aura_subscriptions`` stays the *current*
  subscription (primary key ``workspace_id``, so the running gateway's ``ON CONFLICT (workspace_id)``
  upsert keeps working during a rolling deploy). ``aura_subscription_periods`` is the history: one row
  per term, with at most one open row per workspace; ``aura_subscriptions.period_id`` points at the open
  one. Each existing subscription becomes its first period.
* **Payer.** ``aura_billing_accounts`` is a person (``user_id``, an application-enforced reference) or an
  organization. Existing subscriptions get an account for the user who created their workspace.
* **Versioned plans.** ``aura_plans`` rows are immutable once inserted (a trigger refuses UPDATE): a new
  term is a new version. The migration does **not** seed plans: the catalogue lives in code
  (``aura_core/domain/plans.py``) and has no prices, so ``price_minor`` and ``currency`` are nullable and
  ``aura_subscription_periods.plan_ref`` stays NULL until the application's catalogue sync fills it.
* **Invoices for new payments, after cutover.** ``aura_invoices`` is created now, but
  ``aura_payments.invoice_required`` defaults to FALSE: nothing changes until finance confirms the
  numbering scheme and tax fields and a later step flips the default. From then on a payment with
  ``invoice_required`` must reference an invoice (CHECK). An invoice cannot be ``issued`` without a
  ``number``. Historical payments are preserved untouched.
* **Currency.** ``aura_payments.currency`` is NULL (``currency_source = 'unknown'``) for every existing
  payment: nothing records it, so it is never guessed. Only a Super Admin may attest or correct it, with
  evidence, through ``aura_payment_currency_attestations`` (append-only; a correction supersedes the
  previous row). New payments record their own currency (``currency_source = 'recorded'``).
* **Refunds** are rows (``kind = 'refund'``, ``parent_id`` -> the charge), not a status flip.

Existing rows keep working: every column is nullable or defaulted. Backfills are idempotent. Downgrade
restores 0050's schema exactly; it drops tables, so the global downgrade guard (KAN-80) refuses it unless
explicitly allowed.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0051"
down_revision: Union[str, None] = "0050"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    # A generic guard for append-only / immutable tables. Used by plans, attestations and (later) file
    # versions, claim versions and change events.
    """
    CREATE OR REPLACE FUNCTION aura_refuse_change() RETURNS trigger AS $$
    BEGIN
      RAISE EXCEPTION '% on % is not allowed: rows are immutable', TG_OP, TG_TABLE_NAME
        USING ERRCODE = 'integrity_constraint_violation';
    END $$ LANGUAGE plpgsql
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_billing_accounts (
        id                   TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        user_id              TEXT        CHECK (user_id IS NULL OR length(user_id) > 0),
        organization_id      TEXT        REFERENCES aura_organizations (id) ON DELETE RESTRICT,
        provider             TEXT        NOT NULL CHECK (length(provider) > 0),
        customer_ref_enc     TEXT,
        billing_email_enc    TEXT,
        address_enc          TEXT,
        created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
        CHECK ((user_id IS NOT NULL) <> (organization_id IS NOT NULL))
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_billing_accounts_user ON aura_billing_accounts (user_id) WHERE user_id IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_billing_accounts_org ON aura_billing_accounts (organization_id) WHERE organization_id IS NOT NULL",
    """
    CREATE TABLE IF NOT EXISTS aura_plans (
        id          TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        code        TEXT        NOT NULL CHECK (length(code) > 0),
        version     INTEGER     NOT NULL CHECK (version >= 1),
        limits_json JSONB       NOT NULL,
        price_minor BIGINT      CHECK (price_minor IS NULL OR price_minor >= 0),
        currency    TEXT        CHECK (currency IS NULL OR currency ~ '^[A-Z]{3}$'),
        "interval"  TEXT        CHECK ("interval" IS NULL OR "interval" IN ('month', 'year', 'none')),
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (code, version),
        CHECK ((price_minor IS NULL) = (currency IS NULL))
    )
    """,
    "DROP TRIGGER IF EXISTS aura_plans_immutable ON aura_plans",
    "CREATE TRIGGER aura_plans_immutable BEFORE UPDATE ON aura_plans FOR EACH ROW EXECUTE FUNCTION aura_refuse_change()",
    """
    CREATE TABLE IF NOT EXISTS aura_payment_methods (
        id                       TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        account_id               TEXT        NOT NULL REFERENCES aura_billing_accounts (id) ON DELETE RESTRICT,
        provider_method_ref_enc  TEXT        NOT NULL CHECK (length(provider_method_ref_enc) > 0),
        display_hint_enc         TEXT,
        status                   TEXT        NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired', 'revoked')),
        created_at               TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_payment_methods_account ON aura_payment_methods (account_id, status)",
    """
    CREATE TABLE IF NOT EXISTS aura_subscription_periods (
        id            TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        workspace_id  TEXT        NOT NULL REFERENCES aura_workspaces (id) ON DELETE RESTRICT,
        account_id    TEXT        NOT NULL REFERENCES aura_billing_accounts (id) ON DELETE RESTRICT,
        plan_id       TEXT        NOT NULL CHECK (length(plan_id) > 0),
        plan_ref      TEXT        REFERENCES aura_plans (id) ON DELETE RESTRICT,
        seats         INTEGER     NOT NULL CHECK (seats >= 1),
        status        TEXT        NOT NULL CHECK (status IN ('pending', 'active', 'past_due', 'grace', 'canceled', 'expired')),
        provider      TEXT        NOT NULL,
        starts_at     TIMESTAMPTZ NOT NULL,
        ends_at       TIMESTAMPTZ,
        closed_reason TEXT        CHECK (closed_reason IS NULL OR closed_reason IN ('plan_changed', 'canceled', 'expired', 'replaced')),
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        CHECK (ends_at IS NULL OR ends_at >= starts_at),
        CHECK ((ends_at IS NULL) = (closed_reason IS NULL))
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_subscription_periods_open ON aura_subscription_periods (workspace_id) WHERE ends_at IS NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_subscription_periods_workspace ON aura_subscription_periods (workspace_id, starts_at DESC)",
    "ALTER TABLE aura_subscriptions ADD COLUMN IF NOT EXISTS period_id TEXT",
    "ALTER TABLE aura_subscriptions ADD CONSTRAINT aura_subscriptions_period_id_fkey FOREIGN KEY (period_id) REFERENCES aura_subscription_periods (id) ON DELETE RESTRICT",
    # Backfill: a payer per workspace creator, the current subscription as its first period. Idempotent.
    """
    INSERT INTO aura_billing_accounts (id, user_id, provider)
    SELECT 'acct_' || substr(md5(w.created_by), 1, 24), w.created_by, min(s.provider)
    FROM aura_subscriptions s JOIN aura_workspaces w ON w.id = s.workspace_id
    GROUP BY w.created_by
    ON CONFLICT DO NOTHING
    """,
    """
    INSERT INTO aura_subscription_periods
        (id, workspace_id, account_id, plan_id, seats, status, provider, starts_at)
    SELECT 'per_' || s.workspace_id || '_1', s.workspace_id, 'acct_' || substr(md5(w.created_by), 1, 24),
           s.plan_id, s.seats, s.status, s.provider, s.period_start
    FROM aura_subscriptions s JOIN aura_workspaces w ON w.id = s.workspace_id
    ON CONFLICT (id) DO NOTHING
    """,
    "UPDATE aura_subscriptions SET period_id = 'per_' || workspace_id || '_1' WHERE period_id IS NULL",
    """
    CREATE TABLE IF NOT EXISTS aura_invoices (
        id             TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        period_id      TEXT        NOT NULL REFERENCES aura_subscription_periods (id) ON DELETE RESTRICT,
        number         TEXT        UNIQUE CHECK (number IS NULL OR length(number) > 0),
        status         TEXT        NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'issued', 'paid', 'void')),
        issued_at      TIMESTAMPTZ,
        currency       TEXT        NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
        subtotal_minor BIGINT      NOT NULL CHECK (subtotal_minor >= 0),
        tax_minor      BIGINT      NOT NULL DEFAULT 0 CHECK (tax_minor >= 0),
        total_minor    BIGINT      NOT NULL CHECK (total_minor >= 0),
        tax_details    JSONB       NOT NULL DEFAULT '{}'::jsonb,
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
        CHECK (total_minor = subtotal_minor + tax_minor),
        CHECK (status NOT IN ('issued', 'paid') OR (number IS NOT NULL AND issued_at IS NOT NULL))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_invoices_period ON aura_invoices (period_id, created_at DESC)",
    # payments: currency (never guessed), refunds as rows, invoice link (required only after cutover)
    "ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS currency TEXT",
    "ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS currency_source TEXT NOT NULL DEFAULT 'unknown'",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_currency_format CHECK (currency IS NULL OR currency ~ '^[A-Z]{3}$')",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_currency_source_check CHECK (currency_source IN ('unknown', 'recorded', 'attested'))",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_currency_known CHECK ((currency IS NULL) = (currency_source = 'unknown'))",
    "ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'charge'",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_kind_check CHECK (kind IN ('charge', 'refund'))",
    "ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS parent_id TEXT",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_parent_id_fkey FOREIGN KEY (parent_id) REFERENCES aura_payments (id) ON DELETE RESTRICT",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_refund_parent CHECK ((kind = 'refund') = (parent_id IS NOT NULL))",
    "ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS invoice_id TEXT",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_invoice_id_fkey FOREIGN KEY (invoice_id) REFERENCES aura_invoices (id) ON DELETE RESTRICT",
    "ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS invoice_required BOOLEAN NOT NULL DEFAULT FALSE",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_invoice_required CHECK (NOT invoice_required OR invoice_id IS NOT NULL)",
    "ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS method_id TEXT",
    "ALTER TABLE aura_payments ADD CONSTRAINT aura_payments_method_id_fkey FOREIGN KEY (method_id) REFERENCES aura_payment_methods (id) ON DELETE RESTRICT",
    "CREATE INDEX IF NOT EXISTS ix_aura_payments_parent ON aura_payments (parent_id) WHERE parent_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_payments_invoice ON aura_payments (invoice_id) WHERE invoice_id IS NOT NULL",
    """
    CREATE TABLE IF NOT EXISTS aura_payment_currency_attestations (
        id              TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        payment_id      TEXT        NOT NULL REFERENCES aura_payments (id) ON DELETE RESTRICT,
        currency        TEXT        NOT NULL CHECK (currency ~ '^[A-Z]{3}$'),
        evidence_kind   TEXT        NOT NULL CHECK (evidence_kind IN ('provider_settlement', 'bank_transaction', 'finance_document')),
        evidence_ref    TEXT        NOT NULL CHECK (length(evidence_ref) > 0),
        evidence_object_key TEXT,
        evidence_sha256 TEXT        CHECK (evidence_sha256 IS NULL OR evidence_sha256 ~ '^[0-9a-f]{64}$'),
        attested_by     TEXT        NOT NULL CHECK (length(attested_by) > 0),
        attested_role   TEXT        NOT NULL CHECK (attested_role = 'SuperAdmin'),
        attested_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
        supersedes_id   TEXT        UNIQUE REFERENCES aura_payment_currency_attestations (id) ON DELETE RESTRICT,
        audit_event_id  TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_currency_attestations_payment ON aura_payment_currency_attestations (payment_id, attested_at)",
    "DROP TRIGGER IF EXISTS aura_currency_attestations_append_only ON aura_payment_currency_attestations",
    "CREATE TRIGGER aura_currency_attestations_append_only BEFORE UPDATE OR DELETE ON aura_payment_currency_attestations FOR EACH ROW EXECUTE FUNCTION aura_refuse_change()",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # The statements are inline so the global downgrade guard (KAN-80) reads them: it classifies a
    # revision from the source of downgrade() itself and cannot see a module-level constant.
    statements = (
        "DROP TRIGGER IF EXISTS aura_currency_attestations_append_only ON aura_payment_currency_attestations",
        "DROP TABLE IF EXISTS aura_payment_currency_attestations",
        "DROP INDEX IF EXISTS ix_aura_payments_invoice",
        "DROP INDEX IF EXISTS ix_aura_payments_parent",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_method_id_fkey",
        "ALTER TABLE aura_payments DROP COLUMN IF EXISTS method_id",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_invoice_required",
        "ALTER TABLE aura_payments DROP COLUMN IF EXISTS invoice_required",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_invoice_id_fkey",
        "ALTER TABLE aura_payments DROP COLUMN IF EXISTS invoice_id",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_refund_parent",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_parent_id_fkey",
        "ALTER TABLE aura_payments DROP COLUMN IF EXISTS parent_id",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_kind_check",
        "ALTER TABLE aura_payments DROP COLUMN IF EXISTS kind",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_currency_known",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_currency_source_check",
        "ALTER TABLE aura_payments DROP CONSTRAINT IF EXISTS aura_payments_currency_format",
        "ALTER TABLE aura_payments DROP COLUMN IF EXISTS currency_source",
        "ALTER TABLE aura_payments DROP COLUMN IF EXISTS currency",
        "DROP TABLE IF EXISTS aura_invoices",
        "ALTER TABLE aura_subscriptions DROP CONSTRAINT IF EXISTS aura_subscriptions_period_id_fkey",
        "ALTER TABLE aura_subscriptions DROP COLUMN IF EXISTS period_id",
        "DROP TABLE IF EXISTS aura_subscription_periods",
        "DROP TABLE IF EXISTS aura_payment_methods",
        "DROP TRIGGER IF EXISTS aura_plans_immutable ON aura_plans",
        "DROP TABLE IF EXISTS aura_plans",
        "DROP TABLE IF EXISTS aura_billing_accounts",
        "DROP FUNCTION IF EXISTS aura_refuse_change()",
    )
    for statement in statements:
        op.execute(statement)
