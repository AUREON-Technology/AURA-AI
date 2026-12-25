"""recurring schedules of unattended agent runs (KAN-284, ADR-087)

Revision ID: 0070
Revises: 0069
Create Date: 2026-12-25

``aura_agent_schedules``: one row per schedule a person put on an agent: the task prompt, an interval or a
calendar rule, a time zone and a state. It holds no grant; what a run may do is derived when it fires.
``aura_agent_schedule_occurrences``: one row per due time. Its primary key is what makes an occurrence fire
at most once. Deleting a schedule takes its occurrences. Both are a person's data: account erasure and the
data export cover them. Written and read only by ``aura_core/adapters/postgres_agent_schedules.py``.

Additive: two new tables, nothing else touched. Downgrade drops them, which restores 0069's schema exactly.
It deletes schedules, so the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0070"
down_revision: Union[str, None] = "0069"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_agent_schedules (
        id                   TEXT        PRIMARY KEY,
        owner_id             TEXT        NOT NULL,
        agent_ref            TEXT        NOT NULL,
        prompt               TEXT        NOT NULL,
        interval_minutes     INTEGER     CHECK (interval_minutes >= 60),
        times                TEXT[]      NOT NULL DEFAULT '{}',
        weekdays             SMALLINT[]  NOT NULL DEFAULT '{}',
        timezone             TEXT        NOT NULL,
        state                TEXT        NOT NULL
                             CHECK (state IN ('active', 'paused', 'auto_paused', 'ended')),
        pause_reason         TEXT,
        consecutive_failures INTEGER     NOT NULL DEFAULT 0,
        next_due_at          TIMESTAMPTZ,
        end_at               TIMESTAMPTZ,
        created_at           TIMESTAMPTZ NOT NULL,
        updated_at           TIMESTAMPTZ NOT NULL
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_agent_schedules_by_owner
        ON aura_agent_schedules (owner_id, agent_ref, created_at)
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_agent_schedules_due
        ON aura_agent_schedules (next_due_at) WHERE state = 'active'
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_agent_schedule_occurrences (
        schedule_id TEXT        NOT NULL REFERENCES aura_agent_schedules (id) ON DELETE CASCADE,
        owner_id    TEXT        NOT NULL,
        due_at      TIMESTAMPTZ NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL,
        status      TEXT        NOT NULL
                    CHECK (status IN ('claimed', 'succeeded', 'failed', 'refused', 'cancelled', 'skipped')),
        reason      TEXT,
        task_id     TEXT,
        PRIMARY KEY (schedule_id, due_at)
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_agent_schedule_occurrences",
    "DROP TABLE IF EXISTS aura_agent_schedules",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
