"""per-plan daily, hourly and monthly limits set in the console (2026-12-20)

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-20

``aura_plan_limits``: one row per plan a SuperAdmin gave its own limits on the console's Plan limits
page. Each column replaces the catalogue's figure for that plan (``AURA_PLAN_CATALOGUE`` or the
built-in placeholders); deleting the row returns the plan to the catalogue. 0 means "no limit" for
that window. Operator configuration, not a person's data: ``updated_by`` is an opaque operator subject
and account erasure leaves the table alone. Written and read only by
``aura_core/adapters/postgres_plans.py``.

No usage counter changes: the hour (``2026-12-20T14``) and day (``2026-12-20``) counts live in the
existing ``aura_usage_counters`` under their own period text.

Downgrade drops the table, which restores 0061's schema exactly. It deletes the limits, so the
destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0062"
down_revision: Union[str, None] = "0061"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_plan_limits (
        plan_id                    TEXT        PRIMARY KEY,
        messages_per_day           INTEGER     NOT NULL CHECK (messages_per_day >= 0),
        hour_share_percent         INTEGER     NOT NULL CHECK (hour_share_percent BETWEEN 0 AND 100),
        tokens_per_user_per_day    BIGINT      NOT NULL CHECK (tokens_per_user_per_day >= 0),
        messages_per_month         INTEGER     NOT NULL CHECK (messages_per_month >= 0),
        tokens_per_user_per_month  BIGINT      NOT NULL CHECK (tokens_per_user_per_month >= 0),
        updated_at                 TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_by                 TEXT        NOT NULL
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_plan_limits",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
