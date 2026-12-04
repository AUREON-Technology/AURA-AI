"""a SuperAdmin's per-person monthly token limit

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-02

One row per person whose monthly token allowance an operator set by hand in the console. It
replaces the plan's per-member allowance in every workspace that person works in; ``0`` means no
limit. No row: the plan decides. Keyed by the account subject, like workspace memberships.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0043"
down_revision: Union[str, None] = "0042"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_user_token_limits (
        user_id          TEXT        PRIMARY KEY CHECK (length(user_id) > 0),
        tokens_per_month BIGINT      NOT NULL CHECK (tokens_per_month >= 0),
        updated_at       TIMESTAMPTZ NOT NULL,
        updated_by       TEXT        NOT NULL
    )
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS aura_user_token_limits")
