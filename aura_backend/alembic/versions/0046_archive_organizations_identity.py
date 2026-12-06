"""archive model, organizations, and the identity changes that make deleting an account recoverable

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-07

Decisions this implements (the unified-schema decision register, docs/architecture/unified-schema/):

* **Archive, not erasure.** Deleting a workspace or an account, and withdrawing an AI memory, now
  archive the records. ``aura_archives`` is the manifest; ``aura_archive_objects`` lists the S3
  objects an archive covers; ``aura_archive_requests`` is the only way back (requester, approver,
  reason, scope, outcome); ``aura_archive_holds`` blocks any future deletion of a held record.
  ``aura_archive_requests.kind`` only allows ``'restore'``: permanent erasure is **not enabled**
  and needs an approved policy plus a later migration that widens the CHECK.
* **Organizations.** ``aura_organizations`` and ``aura_organization_members``; a workspace is
  independent or belongs to one organization (``aura_workspaces.organization_id``).
* **Identity.** ``users.auth_subject`` stays the globally unique, never reused *internal owner key*.
  ``users.idp_subject`` is the identity provider's subject. A deleted account keeps its owner key, so
  a fresh account for the same login gets a new key and cannot resolve the archived records.
  ``users_email_key`` is replaced by a partial unique index so an archived row does not block a new
  sign-up with the same address.
* **No cascading destruction.** The 14 ``users`` and 8 ``aura_workspaces`` foreign keys that were
  ``ON DELETE CASCADE`` become ``RESTRICT``: deleting a workspace or user row can no longer erase
  content as a side effect; the application archives instead.
* **Memory consent and revisions** on ``aura_memories`` (stable ``item_id``, ``revision``,
  ``consent_state``, ``state``, archive columns). A withdrawn memory is excluded item-wide.
* **Sharing** (approved rules): ``aura_shared_conversations.expires_at`` / ``revoked_at`` /
  ``revoked_reason``. Existing rows stay active and never expire (the 30-day policy is prospective).

Existing rows: every column added is nullable or defaulted, so existing rows stay valid and an older
gateway worker keeps working during a rolling deploy (a trigger fills ``users.idp_subject`` for
inserts that do not know it). Backfills are idempotent and safe to retry.

Downgrade restores 0045's schema exactly. It drops tables and columns, so the global downgrade guard
(KAN-80, ``infrastructure/db/downgrade_guard.py``) refuses it unless explicitly allowed.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0046"
down_revision: Union[str, None] = "0045"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Tables whose cascading delete actions become RESTRICT (their children are content the archive keeps).
_PARENTS = "('users'::regclass, 'aura_workspaces'::regclass)"

_FLIP_TO_RESTRICT = f"""
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    SELECT c.conrelid::regclass AS tbl, c.conname, pg_get_constraintdef(c.oid) AS def
    FROM pg_constraint c
    WHERE c.contype = 'f' AND c.confdeltype = 'c' AND c.confrelid IN {_PARENTS}
  LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
    EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', r.tbl, r.conname,
                   replace(r.def, 'ON DELETE CASCADE', 'ON DELETE RESTRICT'));
  END LOOP;
END $$
"""

_FLIP_TO_CASCADE = f"""
DO $$
DECLARE r record;
BEGIN
  FOR r IN
    SELECT c.conrelid::regclass AS tbl, c.conname, pg_get_constraintdef(c.oid) AS def
    FROM pg_constraint c
    WHERE c.contype = 'f' AND c.confdeltype = 'r' AND c.confrelid IN {_PARENTS}
  LOOP
    EXECUTE format('ALTER TABLE %s DROP CONSTRAINT %I', r.tbl, r.conname);
    EXECUTE format('ALTER TABLE %s ADD CONSTRAINT %I %s', r.tbl, r.conname,
                   replace(r.def, 'ON DELETE RESTRICT', 'ON DELETE CASCADE'));
  END LOOP;
