"""generated documents: the durable library of files the agent wrote (ADR-074)

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-10

``aura_generated_documents``: one row per document, its metadata and its bytes. ``title`` and
``content`` are sealed by ``FieldCipher`` (ADR-073's envelope) before they reach this table; the other
columns are the ones a query filters or sorts on. ``size_bytes`` is the plaintext size. No hash of the
plaintext is kept: the cipher already authenticates the bytes, and a plaintext hash in the clear would
let a dump confirm a guess at a document. Read and written only by
``aura_core/adapters/postgres_generated_documents.py``.

No foreign key on ``owner_id``: people are not rows in this database (the same as
``aura_shared_conversations.shared_by``). Deleting an account is ``delete_all_for_owner``.

Downgrade drops the table, which restores 0050's schema exactly. It deletes every stored document, so
the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0051"
down_revision: Union[str, None] = "0050"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_generated_documents (
        id           TEXT        PRIMARY KEY,
        owner_id     TEXT        NOT NULL,
        title        TEXT        NOT NULL,
        media_type   TEXT        NOT NULL,
        language     TEXT        NOT NULL,
        page_count   INTEGER     NOT NULL,
        size_bytes   INTEGER     NOT NULL,
        source_kind  TEXT        NOT NULL,
        source_id    TEXT        NOT NULL DEFAULT '',
        content      BYTEA       NOT NULL,
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT aura_generated_documents_pages CHECK (page_count >= 1),
        CONSTRAINT aura_generated_documents_size CHECK (size_bytes >= 1),
        CONSTRAINT aura_generated_documents_source CHECK (source_kind IN ('chat', 'task'))
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_generated_documents_by_owner
        ON aura_generated_documents (owner_id, created_at DESC, id DESC)
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_generated_documents",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
