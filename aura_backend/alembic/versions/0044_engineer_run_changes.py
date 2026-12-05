"""engineer runs: the file a change touched, its line counts and a small diff

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-05

Written by ``aura_core/adapters/postgres_engineer_runs.py`` (no DDL of its own, CB-20). Four
nullable columns on ``aura_engineer_runs``; nothing existing is touched, so every old row reads as
"no change recorded". ``lines_removed`` is NULL when the tool could not read the previous content
(unknown, not zero). ``change_diff`` is a capped unified diff of what the call was given.

Downgrade drops the four columns.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0044"
down_revision: Union[str, None] = "0043"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS path TEXT NULL")
    op.execute("ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS lines_added INTEGER NULL")
    op.execute("ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS lines_removed INTEGER NULL")
    op.execute("ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS change_diff TEXT NULL")


def downgrade() -> None:
    op.execute("ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS change_diff")
    op.execute("ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS lines_removed")
    op.execute("ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS lines_added")
    op.execute("ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS path")
