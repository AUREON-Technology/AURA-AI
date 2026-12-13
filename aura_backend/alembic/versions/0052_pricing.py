"""pricing: editable prices, VAT, sales and workspace discounts (WP-17, owner decisions D-BILL-18..25)

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-11

* ``aura_price_versions`` -- every change a SuperAdmin made to a plan's net monthly price
  (``kind='plan'``) or to the VAT rate in basis points (``kind='vat'``, ``plan_id`` NULL). Rows are
  only ever added: they are the history and the input to the 30-day rule for existing subscribers
  (``existing_from``). Seeded with VAT 14% (1400), effective at once: billing has never run.
* ``aura_sales`` -- a plan-wide (or every-plan) percentage off between two instants.
* ``aura_workspace_discounts`` -- one negotiated percentage per workspace, until removed.
* ``aura_payments.pricing`` -- how each payment's amount was made (net, discount, VAT, proration),
  so a receipt or a refund is exact whatever is changed later. NULL for older payments.

Read and written only by ``aura_core/adapters/postgres_pricing.py`` and
``aura_core/adapters/postgres_billing.py``.

Downgrade drops the three tables and the column, which restores 0051's schema exactly. It deletes
the pricing history and every payment's snapshot.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0052"
down_revision: Union[str, None] = "0051"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_price_versions (
        id            BIGSERIAL   PRIMARY KEY,
        kind          TEXT        NOT NULL,
        plan_id       TEXT,
        value         BIGINT      NOT NULL,
        created_at    TIMESTAMPTZ NOT NULL,
        created_by    TEXT        NOT NULL,
        existing_from TIMESTAMPTZ NOT NULL,
        CONSTRAINT aura_price_versions_kind CHECK (kind IN ('plan', 'vat')),
        CONSTRAINT aura_price_versions_plan CHECK ((kind = 'plan') = (plan_id IS NOT NULL)),
        CONSTRAINT aura_price_versions_value CHECK (
            (kind = 'plan' AND value > 0) OR (kind = 'vat' AND value BETWEEN 0 AND 10000)),
        CONSTRAINT aura_price_versions_notice CHECK (existing_from >= created_at)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_price_versions_by_time ON aura_price_versions (created_at, id)
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_sales (
        id          TEXT        PRIMARY KEY,
        plan_id     TEXT,
        percent     INTEGER     NOT NULL,
        starts_at   TIMESTAMPTZ NOT NULL,
        ends_at     TIMESTAMPTZ NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL,
        created_by  TEXT        NOT NULL,
        canceled_at TIMESTAMPTZ,
        canceled_by TEXT,
        CONSTRAINT aura_sales_percent CHECK (percent BETWEEN 1 AND 90),
        CONSTRAINT aura_sales_window CHECK (ends_at > starts_at)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_sales_by_end ON aura_sales (ends_at)
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_workspace_discounts (
        workspace_id TEXT        PRIMARY KEY REFERENCES aura_workspaces (id) ON DELETE CASCADE,
        percent      INTEGER     NOT NULL,
        set_at       TIMESTAMPTZ NOT NULL,
        set_by       TEXT        NOT NULL,
        note         TEXT        NOT NULL DEFAULT '',
        CONSTRAINT aura_workspace_discounts_percent CHECK (percent BETWEEN 1 AND 90)
    )
    """,
    """
    ALTER TABLE aura_payments ADD COLUMN IF NOT EXISTS pricing JSONB
    """,
    """
    INSERT INTO aura_price_versions (kind, plan_id, value, created_at, created_by, existing_from)
    SELECT 'vat', NULL, 1400, now(), 'migration 0052', now()
    WHERE NOT EXISTS (SELECT 1 FROM aura_price_versions WHERE kind = 'vat')
    """,
)
DOWNGRADE_STATEMENTS = (
    "ALTER TABLE aura_payments DROP COLUMN IF EXISTS pricing",
    "DROP TABLE IF EXISTS aura_workspace_discounts",
    "DROP TABLE IF EXISTS aura_sales",
    "DROP TABLE IF EXISTS aura_price_versions",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
