"""a plan's own coding tokens, set in the console (2026-12-28)

Revision ID: 0072
Revises: 0071
Create Date: 2026-12-28

``aura_plan_limits.coding_tokens_per_user_per_month``: how many tokens each member may use a month in
Engineer turns, counted apart from chat (docs/plans/usable-plan-limits_plan.md). NULL, which every existing
row gets, means coding counts with the chat tokens, as before; 0 means its own count with no limit.

Additive. Downgrade drops the column, which restores 0071's schema exactly; the figures go with it.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0072"
down_revision: Union[str, None] = "0071"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_plan_limits ADD COLUMN IF NOT EXISTS coding_tokens_per_user_per_month BIGINT "
    "CHECK (coding_tokens_per_user_per_month >= 0)",
)
DOWNGRADE_STATEMENTS = (
    "ALTER TABLE aura_plan_limits DROP COLUMN IF EXISTS coding_tokens_per_user_per_month",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
