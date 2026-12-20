"""files attached to one chat, kept in its context (ADR-082)

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-20

``aura_chat_files``: one row per file a person attached to a chat. Only the text the reader got
out of the file is kept, never the file itself (ADR-080). Scoped by ``owner_id`` (the person) and
``session_id`` (the chat's key). Deleting the chat deletes its rows; account erasure deletes the
owner's rows (``chat_files`` step). ``storage_workspace`` is the plan workspace
whose storage meter the text was counted against, so a delete frees the same meter. Written and read only by
``aura_core/adapters/postgres_chat_files.py``.

Downgrade drops the table, which restores 0061's schema exactly. It deletes every chat file, so
the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0062"
down_revision: Union[str, None] = "0061"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_chat_files (
        id                     UUID        PRIMARY KEY,
        owner_id               TEXT        NOT NULL,
        session_id             TEXT        NOT NULL,
        name                   TEXT        NOT NULL,
        kind                   TEXT        NOT NULL,
        size_bytes             BIGINT      NOT NULL CHECK (size_bytes >= 0),
        status                 TEXT        NOT NULL,
        text                   TEXT        NOT NULL,
        notes                  JSONB       NOT NULL DEFAULT '[]'::jsonb,
        knowledge_document_id  TEXT,
        storage_workspace      TEXT,
        created_at             TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_chat_files_owner_session "
    "ON aura_chat_files (owner_id, session_id, created_at)",
)
DOWNGRADE_STATEMENTS = (
    "DROP INDEX IF EXISTS ix_aura_chat_files_owner_session",
    "DROP TABLE IF EXISTS aura_chat_files",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
