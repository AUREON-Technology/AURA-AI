"""engineer runs: index on (created_at, id) for the operator console's cross-user window

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-09

ENG-A01 added ``GET /api/v3/admin/engineer/activity``, whose read
(``PostgresEngineerRunStore.list_recent_across_users``) is

    SELECT ... FROM aura_engineer_runs WHERE created_at >= $1
    ORDER BY created_at DESC, id DESC LIMIT $2

Every earlier read is per user, so the only index was ``(user_id, created_at)``
(``ix_aura_engineer_runs_user_created``, 0016), and this query scanned and sorted the whole table.
A btree on ``(created_at, id)`` serves the range and, read backwards, the order and the limit.

A plain ``CREATE INDEX``, like every other revision here: Alembic runs each revision in a
transaction, where ``CONCURRENTLY`` is not allowed. It holds a lock that blocks writes to this
table while it builds; the table is one row per Engineer tool call, so that is brief.

Downgrade drops the index and nothing else, which restores 0049's schema exactly. No rows change.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0050"
down_revision: Union[str, None] = "0049"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "CREATE INDEX IF NOT EXISTS ix_aura_engineer_runs_created ON aura_engineer_runs (created_at, id)",
)
DOWNGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS ix_aura_engineer_runs_created",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
