"""per-agent tool pre-approvals (WP-TL-03, ADR-077)

Revision ID: 0059
Revises: 0058
Create Date: 2026-12-17

``aura_tool_preapprovals``: one row per standing approval of one named tool for one agent, by the person who
owns the agent. Nothing reads it to decide a call yet: the policy branch that would honour it on a tainted
unattended run is written only once ADR-077 is Accepted (SEC-TL-07). Written and read only by
``aura_core/adapters/postgres_tool_preapprovals.py``.

A revoked approval keeps its row (``revoked_at``) so the audit trail stays readable; the partial unique
index allows only one *active* row per (owner, agent, tool), and approving again after a revoke is a new row.
``owner_id`` is the person's id with no foreign key (people are not rows in this database); account erasure
deletes by owner. ``agent_ref`` is a built-in persona id or the id of one of the owner's own agents.

Downgrade drops the table, which restores 0058's schema exactly. It deletes the approvals, so the
destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0059"
down_revision: Union[str, None] = "0058"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_tool_preapprovals (
        id           TEXT        PRIMARY KEY,
        owner_id     TEXT        NOT NULL,
        agent_ref    TEXT        NOT NULL,
        tool         TEXT        NOT NULL,
        approved_by  TEXT        NOT NULL,
        approved_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        revoked_at   TIMESTAMPTZ,
        CONSTRAINT aura_tool_preapprovals_revoked CHECK (revoked_at IS NULL OR revoked_at >= approved_at)
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS aura_tool_preapprovals_one_active
        ON aura_tool_preapprovals (owner_id, agent_ref, tool) WHERE revoked_at IS NULL
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_tool_preapprovals_by_agent
        ON aura_tool_preapprovals (owner_id, agent_ref, approved_at DESC)
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_tool_preapprovals",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
