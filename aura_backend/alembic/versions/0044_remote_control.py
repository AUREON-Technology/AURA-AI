"""remote control: phone <-> desktop IDE links, and what the IDE publishes for the phone

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-05

Read and written by ``aura_core/adapters/postgres_remote_control.py``, which issues no DDL (CB-20).
See ``aura_core/domain/remote.py`` and ``docs/superpowers/specs/2026-12-05-ide-backend-api-contract.md``.

* ``aura_remote_keys`` -- a phone's pairing key (six characters, ten minutes, single use).
* ``aura_remote_attempts`` -- wrong-key attempts, for the per-account rate limit.
* ``aura_remote_links`` -- one phone <-> one desktop. Everything below hangs off it with
  ``ON DELETE CASCADE``, so revoking a link removes the sessions, events, files and commands.
* ``aura_remote_projects`` / ``aura_remote_sessions`` -- what the IDE reports.
* ``aura_remote_events`` / ``aura_remote_files`` / ``aura_remote_commands`` -- the session's feed, the
  latest state of each file it changed, and what the phone sent back. ``last_seq`` / ``last_cmd_seq``
  on the session row hand out sequence numbers.

New tables only; nothing existing is touched. Downgrade drops them, children first.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0044"
down_revision: Union[str, None] = "0043"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_keys (
        pairing_id  TEXT        PRIMARY KEY CHECK (length(pairing_id) BETWEEN 1 AND 100),
        owner_id    TEXT        NOT NULL CHECK (length(owner_id) > 0),
        key         TEXT        NOT NULL CHECK (length(key) = 6),
        status      TEXT        NOT NULL CHECK (status IN ('pending', 'linked', 'cancelled')),
        link_id     TEXT,
        phone_name  TEXT        CHECK (phone_name IS NULL OR length(phone_name) <= 100),
        created_at  TIMESTAMPTZ NOT NULL,
        expires_at  TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_remote_keys_owner_pending ON aura_remote_keys (owner_id, key) WHERE status = 'pending'",
    "CREATE INDEX IF NOT EXISTS ix_aura_remote_keys_owner_created ON aura_remote_keys (owner_id, created_at)",
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_attempts (
        owner_id  TEXT        NOT NULL CHECK (length(owner_id) > 0),
        at        TIMESTAMPTZ NOT NULL
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_remote_attempts_owner_at ON aura_remote_attempts (owner_id, at)",
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_links (
        link_id               TEXT        PRIMARY KEY CHECK (length(link_id) BETWEEN 1 AND 100),
        owner_id              TEXT        NOT NULL CHECK (length(owner_id) > 0),
        device_name           TEXT        NOT NULL CHECK (length(device_name) BETWEEN 1 AND 100),
        platform              TEXT,
        phone_name            TEXT        CHECK (phone_name IS NULL OR length(phone_name) <= 100),
        daemon_device_id      TEXT,
        created_at            TIMESTAMPTZ NOT NULL,
        desktop_seen_at       TIMESTAMPTZ,
        phone_seen_at         TIMESTAMPTZ,
        idle_timeout_minutes  INTEGER     CHECK (idle_timeout_minutes IS NULL OR idle_timeout_minutes BETWEEN 1 AND 1440)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_remote_links_owner ON aura_remote_links (owner_id, created_at DESC)",
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_projects (
        owner_id    TEXT        NOT NULL,
        link_id     TEXT        NOT NULL REFERENCES aura_remote_links (link_id) ON DELETE CASCADE,
        project_id  TEXT        NOT NULL CHECK (length(project_id) BETWEEN 1 AND 64),
        name        TEXT        NOT NULL CHECK (length(name) BETWEEN 1 AND 200),
        file_count  INTEGER     CHECK (file_count IS NULL OR file_count >= 0),
        branch      TEXT        CHECK (branch IS NULL OR length(branch) <= 200),
        updated_at  TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (owner_id, link_id, project_id)
    )
    """,
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_sessions (
        owner_id      TEXT        NOT NULL,
        session_id    TEXT        NOT NULL CHECK (length(session_id) BETWEEN 1 AND 64),
        link_id       TEXT        NOT NULL REFERENCES aura_remote_links (link_id) ON DELETE CASCADE,
        project_id    TEXT        NOT NULL,
        title         TEXT        NOT NULL CHECK (length(title) <= 300),
        status        TEXT        NOT NULL CHECK (status IN ('running', 'waiting_approval', 'done', 'failed')),
        created_at    TIMESTAMPTZ NOT NULL,
        updated_at    TIMESTAMPTZ NOT NULL,
        last_seq      INTEGER     NOT NULL DEFAULT 0,
        last_cmd_seq  INTEGER     NOT NULL DEFAULT 0,
        PRIMARY KEY (owner_id, session_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_remote_sessions_owner_updated ON aura_remote_sessions (owner_id, updated_at DESC)",
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_events (
        owner_id    TEXT        NOT NULL,
        session_id  TEXT        NOT NULL,
        seq         INTEGER     NOT NULL,
        at          TIMESTAMPTZ NOT NULL,
        kind        TEXT        NOT NULL,
        role        TEXT,
        text        TEXT        NOT NULL DEFAULT '',
        blocks      JSONB       NOT NULL DEFAULT '[]'::jsonb,
        file        JSONB,
        PRIMARY KEY (owner_id, session_id, seq),
        FOREIGN KEY (owner_id, session_id) REFERENCES aura_remote_sessions (owner_id, session_id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_files (
        owner_id    TEXT        NOT NULL,
        session_id  TEXT        NOT NULL,
        path        TEXT        NOT NULL CHECK (length(path) BETWEEN 1 AND 1024),
        added       INTEGER     NOT NULL DEFAULT 0,
        removed     INTEGER     NOT NULL DEFAULT 0,
        diff        TEXT        NOT NULL DEFAULT '',
        content     TEXT,
        truncated   BOOLEAN     NOT NULL DEFAULT FALSE,
        changed_at  TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (owner_id, session_id, path),
        FOREIGN KEY (owner_id, session_id) REFERENCES aura_remote_sessions (owner_id, session_id) ON DELETE CASCADE
    )
    """,
    r"""
    CREATE TABLE IF NOT EXISTS aura_remote_commands (
        owner_id    TEXT        NOT NULL,
        session_id  TEXT        NOT NULL,
        seq         INTEGER     NOT NULL,
        command_id  TEXT        NOT NULL,
        kind        TEXT        NOT NULL CHECK (kind IN ('message', 'stop')),
        text        TEXT        NOT NULL DEFAULT '',
        at          TIMESTAMPTZ NOT NULL,
        PRIMARY KEY (owner_id, session_id, seq),
        FOREIGN KEY (owner_id, session_id) REFERENCES aura_remote_sessions (owner_id, session_id) ON DELETE CASCADE
    )
    """,
)

DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_remote_commands",
    "DROP TABLE IF EXISTS aura_remote_files",
    "DROP TABLE IF EXISTS aura_remote_events",
    "DROP TABLE IF EXISTS aura_remote_sessions",
    "DROP TABLE IF EXISTS aura_remote_projects",
    "DROP TABLE IF EXISTS aura_remote_links",
    "DROP TABLE IF EXISTS aura_remote_attempts",
    "DROP TABLE IF EXISTS aura_remote_keys",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