END $$
"""

# Memory revision history: walk each superseded_by chain from its head so every revision of one memory
# shares an item_id and is numbered in order. Idempotent: only rows still lacking an item_id are set.
_BACKFILL_MEMORY_ITEMS = """
WITH RECURSIVE chain (id, root, rev) AS (
    SELECT m.id, m.id, 1
    FROM aura_memories m
    WHERE NOT EXISTS (SELECT 1 FROM aura_memories o WHERE o.superseded_by = m.id)
  UNION ALL
    SELECT n.id, c.root, c.rev + 1
    FROM chain c
    JOIN aura_memories cur ON cur.id = c.id
    JOIN aura_memories n ON n.id = cur.superseded_by
    WHERE c.rev < 100000
)
UPDATE aura_memories m
SET item_id = chain.root, revision = chain.rev
FROM chain
WHERE m.id = chain.id AND m.item_id IS NULL
"""

UPGRADE_STATEMENTS = (
    # ---- organizations
    """
    CREATE TABLE IF NOT EXISTS aura_organizations (
        id          TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        name        TEXT        NOT NULL CHECK (length(name) > 0),
        status      TEXT        NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended', 'closed')),
        web_search_enabled BOOLEAN NOT NULL DEFAULT TRUE,
        created_by  TEXT        NOT NULL CHECK (length(created_by) > 0),
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS aura_organization_members (
        organization_id TEXT        NOT NULL REFERENCES aura_organizations (id) ON DELETE RESTRICT,
        user_id         TEXT        NOT NULL CHECK (length(user_id) > 0),
        role            TEXT        NOT NULL CHECK (role IN ('owner', 'admin', 'member', 'billing')),
        seat_state      TEXT        NOT NULL DEFAULT 'unassigned' CHECK (seat_state IN ('assigned', 'unassigned', 'suspended')),
        joined_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
        ended_at        TIMESTAMPTZ,
        PRIMARY KEY (organization_id, user_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_organization_members_user ON aura_organization_members (user_id)",
    "CREATE INDEX IF NOT EXISTS ix_aura_organization_members_seats ON aura_organization_members (organization_id, seat_state) WHERE ended_at IS NULL",
    # ---- archive manifest
    """
    CREATE TABLE IF NOT EXISTS aura_archives (
        id              TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        scope_type      TEXT        NOT NULL CHECK (scope_type IN ('workspace', 'account', 'memory_item')),
        scope_id        TEXT        NOT NULL CHECK (length(scope_id) > 0),
        attributed_type TEXT        NOT NULL CHECK (attributed_type IN ('organization', 'account', 'workspace')),
        attributed_id   TEXT        NOT NULL CHECK (length(attributed_id) > 0),
        organization_id TEXT        REFERENCES aura_organizations (id) ON DELETE RESTRICT,
        archived_by     TEXT        NOT NULL CHECK (length(archived_by) > 0),
        archived_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
        reason          TEXT,
        state           TEXT        NOT NULL DEFAULT 'archived' CHECK (state IN ('archiving', 'archived', 'restoring', 'restored', 'erased')),
        s3_state        TEXT        NOT NULL DEFAULT 'pending' CHECK (s3_state IN ('pending', 'tagged', 'failed')),
        recover_until   TIMESTAMPTZ,
        delete_after    TIMESTAMPTZ,
        owner_snapshot  JSONB       NOT NULL DEFAULT '[]'::jsonb
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_archives_live_scope ON aura_archives (scope_type, scope_id) WHERE state IN ('archiving', 'archived', 'restoring')",
    "CREATE INDEX IF NOT EXISTS ix_aura_archives_attributed ON aura_archives (attributed_type, attributed_id, archived_at)",
    """
    CREATE TABLE IF NOT EXISTS aura_archive_objects (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        archive_id   TEXT        NOT NULL REFERENCES aura_archives (id) ON DELETE RESTRICT,
        bucket       TEXT        NOT NULL CHECK (length(bucket) > 0),
        object_key   TEXT        NOT NULL CHECK (length(object_key) > 0),
        version_id   TEXT,
        sha256       TEXT        NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
        byte_size    BIGINT      NOT NULL CHECK (byte_size >= 0),
        source_table TEXT        NOT NULL,
        source_id    TEXT        NOT NULL,
        tagged_at    TIMESTAMPTZ
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_archive_objects_ref ON aura_archive_objects (archive_id, bucket, object_key, coalesce(version_id, ''))",
    """
    CREATE TABLE IF NOT EXISTS aura_archive_requests (
        id                    TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        archive_id            TEXT        NOT NULL REFERENCES aura_archives (id) ON DELETE RESTRICT,
        kind                  TEXT        NOT NULL CHECK (kind = 'restore'),
        requested_by          TEXT        NOT NULL CHECK (length(requested_by) > 0),
        requested_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
        identity_verification TEXT        NOT NULL CHECK (length(identity_verification) > 0),
        reason                TEXT        NOT NULL CHECK (length(reason) > 0),
        scope                 TEXT        NOT NULL CHECK (scope IN ('account', 'workspace', 'organization', 'memory_item', 'records')),
        approver              TEXT,
        approved_at           TIMESTAMPTZ,
        state                 TEXT        NOT NULL DEFAULT 'requested' CHECK (state IN ('requested', 'approved', 'rejected', 'executed', 'failed', 'cancelled')),
        outcome               TEXT,
        completed_at          TIMESTAMPTZ,
        CHECK (approver IS NULL OR approver <> requested_by)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_archive_requests_archive ON aura_archive_requests (archive_id, requested_at)",
    """
    CREATE TABLE IF NOT EXISTS aura_archive_holds (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        archive_id   TEXT        NOT NULL REFERENCES aura_archives (id) ON DELETE RESTRICT,
        source_table TEXT,
        source_id    TEXT,
        reason       TEXT        NOT NULL CHECK (length(reason) > 0),
        placed_by    TEXT        NOT NULL CHECK (length(placed_by) > 0),
        placed_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        released_by  TEXT,
        released_at  TIMESTAMPTZ,
        CHECK ((source_table IS NULL) = (source_id IS NULL))
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_archive_holds_active ON aura_archive_holds (archive_id) WHERE released_at IS NULL",
    # ---- users: status, provider subject, archive
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS status VARCHAR(16) NOT NULL DEFAULT 'active'",
    "ALTER TABLE users ADD CONSTRAINT users_status_check CHECK (status IN ('active', 'suspended', 'deleted'))",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS idp_subject VARCHAR(255)",
    "UPDATE users SET idp_subject = auth_subject WHERE idp_subject IS NULL",
    # An insert that predates this revision does not name idp_subject; the trigger keeps it valid.
    """
    CREATE OR REPLACE FUNCTION aura_users_default_idp_subject() RETURNS trigger AS $$
    BEGIN
      IF NEW.idp_subject IS NULL THEN NEW.idp_subject := NEW.auth_subject; END IF;
      RETURN NEW;
    END $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS users_default_idp_subject ON users",
    "CREATE TRIGGER users_default_idp_subject BEFORE INSERT ON users FOR EACH ROW EXECUTE FUNCTION aura_users_default_idp_subject()",
    "ALTER TABLE users ALTER COLUMN idp_subject SET NOT NULL",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS archive_id TEXT",
    "ALTER TABLE users ADD CONSTRAINT users_archive_id_fkey FOREIGN KEY (archive_id) REFERENCES aura_archives (id) ON DELETE RESTRICT",
    "ALTER TABLE users ADD CONSTRAINT users_archive_pair CHECK ((archived_at IS NULL) = (archive_id IS NULL))",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_idp_live ON users (idp_subject) WHERE status IN ('active', 'suspended')",
    "ALTER TABLE users DROP CONSTRAINT users_email_key",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_email_live ON users (email) WHERE status <> 'deleted'",
    # ---- workspaces: organization, archive, web-search policy
    "ALTER TABLE aura_workspaces ADD COLUMN IF NOT EXISTS organization_id TEXT",
    "ALTER TABLE aura_workspaces ADD CONSTRAINT aura_workspaces_organization_fkey FOREIGN KEY (organization_id) REFERENCES aura_organizations (id) ON DELETE RESTRICT",
    "ALTER TABLE aura_workspaces ADD CONSTRAINT aura_workspaces_org_is_team CHECK (organization_id IS NULL OR kind = 'team')",
    "ALTER TABLE aura_workspaces ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ",
    "ALTER TABLE aura_workspaces ADD COLUMN IF NOT EXISTS archive_id TEXT",
    "ALTER TABLE aura_workspaces ADD CONSTRAINT aura_workspaces_archive_id_fkey FOREIGN KEY (archive_id) REFERENCES aura_archives (id) ON DELETE RESTRICT",
    "ALTER TABLE aura_workspaces ADD CONSTRAINT aura_workspaces_archive_pair CHECK ((archived_at IS NULL) = (archive_id IS NULL))",
    "ALTER TABLE aura_workspaces ADD COLUMN IF NOT EXISTS web_search_enabled BOOLEAN",
    "CREATE INDEX IF NOT EXISTS ix_aura_workspaces_organization ON aura_workspaces (organization_id) WHERE organization_id IS NOT NULL",
    # ---- memory: stable identity, revisions, consent, state, archive
    "ALTER TABLE aura_memories ADD COLUMN IF NOT EXISTS item_id TEXT",
    "ALTER TABLE aura_memories ADD COLUMN IF NOT EXISTS revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1)",
    "ALTER TABLE aura_memories ADD COLUMN IF NOT EXISTS consent_state TEXT NOT NULL DEFAULT 'implicit' CHECK (consent_state IN ('granted', 'implicit', 'withdrawn'))",
    "ALTER TABLE aura_memories ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'superseded', 'expired', 'archived'))",
    "ALTER TABLE aura_memories ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ",
    "ALTER TABLE aura_memories ADD COLUMN IF NOT EXISTS archive_id TEXT",
    "ALTER TABLE aura_memories ADD CONSTRAINT aura_memories_archive_id_fkey FOREIGN KEY (archive_id) REFERENCES aura_archives (id) ON DELETE RESTRICT",
    "ALTER TABLE aura_memories ADD CONSTRAINT aura_memories_archive_pair CHECK ((archived_at IS NULL) = (archive_id IS NULL))",
    "ALTER TABLE aura_memories ADD CONSTRAINT aura_memories_withdrawn_archived CHECK (consent_state <> 'withdrawn' OR archived_at IS NOT NULL)",
    _BACKFILL_MEMORY_ITEMS,
    "UPDATE aura_memories SET state = 'superseded' WHERE superseded_by IS NOT NULL AND state = 'active'",
    "UPDATE aura_memories SET item_id = id WHERE item_id IS NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_memories_item_revision ON aura_memories (item_id, revision) WHERE item_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_memories_item ON aura_memories (owner_id, item_id) WHERE item_id IS NOT NULL",
    # ---- shared conversations: expiry, revocation, and why a share is revoked
    "ALTER TABLE aura_shared_conversations ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ",
    "ALTER TABLE aura_shared_conversations ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMPTZ",
    "ALTER TABLE aura_shared_conversations ADD COLUMN IF NOT EXISTS revoked_reason TEXT",
    "ALTER TABLE aura_shared_conversations ADD CONSTRAINT aura_shared_revoked_reason_check CHECK (revoked_reason IS NULL OR revoked_reason IN ('unshared', 'account_deleted', 'workspace_archived'))",
    "ALTER TABLE aura_shared_conversations ADD CONSTRAINT aura_shared_revoked_pair CHECK ((revoked_at IS NULL) = (revoked_reason IS NULL))",
    "CREATE INDEX IF NOT EXISTS ix_aura_shared_conversations_expiry ON aura_shared_conversations (expires_at) WHERE expires_at IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_shared_conversations_active ON aura_shared_conversations (workspace_id, shared_by) WHERE revoked_at IS NULL",
    # ---- delete actions last: nothing above is affected, and the new foreign keys are RESTRICT already
    _FLIP_TO_RESTRICT,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # The statements are inline so the global downgrade guard (KAN-80) reads them: it classifies a
    # revision from the source of downgrade() itself and cannot see a module-level constant.
    statements = (
        _FLIP_TO_CASCADE,
        "DROP INDEX IF EXISTS ix_aura_shared_conversations_active",
        "DROP INDEX IF EXISTS ix_aura_shared_conversations_expiry",
        "ALTER TABLE aura_shared_conversations DROP CONSTRAINT IF EXISTS aura_shared_revoked_pair",
        "ALTER TABLE aura_shared_conversations DROP CONSTRAINT IF EXISTS aura_shared_revoked_reason_check",
        "ALTER TABLE aura_shared_conversations DROP COLUMN IF EXISTS revoked_reason",
        "ALTER TABLE aura_shared_conversations DROP COLUMN IF EXISTS revoked_at",
        "ALTER TABLE aura_shared_conversations DROP COLUMN IF EXISTS expires_at",
        "DROP INDEX IF EXISTS ix_aura_memories_item",
        "DROP INDEX IF EXISTS uq_aura_memories_item_revision",
        "ALTER TABLE aura_memories DROP CONSTRAINT IF EXISTS aura_memories_withdrawn_archived",
        "ALTER TABLE aura_memories DROP CONSTRAINT IF EXISTS aura_memories_archive_pair",
        "ALTER TABLE aura_memories DROP CONSTRAINT IF EXISTS aura_memories_archive_id_fkey",
        "ALTER TABLE aura_memories DROP COLUMN IF EXISTS archive_id",
        "ALTER TABLE aura_memories DROP COLUMN IF EXISTS archived_at",
        "ALTER TABLE aura_memories DROP COLUMN IF EXISTS state",
        "ALTER TABLE aura_memories DROP COLUMN IF EXISTS consent_state",
        "ALTER TABLE aura_memories DROP COLUMN IF EXISTS revision",
        "ALTER TABLE aura_memories DROP COLUMN IF EXISTS item_id",
        "DROP INDEX IF EXISTS ix_aura_workspaces_organization",
        "ALTER TABLE aura_workspaces DROP COLUMN IF EXISTS web_search_enabled",
        "ALTER TABLE aura_workspaces DROP CONSTRAINT IF EXISTS aura_workspaces_archive_pair",
        "ALTER TABLE aura_workspaces DROP CONSTRAINT IF EXISTS aura_workspaces_archive_id_fkey",
        "ALTER TABLE aura_workspaces DROP COLUMN IF EXISTS archive_id",
        "ALTER TABLE aura_workspaces DROP COLUMN IF EXISTS archived_at",
        "ALTER TABLE aura_workspaces DROP CONSTRAINT IF EXISTS aura_workspaces_org_is_team",
        "ALTER TABLE aura_workspaces DROP CONSTRAINT IF EXISTS aura_workspaces_organization_fkey",
        "ALTER TABLE aura_workspaces DROP COLUMN IF EXISTS organization_id",
        "DROP INDEX IF EXISTS uq_users_email_live",
        "ALTER TABLE users ADD CONSTRAINT users_email_key UNIQUE (email)",
        "DROP INDEX IF EXISTS uq_users_idp_live",
        "ALTER TABLE users DROP CONSTRAINT IF EXISTS users_archive_pair",
        "ALTER TABLE users DROP CONSTRAINT IF EXISTS users_archive_id_fkey",
        "ALTER TABLE users DROP COLUMN IF EXISTS archive_id",
        "ALTER TABLE users DROP COLUMN IF EXISTS archived_at",
        "DROP TRIGGER IF EXISTS users_default_idp_subject ON users",
        "DROP FUNCTION IF EXISTS aura_users_default_idp_subject()",
        "ALTER TABLE users DROP COLUMN IF EXISTS idp_subject",
        "ALTER TABLE users DROP CONSTRAINT IF EXISTS users_status_check",
        "ALTER TABLE users DROP COLUMN IF EXISTS status",
        "DROP TABLE IF EXISTS aura_archive_holds",
        "DROP TABLE IF EXISTS aura_archive_requests",
        "DROP TABLE IF EXISTS aura_archive_objects",
        "DROP TABLE IF EXISTS aura_archives",
        "DROP TABLE IF EXISTS aura_organization_members",
        "DROP TABLE IF EXISTS aura_organizations",
    )
    for statement in statements:
        op.execute(statement)
