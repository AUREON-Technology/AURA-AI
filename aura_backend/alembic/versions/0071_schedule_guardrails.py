"""scheduled-run guardrails (KAN-284 8d, ADR-087 sections 4 and 6)

Revision ID: 0071
Revises: 0070
Create Date: 2026-12-25

``aura_agent_runs.tainted_preapproved_calls``: how many calls a pre-approval let through although the run had
read outside content. A partial index over the occurrences still ``claimed``, which the gateway reads every
tick to settle them.

Additive. Downgrade drops the column and the index, which restores 0070's schema exactly; the counts go with
the column.
"""
from typing import Sequence, Union

from alembic import op
from infrastructure.db.migration_safety import create_index_concurrently, drop_index_concurrently

revision: str = "0071"
down_revision: Union[str, None] = "0070"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_agent_runs ADD COLUMN IF NOT EXISTS tainted_preapproved_calls INTEGER NOT NULL DEFAULT 0",
)
DOWNGRADE_STATEMENTS = (
    "ALTER TABLE aura_agent_runs DROP COLUMN IF EXISTS tainted_preapproved_calls",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)
    # Outside the transaction, so the previous release keeps claiming occurrences while it builds.
    create_index_concurrently("aura_agent_schedule_occurrences_open", "aura_agent_schedule_occurrences",
                              ("created_at", "schedule_id", "due_at"), where="status = 'claimed'")


def downgrade() -> None:
    drop_index_concurrently("aura_agent_schedule_occurrences_open")
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
