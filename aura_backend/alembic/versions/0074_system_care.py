"""system care: its schedules, runs, faults and state (ADR-093)

Revision ID: 0074
Revises: 0073
Create Date: 2027-01-01

``aura_care_schedules``: when each job runs, one row for each. ``aura_care_runs``: one row for each look, with
counts only; the partial unique index keeps one waiting or running look for each job. ``aura_care_faults``: what
was found, grouped by ``fingerprint``; ``samples`` are at most three lines with every private detail taken out
before they get here (``aura_core/care/cleaner.py``). ``aura_care_state``: small values, such as when the runner
last reported and the last map of the code.

Written and read only by ``aura_core/adapters/postgres_care_store.py``. ``requested_by``, ``decided_by`` and
``updated_by`` are the account of the SuperAdmin who pressed the button, as in the audit log.

Additive: four new tables, nothing else touched. Downgrade drops them, which restores 0073's schema exactly. It
deletes the history of runs and decisions, so the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0074"
down_revision: Union[str, None] = "0073"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_care_schedules (
        job              TEXT        PRIMARY KEY CHECK (job IN ('analysis_fix', 'upgrade_improve')),
        interval_minutes INTEGER     CHECK (interval_minutes >= 60),
        times            TEXT[]      NOT NULL DEFAULT '{}',
        weekdays         SMALLINT[]  NOT NULL DEFAULT '{}',
        timezone         TEXT        NOT NULL,
        paused           BOOLEAN     NOT NULL DEFAULT FALSE,
        next_due_at      TIMESTAMPTZ,
        updated_at       TIMESTAMPTZ NOT NULL,
        updated_by       TEXT
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_care_runs (
        id           TEXT        PRIMARY KEY,
        job          TEXT        NOT NULL CHECK (job IN ('analysis_fix', 'upgrade_improve')),
        run_trigger  TEXT        NOT NULL CHECK (run_trigger IN ('schedule', 'button')),
        state        TEXT        NOT NULL CHECK (state IN ('queued', 'running', 'succeeded', 'failed')),
        requested_at TIMESTAMPTZ NOT NULL,
        requested_by TEXT,
        started_at   TIMESTAMPTZ,
        finished_at  TIMESTAMPTZ,
        summary      JSONB       NOT NULL DEFAULT '{}'::jsonb,
        reason       TEXT
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS aura_care_runs_one_open
        ON aura_care_runs (job) WHERE state IN ('queued', 'running')
    """,
    "CREATE INDEX IF NOT EXISTS aura_care_runs_newest ON aura_care_runs (requested_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS aura_care_faults (
        id            TEXT        PRIMARY KEY,
        fingerprint   TEXT        NOT NULL UNIQUE,
        kind          TEXT        NOT NULL CHECK (kind IN ('log', 'request', 'check', 'health')),
        service       TEXT        NOT NULL,
        title         TEXT        NOT NULL,
        severity      TEXT        NOT NULL CHECK (severity IN ('critical', 'high', 'medium', 'low')),
        state         TEXT        NOT NULL CHECK (state IN ('open', 'set_aside', 'gone')),
        seen_count    BIGINT      NOT NULL,
        first_seen_at TIMESTAMPTZ NOT NULL,
        last_seen_at  TIMESTAMPTZ NOT NULL,
        updated_at    TIMESTAMPTZ NOT NULL,
        samples       TEXT[]      NOT NULL DEFAULT '{}',
        part          TEXT,
        days          JSONB       NOT NULL DEFAULT '{}'::jsonb,
        came_back     BOOLEAN     NOT NULL DEFAULT FALSE,
        reason        TEXT,
        decided_by    TEXT,
        decided_at    TIMESTAMPTZ,
        alerted_at    TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS aura_care_faults_by_state ON aura_care_faults (state, last_seen_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS aura_care_state (
        key        TEXT        PRIMARY KEY,
        value      JSONB       NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL
    )
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_care_state",
    "DROP TABLE IF EXISTS aura_care_faults",
    "DROP TABLE IF EXISTS aura_care_runs",
    "DROP TABLE IF EXISTS aura_care_schedules",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
