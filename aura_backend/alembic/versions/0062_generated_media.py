"""generated media: more file types, previews and expiry for made files; file reports (ADR-084)

Revision ID: 0062
Revises: 0061
Create Date: 2026-12-20

``aura_generated_documents`` (0051) now holds every file a chat turn makes: documents, sheets,
Markdown, charts, images and short videos. New columns:

- ``kind``: what the file is for the person (document, sheet, text, chart, image, video). Existing
  rows are PDFs, so the default ``document`` is right for them.
- ``width``, ``height``, ``duration_ms``: for images, charts and videos.
- ``ai_generated``: made by an image model; the app shows an "AI-made" badge.
- ``expires_at``: when a file kept for a limited time (Free) is removed by the purge task.
- ``preview``: a sealed PNG thumbnail (at most 512 KB), or NULL.

``aura_generated_file_reports``: a person reporting a made file, or a safety refusal recorded for the
super admin. ``reason`` is sealed by ``FieldCipher``. Read and written only by
``aura_core/adapters/postgres_generated_documents.py``.

Additive. Downgrade drops the new table and columns, which restores 0061's schema exactly; it deletes
previews, reports and expiry, so the destructive-downgrade guard applies.
"""
from typing import Sequence, Union

from alembic import op

from infrastructure.db.migration_safety import create_index_concurrently, drop_index_concurrently

revision: str = "0062"
down_revision: Union[str, None] = "0061"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS = (
    "ALTER TABLE aura_generated_documents ADD COLUMN IF NOT EXISTS kind TEXT NOT NULL DEFAULT 'document'",
    "ALTER TABLE aura_generated_documents ADD COLUMN IF NOT EXISTS width INTEGER",
    "ALTER TABLE aura_generated_documents ADD COLUMN IF NOT EXISTS height INTEGER",
    "ALTER TABLE aura_generated_documents ADD COLUMN IF NOT EXISTS duration_ms INTEGER",
    "ALTER TABLE aura_generated_documents ADD COLUMN IF NOT EXISTS ai_generated BOOLEAN NOT NULL DEFAULT false",
    "ALTER TABLE aura_generated_documents ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ",
    "ALTER TABLE aura_generated_documents ADD COLUMN IF NOT EXISTS preview BYTEA",
    """
    ALTER TABLE aura_generated_documents ADD CONSTRAINT aura_generated_documents_kind
        CHECK (kind IN ('document', 'sheet', 'text', 'chart', 'image', 'video')) NOT VALID
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_generated_file_reports (
        id           TEXT        PRIMARY KEY,
        owner_id     TEXT        NOT NULL,
        document_id  TEXT        NOT NULL,
        kind         TEXT        NOT NULL,
        reason       TEXT        NOT NULL DEFAULT '',
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
        CONSTRAINT aura_generated_file_reports_kind CHECK (kind IN ('report', 'refusal'))
    )
    """,
    """
    CREATE INDEX IF NOT EXISTS aura_generated_file_reports_by_time
        ON aura_generated_file_reports (created_at DESC, id DESC)
    """,
)
DOWNGRADE_STATEMENTS = (
    "DROP TABLE IF EXISTS aura_generated_file_reports",
    "ALTER TABLE aura_generated_documents DROP CONSTRAINT IF EXISTS aura_generated_documents_kind",
    "ALTER TABLE aura_generated_documents DROP COLUMN IF EXISTS preview",
    "ALTER TABLE aura_generated_documents DROP COLUMN IF EXISTS expires_at",
    "ALTER TABLE aura_generated_documents DROP COLUMN IF EXISTS ai_generated",
    "ALTER TABLE aura_generated_documents DROP COLUMN IF EXISTS duration_ms",
    "ALTER TABLE aura_generated_documents DROP COLUMN IF EXISTS height",
    "ALTER TABLE aura_generated_documents DROP COLUMN IF EXISTS width",
    "ALTER TABLE aura_generated_documents DROP COLUMN IF EXISTS kind",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)
    # Outside the transaction, so the previous release keeps writing while it builds. Existing rows
    # are all PDFs ('document'), which is why the CHECK above is added NOT VALID: no table scan.
    create_index_concurrently("aura_generated_documents_by_expiry", "aura_generated_documents",
                              ("expires_at",), where="expires_at IS NOT NULL")


def downgrade() -> None:
    drop_index_concurrently("aura_generated_documents_by_expiry")
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(statement)
