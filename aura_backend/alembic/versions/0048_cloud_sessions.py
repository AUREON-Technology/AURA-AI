"""cloud sessions: a server-side record bound to one GitHub repository (ADR-072, WP-03)

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-06

One new table, ``aura_cloud_sessions`` (a separate table on purpose, ADR-072 decision 1: the
``aura_remote_*`` rows hang off a desktop device link and are cascade-deleted with it).

* ``payload`` is JSONB holding ``{"_aura_enc": "aura-enc:v1:..."}`` -- title, text, output and events,
  sealed by the application with ``AURA_DATA_ENCRYPTION_KEYS`` and bound to the row's owner and id.
  The database never holds those in the clear once a key is configured, and never holds the key.
* The partial unique index is the **one open session per (owner, repository)** rule, enforced by the
  database, not by a check: ``archived_at IS NULL`` rows only, and ``lower(repo)`` because GitHub
  names are case-insensitive.
* ``last_activity_at`` is the retention clock (30 days, ADR-072 decision 4); the purge job is a
  later work package, the index is here so it does not scan.

Downgrade drops the table, restoring 0047's schema exactly.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0048"
down_revision: Union[str, None] = "0047"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_cloud_sessions (
        owner_id         TEXT        NOT NULL CHECK (length(owner_id) > 0),
        session_id       TEXT        NOT NULL CHECK (length(session_id) > 0),
        repo             TEXT        NOT NULL CHECK (length(repo) > 0),
        status           TEXT        NOT NULL CHECK (status IN
                             ('running', 'waiting_approval', 'done', 'failed', 'stopped', 'expired')),
        payload          JSONB       NOT NULL DEFAULT '{}'::jsonb,
        created_at       TIMESTAMPTZ NOT NULL,
        updated_at       TIMESTAMPTZ NOT NULL,
        last_activity_at TIMESTAMPTZ NOT NULL,
        archived_at      TIMESTAMPTZ,
        PRIMARY KEY (owner_id, session_id)
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_aura_cloud_sessions_open_repo "
    "ON aura_cloud_sessions (owner_id, lower(repo)) WHERE archived_at IS NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_cloud_sessions_owner_activity "
    "ON aura_cloud_sessions (owner_id, last_activity_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_aura_cloud_sessions_activity ON aura_cloud_sessions (last_activity_at)",
)

DOWNGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS ix_aura_cloud_sessions_activity",
    "DROP INDEX IF EXISTS ix_aura_cloud_sessions_owner_activity",
    "DROP INDEX IF EXISTS ux_aura_cloud_sessions_open_repo",
    "DROP TABLE IF EXISTS aura_cloud_sessions",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
