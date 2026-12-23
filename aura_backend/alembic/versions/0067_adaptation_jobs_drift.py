"""adaptation background jobs and drift findings (adaptation upgrade, tiers 2 and 4)

Revision ID: 0067
Revises: 0066
Create Date: 2026-12-21

``aura_adaptation_jobs``: one row per long piece of adaptation work (a twin snapshot, a gate run, a
drift check) that now runs in the background. ``progress`` and ``result`` are JSON the job writes
as it goes; ``updated_at`` is its heartbeat, so a job whose worker stopped is reported interrupted.

``aura_adaptation_drift``: one row per drift check that found the connected system's structure had
moved away from the twin the live blueprint was compiled from: the changes, the generated tools
they touch (and which are paused), changed documents, and what the Super Admin decided.

Both are project-scoped platform data with no owner column; ``requested_by`` and ``decided_by``
are operator subjects (``aura_core/security/owner_tables.py``). Read and written only by
``aura_core/adapters/postgres_adaptation.py``.

Additive. Downgrade drops both tables, which restores 0066's schema exactly.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0067"
down_revision: Union[str, None] = "0066"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_adaptation_jobs (
        project_id       TEXT        NOT NULL,
        id               TEXT        NOT NULL,
        kind             TEXT        NOT NULL CHECK (kind IN ('snapshot', 'evaluate', 'drift_check')),
        state            TEXT        NOT NULL CHECK (state IN ('queued', 'running', 'succeeded', 'failed',
                                                               'cancelled', 'interrupted')),
        requested_by     TEXT        NOT NULL,
        created_at       TIMESTAMPTZ NOT NULL,
        updated_at       TIMESTAMPTZ NOT NULL,
        finished_at      TIMESTAMPTZ,
        cancel_requested BOOLEAN     NOT NULL DEFAULT false,
        params           JSONB       NOT NULL DEFAULT '{}'::jsonb,
        progress         JSONB       NOT NULL DEFAULT '{}'::jsonb,
        result           JSONB,
        error            TEXT,
        PRIMARY KEY (project_id, id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_adaptation_jobs_by_kind
        ON aura_adaptation_jobs (project_id, kind, created_at DESC)
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_adaptation_drift (
        project_id       TEXT        NOT NULL,
        id               TEXT        NOT NULL,
        state            TEXT        NOT NULL CHECK (state IN ('open', 'compiled', 'dismissed', 'resolved')),
        found_at         TIMESTAMPTZ NOT NULL,
        from_twin        INTEGER     NOT NULL,
        to_twin          INTEGER     NOT NULL,
        active_version   INTEGER     NOT NULL,
        changes          JSONB       NOT NULL DEFAULT '[]'::jsonb,
        affected_tools   JSONB       NOT NULL DEFAULT '[]'::jsonb,
        documents        JSONB       NOT NULL DEFAULT '[]'::jsonb,
        decided_by       TEXT,
        decided_at       TIMESTAMPTZ,
        compiled_version INTEGER,
        PRIMARY KEY (project_id, id)
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_adaptation_drift_by_state
        ON aura_adaptation_drift (project_id, state, found_at DESC)
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_adaptation_drift",
    "DROP TABLE IF EXISTS aura_adaptation_jobs",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
