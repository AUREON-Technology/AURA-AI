"""training datasets and learning events, outbox scope, approval and audit links

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-07

* ``aura_training_datasets`` (verified metadata; the bytes stay in object storage) and ``aura_learning_events``
  (one row per event, ``event_key`` unique: a retried event finds its existing row, which the JSON file under a
  process-local lock could not guarantee across workers).
* ``aura_event_outbox`` gains ``domain_scope`` (private or knowledge), ``entity_ref``, ``correlation_id`` and a
  generated ``state`` (``dead`` / ``claimed`` / ``pending``). Existing rows are ``private``.
* ``aura_tool_approvals`` and ``aura_approvals`` can name the audit events that requested and decided them.
  SET NULL, not CASCADE or a required key: audit rows are purged after 365 days and the approval record must
  outlive them.
* ``aura_audit_events`` gains ``workspace_id`` (no foreign key: audit evidence must outlive a workspace),
  ``request_id`` and ``archive_id`` (events tied to an archive are exempt from the 365-day purge for the
  archive's lifetime; the purge job honours it).

Everything is additive; existing rows stay valid and older gateway workers keep working. Downgrade restores
0049's schema exactly and is refused by the global downgrade guard (KAN-80) unless allowed.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0050"
down_revision: Union[str, None] = "0049"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_HEX = "'^[0-9a-f]{64}$'"

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_training_datasets (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        owner_id     TEXT        NOT NULL CHECK (length(owner_id) > 0),
        workspace_id TEXT        REFERENCES aura_workspaces (id) ON DELETE RESTRICT,
        object_key   TEXT        NOT NULL CHECK (length(object_key) > 0),
        sha256       TEXT        NOT NULL CHECK (sha256 ~ __HEX__),
        byte_size    BIGINT      NOT NULL CHECK (byte_size >= 0),
        format       TEXT        NOT NULL CHECK (length(format) > 0),
        state        TEXT        NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'verified', 'failed', 'deleted')),
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (owner_id, sha256)
    )
    """.replace("__HEX__", _HEX),
    "CREATE INDEX IF NOT EXISTS ix_aura_training_datasets_owner ON aura_training_datasets (owner_id, created_at DESC)",
    """
    CREATE TABLE IF NOT EXISTS aura_learning_events (
        id          TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        owner_id    TEXT        CHECK (owner_id IS NULL OR length(owner_id) > 0),
        dataset_id  TEXT        REFERENCES aura_training_datasets (id) ON DELETE SET NULL,
        event_key   TEXT        NOT NULL UNIQUE CHECK (length(event_key) BETWEEN 1 AND 200),
        kind        TEXT        NOT NULL CHECK (length(kind) > 0),
        payload     TEXT        NOT NULL CHECK (length(payload) > 0),
        occurred_at TIMESTAMPTZ NOT NULL,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_learning_events_owner ON aura_learning_events (owner_id, occurred_at DESC) WHERE owner_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_learning_events_dataset ON aura_learning_events (dataset_id) WHERE dataset_id IS NOT NULL",
    "ALTER TABLE aura_event_outbox ADD COLUMN IF NOT EXISTS domain_scope TEXT NOT NULL DEFAULT 'private'",
    "ALTER TABLE aura_event_outbox ADD CONSTRAINT aura_event_outbox_domain_scope_check CHECK (domain_scope IN ('private', 'knowledge'))",
    "ALTER TABLE aura_event_outbox ADD COLUMN IF NOT EXISTS entity_ref TEXT",
    "ALTER TABLE aura_event_outbox ADD COLUMN IF NOT EXISTS correlation_id TEXT",
    "ALTER TABLE aura_event_outbox ADD COLUMN IF NOT EXISTS state TEXT GENERATED ALWAYS AS (CASE WHEN dead_lettered THEN 'dead' WHEN claimed_at IS NOT NULL THEN 'claimed' ELSE 'pending' END) STORED",
    "ALTER TABLE aura_tool_approvals ADD COLUMN IF NOT EXISTS request_event_id TEXT",
    "ALTER TABLE aura_tool_approvals ADD COLUMN IF NOT EXISTS decision_event_id TEXT",
    "ALTER TABLE aura_tool_approvals ADD CONSTRAINT aura_tool_approvals_request_event_fkey FOREIGN KEY (request_event_id) REFERENCES aura_audit_events (id) ON DELETE SET NULL",
    "ALTER TABLE aura_tool_approvals ADD CONSTRAINT aura_tool_approvals_decision_event_fkey FOREIGN KEY (decision_event_id) REFERENCES aura_audit_events (id) ON DELETE SET NULL",
    "ALTER TABLE aura_approvals ADD COLUMN IF NOT EXISTS request_event_id TEXT",
    "ALTER TABLE aura_approvals ADD COLUMN IF NOT EXISTS decision_event_id TEXT",
    "ALTER TABLE aura_approvals ADD CONSTRAINT aura_approvals_request_event_fkey FOREIGN KEY (request_event_id) REFERENCES aura_audit_events (id) ON DELETE SET NULL",
    "ALTER TABLE aura_approvals ADD CONSTRAINT aura_approvals_decision_event_fkey FOREIGN KEY (decision_event_id) REFERENCES aura_audit_events (id) ON DELETE SET NULL",
    "ALTER TABLE aura_audit_events ADD COLUMN IF NOT EXISTS workspace_id TEXT",
    "ALTER TABLE aura_audit_events ADD COLUMN IF NOT EXISTS request_id TEXT",
    "ALTER TABLE aura_audit_events ADD COLUMN IF NOT EXISTS archive_id TEXT",
    "CREATE INDEX IF NOT EXISTS ix_aura_audit_events_workspace ON aura_audit_events (workspace_id, at DESC) WHERE workspace_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_audit_events_archive ON aura_audit_events (archive_id) WHERE archive_id IS NOT NULL",
    # The knowledge role records what it does; re-apply its grants when it exists.
    """
    DO $$
    BEGIN
      IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aura_knowledge_writer') THEN
        PERFORM aura_grant_knowledge_writer('aura_knowledge_writer');
      END IF;
    END $$
    """,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # The statements are inline so the global downgrade guard (KAN-80) reads them: it classifies a
    # revision from the source of downgrade() itself and cannot see a module-level constant.
    statements = (
        "DROP INDEX IF EXISTS ix_aura_audit_events_archive",
        "DROP INDEX IF EXISTS ix_aura_audit_events_workspace",
        "ALTER TABLE aura_audit_events DROP COLUMN IF EXISTS archive_id",
        "ALTER TABLE aura_audit_events DROP COLUMN IF EXISTS request_id",
        "ALTER TABLE aura_audit_events DROP COLUMN IF EXISTS workspace_id",
        "ALTER TABLE aura_approvals DROP CONSTRAINT IF EXISTS aura_approvals_decision_event_fkey",
        "ALTER TABLE aura_approvals DROP CONSTRAINT IF EXISTS aura_approvals_request_event_fkey",
        "ALTER TABLE aura_approvals DROP COLUMN IF EXISTS decision_event_id",
        "ALTER TABLE aura_approvals DROP COLUMN IF EXISTS request_event_id",
        "ALTER TABLE aura_tool_approvals DROP CONSTRAINT IF EXISTS aura_tool_approvals_decision_event_fkey",
        "ALTER TABLE aura_tool_approvals DROP CONSTRAINT IF EXISTS aura_tool_approvals_request_event_fkey",
        "ALTER TABLE aura_tool_approvals DROP COLUMN IF EXISTS decision_event_id",
        "ALTER TABLE aura_tool_approvals DROP COLUMN IF EXISTS request_event_id",
        "ALTER TABLE aura_event_outbox DROP COLUMN IF EXISTS state",
        "ALTER TABLE aura_event_outbox DROP COLUMN IF EXISTS correlation_id",
        "ALTER TABLE aura_event_outbox DROP COLUMN IF EXISTS entity_ref",
        "ALTER TABLE aura_event_outbox DROP CONSTRAINT IF EXISTS aura_event_outbox_domain_scope_check",
        "ALTER TABLE aura_event_outbox DROP COLUMN IF EXISTS domain_scope",
        "DROP TABLE IF EXISTS aura_learning_events",
        "DROP TABLE IF EXISTS aura_training_datasets",
    )
    for statement in statements:
        op.execute(statement)
