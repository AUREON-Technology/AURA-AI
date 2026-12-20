"""per-plan daily tool caps set in the console (WP-TL-08)

Revision ID: 0061
Revises: 0060
Create Date: 2026-12-20

``aura_plan_tool_caps``: one row per (plan, tool) a SuperAdmin gave a daily per-person cap in the console.
It overrides the catalogue's ``tool_daily_calls`` and the operator-wide ``AURA_TOOLS_DAILY_CAPS``;
``calls = 0`` means "no cap on this plan". Operator configuration, not a person's data: ``updated_by`` is an
opaque operator subject and account erasure leaves the table alone. Written and read only by
``aura_core/adapters/postgres_plans.py``.

Downgrade drops the table, which restores 0060's schema exactly. It deletes the caps, so the
destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0061"
down_revision: Union[str, None] = "0060"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_plan_tool_caps (
        plan_id     TEXT        NOT NULL,
        tool        TEXT        NOT NULL,
        calls       INTEGER     NOT NULL CHECK (calls >= 0),
        updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_by  TEXT        NOT NULL,
        PRIMARY KEY (plan_id, tool)
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_plan_tool_caps",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
