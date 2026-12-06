"""devices, code projects, cloud files and versions, uploads, attachments, sync floors

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-07

What this adds (unified-schema decision register):

* ``aura_devices``: a registry of a person's devices with an optional public key. Backfilled from the push
  tokens and remote-control links that already name a device.
* ``aura_code_projects`` (the PDF's "projects"; the productivity ``projects`` table is unchanged),
  ``aura_files`` and ``aura_file_versions`` (immutable numbered versions; the current version of a file
  must be one of its own versions, enforced by a deferred composite foreign key that also stops that
  version being pruned), ``aura_sync_operations`` (a client's stable operation id is the replay key),
  ``aura_upload_sessions`` (open at most 24 hours: a CHECK), ``aura_assets``, ``aura_message_assets``,
  ``aura_repository_installations``.
* ``aura_sync_watermarks``: the per-user, per-scope cursor floor. It only ever increases (trigger). A device
  below it must do a full resync that keeps its unsent edits.
* Personal data can belong to a team workspace: ``workspace_id`` on ``tasks``, ``conversations`` and
  ``insights`` (NULL = personal, nothing changes for existing rows). RESTRICT, not SET NULL: deleting a
  workspace archives its content; it never turns team content into personal content.
* ``insights`` and ``users`` gain the sync stamp (``sync_txid``) so they can take part in cursor sync;
  ``github_identities`` deliberately does not (it holds sealed OAuth tokens). Registering them with the
  sync endpoint is application work that also needs a client change; the columns alone change nothing.
* ``messages`` gets a real foreign key to ``conversations``. Messages that name a conversation which does
  not exist get a parent row first (``title_enc`` NULL), so the constraint can be validated.
* ``aura_remote_links`` can be revoked (``revoked_at``) and link to devices; ``aura_remote_commands``
  gains project, approval, expected hash, state and expiry (existing commands are state ``legacy``);
  ``aura_agent_runs`` and ``aura_engineer_runs`` may name a code project.

Existing rows stay valid; backfills are idempotent. Downgrade restores 0051's schema exactly and is refused
by the global downgrade guard (KAN-80) unless allowed.

Deploy order: this revision first, then the gateway. A gateway older than this revision pushes a message
before its conversation only if the client does; such a mutation is answered as a per-mutation error.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0052"
down_revision: Union[str, None] = "0051"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_HEX = "'^[0-9a-f]{64}$'"

UPGRADE_STATEMENTS = (
    # ---- devices
    """
    CREATE TABLE IF NOT EXISTS aura_devices (
        id               TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        owner_id         TEXT        NOT NULL CHECK (length(owner_id) > 0),
        client_device_id TEXT        NOT NULL CHECK (length(client_device_id) > 0),
        platform         TEXT        NOT NULL DEFAULT 'unknown' CHECK (length(platform) > 0),
        public_key       TEXT,
        last_seen_at     TIMESTAMPTZ,
        revoked_at       TIMESTAMPTZ,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (owner_id, client_device_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_devices_owner_seen ON aura_devices (owner_id, last_seen_at DESC)",
    """
    INSERT INTO aura_devices (id, owner_id, client_device_id, platform)
    SELECT 'dev_' || substr(md5(user_id || ':' || device_id), 1, 24), user_id, device_id, platform
    FROM aura_push_devices
    ON CONFLICT DO NOTHING
    """,
    """
    INSERT INTO aura_devices (id, owner_id, client_device_id, platform)
    SELECT 'dev_' || substr(md5(owner_id || ':' || daemon_device_id), 1, 24), owner_id, daemon_device_id,
           coalesce(platform, 'unknown')
    FROM aura_remote_links
    WHERE daemon_device_id IS NOT NULL AND length(daemon_device_id) > 0
    ON CONFLICT DO NOTHING
    """,
    # ---- code projects, files, versions
    """
    CREATE TABLE IF NOT EXISTS aura_code_projects (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        workspace_id TEXT        NOT NULL REFERENCES aura_workspaces (id) ON DELETE RESTRICT,
        name_enc     TEXT        NOT NULL CHECK (length(name_enc) > 0),
        repo_id      TEXT,
        sync_mode    TEXT        NOT NULL DEFAULT 'local' CHECK (sync_mode IN ('local', 'cloud', 'repository')),
        created_by   TEXT        NOT NULL CHECK (length(created_by) > 0),
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
        deleted_at   TIMESTAMPTZ
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_code_projects_repo ON aura_code_projects (workspace_id, repo_id) WHERE repo_id IS NOT NULL",
    "CREATE INDEX IF NOT EXISTS ix_aura_code_projects_workspace ON aura_code_projects (workspace_id, created_at)",
    """
    CREATE TABLE IF NOT EXISTS aura_files (
        id                 TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        project_id         TEXT        NOT NULL REFERENCES aura_code_projects (id) ON DELETE RESTRICT,
        current_version_id TEXT,
        logical_path_enc   TEXT        NOT NULL CHECK (length(logical_path_enc) > 0),
        path_bidx          TEXT        NOT NULL CHECK (path_bidx ~ __HEX__),
        created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
        deleted_at         TIMESTAMPTZ
    )
    """.replace("__HEX__", _HEX),
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_files_active_path ON aura_files (project_id, path_bidx) WHERE deleted_at IS NULL",
    """
    CREATE TABLE IF NOT EXISTS aura_file_versions (
        id          TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        file_id     TEXT        NOT NULL REFERENCES aura_files (id) ON DELETE RESTRICT,
        revision    BIGINT      NOT NULL CHECK (revision >= 1),
        object_key  TEXT        NOT NULL UNIQUE CHECK (length(object_key) > 0),
        sha256      TEXT        NOT NULL CHECK (sha256 ~ __HEX__),
        byte_size   BIGINT      NOT NULL CHECK (byte_size >= 0),
        created_by  TEXT,
        created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (file_id, revision),
        UNIQUE (file_id, id)
    )
    """.replace("__HEX__", _HEX),
    "DROP TRIGGER IF EXISTS aura_file_versions_immutable ON aura_file_versions",
    "CREATE TRIGGER aura_file_versions_immutable BEFORE UPDATE ON aura_file_versions FOR EACH ROW EXECUTE FUNCTION aura_refuse_change()",
    # The current version must be one of the file's own, and (checked at commit) cannot be removed.
    "ALTER TABLE aura_files ADD CONSTRAINT aura_files_current_version_fkey FOREIGN KEY (id, current_version_id) REFERENCES aura_file_versions (file_id, id) DEFERRABLE INITIALLY DEFERRED",
    """
    CREATE TABLE IF NOT EXISTS aura_sync_operations (
        id                TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        device_id         TEXT        NOT NULL REFERENCES aura_devices (id) ON DELETE RESTRICT,
        file_id           TEXT        NOT NULL REFERENCES aura_files (id) ON DELETE RESTRICT,
        base_revision     BIGINT      NOT NULL CHECK (base_revision >= 0),
        state             TEXT        NOT NULL DEFAULT 'pending' CHECK (state IN ('pending', 'committed', 'conflict', 'failed', 'replayed')),
        result_version_id TEXT        REFERENCES aura_file_versions (id) ON DELETE SET NULL,
        created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
        updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_sync_operations_pending ON aura_sync_operations (device_id) WHERE state = 'pending'",
    # ---- uploads and attachments
    """
    CREATE TABLE IF NOT EXISTS aura_assets (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        workspace_id TEXT        NOT NULL REFERENCES aura_workspaces (id) ON DELETE RESTRICT,
        uploader_id  TEXT        NOT NULL CHECK (length(uploader_id) > 0),
        object_key   TEXT        NOT NULL UNIQUE CHECK (length(object_key) > 0),
        mime_type    TEXT        NOT NULL CHECK (length(mime_type) > 0),
        byte_size    BIGINT      NOT NULL CHECK (byte_size >= 0),
        sha256       TEXT        NOT NULL CHECK (sha256 ~ __HEX__),
        state        TEXT        NOT NULL DEFAULT 'staged' CHECK (state IN ('staged', 'available', 'quarantined', 'deleted')),
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """.replace("__HEX__", _HEX),
    "CREATE INDEX IF NOT EXISTS ix_aura_assets_workspace_state ON aura_assets (workspace_id, state, created_at)",
    """
    CREATE TABLE IF NOT EXISTS aura_message_assets (
        message_id UUID NOT NULL REFERENCES messages (id) ON DELETE RESTRICT,
        asset_id   TEXT NOT NULL REFERENCES aura_assets (id) ON DELETE RESTRICT,
        PRIMARY KEY (message_id, asset_id)
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_message_assets_asset ON aura_message_assets (asset_id)",
    """
    CREATE TABLE IF NOT EXISTS aura_upload_sessions (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        uploader_id  TEXT        NOT NULL CHECK (length(uploader_id) > 0),
        workspace_id TEXT        NOT NULL REFERENCES aura_workspaces (id) ON DELETE RESTRICT,
        object_key   TEXT        NOT NULL UNIQUE CHECK (length(object_key) > 0),
        sha256       TEXT        NOT NULL CHECK (sha256 ~ __HEX__),
        byte_size    BIGINT      NOT NULL CHECK (byte_size >= 0),
        state        TEXT        NOT NULL DEFAULT 'open' CHECK (state IN ('open', 'completing', 'committed', 'abandoned', 'failed')),
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
        expires_at   TIMESTAMPTZ NOT NULL,
        CHECK (expires_at > created_at AND expires_at <= created_at + interval '24 hours')
    )
    """.replace("__HEX__", _HEX),
    "CREATE INDEX IF NOT EXISTS ix_aura_upload_sessions_expiry ON aura_upload_sessions (state, expires_at)",
    """
    CREATE TABLE IF NOT EXISTS aura_repository_installations (
        id                        TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        project_id                TEXT        NOT NULL REFERENCES aura_code_projects (id) ON DELETE RESTRICT,
        provider_installation_ref TEXT        NOT NULL CHECK (length(provider_installation_ref) > 0),
        repo_id                   TEXT        NOT NULL CHECK (length(repo_id) > 0),
        state                     TEXT        NOT NULL DEFAULT 'active' CHECK (state IN ('active', 'suspended', 'revoked')),
        updated_at                TIMESTAMPTZ NOT NULL DEFAULT now(),
        UNIQUE (project_id, provider_installation_ref, repo_id)
    )
    """,
    # ---- sync floors
    """
    CREATE TABLE IF NOT EXISTS aura_sync_watermarks (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        user_id      UUID        NOT NULL,
        workspace_id TEXT        REFERENCES aura_workspaces (id) ON DELETE RESTRICT,
        min_cursor   BIGINT      NOT NULL DEFAULT 0 CHECK (min_cursor >= 0),
        updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_sync_watermarks_personal ON aura_sync_watermarks (user_id) WHERE workspace_id IS NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS uq_aura_sync_watermarks_scoped ON aura_sync_watermarks (user_id, workspace_id) WHERE workspace_id IS NOT NULL",
    """
    CREATE OR REPLACE FUNCTION aura_watermark_monotonic() RETURNS trigger AS $$
    BEGIN
      IF NEW.min_cursor < OLD.min_cursor THEN
        RAISE EXCEPTION 'sync floor for % may only increase (% -> %)', OLD.id, OLD.min_cursor, NEW.min_cursor
          USING ERRCODE = 'integrity_constraint_violation';
      END IF;
      RETURN NEW;
    END $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS aura_sync_watermarks_monotonic ON aura_sync_watermarks",
    "CREATE TRIGGER aura_sync_watermarks_monotonic BEFORE UPDATE ON aura_sync_watermarks FOR EACH ROW EXECUTE FUNCTION aura_watermark_monotonic()",
    # ---- remote control: revocable links, device links, command lifecycle
    "ALTER TABLE aura_remote_links ADD COLUMN IF NOT EXISTS revoked_at TIMESTAMPTZ",
    "ALTER TABLE aura_remote_links ADD COLUMN IF NOT EXISTS phone_device_id TEXT",
    "ALTER TABLE aura_remote_links ADD COLUMN IF NOT EXISTS desktop_device_id TEXT",
    "ALTER TABLE aura_remote_links ADD CONSTRAINT aura_remote_links_phone_device_fkey FOREIGN KEY (phone_device_id) REFERENCES aura_devices (id) ON DELETE SET NULL",
    "ALTER TABLE aura_remote_links ADD CONSTRAINT aura_remote_links_desktop_device_fkey FOREIGN KEY (desktop_device_id) REFERENCES aura_devices (id) ON DELETE SET NULL",
    """
    UPDATE aura_remote_links l SET desktop_device_id = d.id
    FROM aura_devices d
    WHERE l.desktop_device_id IS NULL AND d.owner_id = l.owner_id AND d.client_device_id = l.daemon_device_id
    """,
    "ALTER TABLE aura_remote_commands ADD COLUMN IF NOT EXISTS project_id TEXT",
    "ALTER TABLE aura_remote_commands ADD CONSTRAINT aura_remote_commands_project_fkey FOREIGN KEY (project_id) REFERENCES aura_code_projects (id) ON DELETE SET NULL",
    "ALTER TABLE aura_remote_commands ADD COLUMN IF NOT EXISTS approval_id TEXT",
    "ALTER TABLE aura_remote_commands ADD CONSTRAINT aura_remote_commands_approval_fkey FOREIGN KEY (approval_id) REFERENCES aura_tool_approvals (id) ON DELETE SET NULL",
    "ALTER TABLE aura_remote_commands ADD COLUMN IF NOT EXISTS expected_hash TEXT",
    "ALTER TABLE aura_remote_commands ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT 'legacy'",
    "ALTER TABLE aura_remote_commands ADD CONSTRAINT aura_remote_commands_state_check CHECK (state IN ('legacy', 'pending', 'delivered', 'applied', 'failed', 'expired', 'cancelled'))",
    "ALTER TABLE aura_remote_commands ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ",
    "ALTER TABLE aura_remote_commands ADD COLUMN IF NOT EXISTS result_enc TEXT",
    # ---- runs may belong to a code project
    "ALTER TABLE aura_agent_runs ADD COLUMN IF NOT EXISTS project_id TEXT",
    "ALTER TABLE aura_agent_runs ADD CONSTRAINT aura_agent_runs_project_fkey FOREIGN KEY (project_id) REFERENCES aura_code_projects (id) ON DELETE SET NULL",
    "ALTER TABLE aura_engineer_runs ADD COLUMN IF NOT EXISTS project_id TEXT",
    "ALTER TABLE aura_engineer_runs ADD CONSTRAINT aura_engineer_runs_project_fkey FOREIGN KEY (project_id) REFERENCES aura_code_projects (id) ON DELETE SET NULL",
    # ---- personal data in a team workspace; sync stamps for users and insights
    "ALTER TABLE tasks ADD COLUMN IF NOT EXISTS workspace_id TEXT",
    "ALTER TABLE tasks ADD CONSTRAINT tasks_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES aura_workspaces (id) ON DELETE RESTRICT",
    "CREATE INDEX IF NOT EXISTS ix_tasks_user_workspace ON tasks (user_id, workspace_id, sync_txid) WHERE workspace_id IS NOT NULL",
    "ALTER TABLE conversations ADD COLUMN IF NOT EXISTS workspace_id TEXT",
    "ALTER TABLE conversations ADD CONSTRAINT conversations_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES aura_workspaces (id) ON DELETE RESTRICT",
    "CREATE INDEX IF NOT EXISTS ix_conversations_user_workspace ON conversations (user_id, workspace_id, sync_txid) WHERE workspace_id IS NOT NULL",
    "ALTER TABLE insights ADD COLUMN IF NOT EXISTS workspace_id TEXT",
    "ALTER TABLE insights ADD CONSTRAINT insights_workspace_id_fkey FOREIGN KEY (workspace_id) REFERENCES aura_workspaces (id) ON DELETE RESTRICT",
    "ALTER TABLE insights ADD COLUMN IF NOT EXISTS sync_txid BIGINT NOT NULL DEFAULT ((pg_current_xact_id())::text)::bigint",
    "ALTER TABLE insights ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT now()",
    "ALTER TABLE insights ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ",
    "ALTER TABLE insights ADD COLUMN IF NOT EXISTS client_updated_at TIMESTAMPTZ",
    "CREATE INDEX IF NOT EXISTS ix_insights_user_sync_txid ON insights (user_id, sync_txid)",
    "ALTER TABLE users ADD COLUMN IF NOT EXISTS sync_txid BIGINT NOT NULL DEFAULT ((pg_current_xact_id())::text)::bigint",
    "CREATE INDEX IF NOT EXISTS ix_users_id_sync_txid ON users (id, sync_txid)",
    # ---- messages -> conversations. Parents for orphans first so the key can be validated.
    """
    INSERT INTO conversations (id, conversation_key, user_id)
    SELECT gen_random_uuid(), m.conversation_id, m.user_id
    FROM (SELECT DISTINCT user_id, conversation_id FROM messages) m
    WHERE NOT EXISTS (
        SELECT 1 FROM conversations c WHERE c.user_id = m.user_id AND c.conversation_key = m.conversation_id
    )
    ON CONFLICT DO NOTHING
    """,
    "ALTER TABLE messages ADD CONSTRAINT messages_conversation_fkey FOREIGN KEY (user_id, conversation_id) REFERENCES conversations (user_id, conversation_key) ON DELETE RESTRICT NOT VALID",
    "ALTER TABLE messages VALIDATE CONSTRAINT messages_conversation_fkey",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # The statements are inline so the global downgrade guard (KAN-80) reads them: it classifies a
    # revision from the source of downgrade() itself and cannot see a module-level constant.
    statements = (
        "ALTER TABLE messages DROP CONSTRAINT IF EXISTS messages_conversation_fkey",
        "DROP INDEX IF EXISTS ix_users_id_sync_txid",
        "ALTER TABLE users DROP COLUMN IF EXISTS sync_txid",
        "DROP INDEX IF EXISTS ix_insights_user_sync_txid",
        "ALTER TABLE insights DROP COLUMN IF EXISTS client_updated_at",
        "ALTER TABLE insights DROP COLUMN IF EXISTS deleted_at",
        "ALTER TABLE insights DROP COLUMN IF EXISTS updated_at",
        "ALTER TABLE insights DROP COLUMN IF EXISTS sync_txid",
        "ALTER TABLE insights DROP CONSTRAINT IF EXISTS insights_workspace_id_fkey",
        "ALTER TABLE insights DROP COLUMN IF EXISTS workspace_id",
        "DROP INDEX IF EXISTS ix_conversations_user_workspace",
        "ALTER TABLE conversations DROP CONSTRAINT IF EXISTS conversations_workspace_id_fkey",
        "ALTER TABLE conversations DROP COLUMN IF EXISTS workspace_id",
        "DROP INDEX IF EXISTS ix_tasks_user_workspace",
        "ALTER TABLE tasks DROP CONSTRAINT IF EXISTS tasks_workspace_id_fkey",
        "ALTER TABLE tasks DROP COLUMN IF EXISTS workspace_id",
        "ALTER TABLE aura_engineer_runs DROP CONSTRAINT IF EXISTS aura_engineer_runs_project_fkey",
        "ALTER TABLE aura_engineer_runs DROP COLUMN IF EXISTS project_id",
        "ALTER TABLE aura_agent_runs DROP CONSTRAINT IF EXISTS aura_agent_runs_project_fkey",
        "ALTER TABLE aura_agent_runs DROP COLUMN IF EXISTS project_id",
        "ALTER TABLE aura_remote_commands DROP COLUMN IF EXISTS result_enc",
        "ALTER TABLE aura_remote_commands DROP COLUMN IF EXISTS expires_at",
        "ALTER TABLE aura_remote_commands DROP CONSTRAINT IF EXISTS aura_remote_commands_state_check",
        "ALTER TABLE aura_remote_commands DROP COLUMN IF EXISTS state",
        "ALTER TABLE aura_remote_commands DROP COLUMN IF EXISTS expected_hash",
        "ALTER TABLE aura_remote_commands DROP CONSTRAINT IF EXISTS aura_remote_commands_approval_fkey",
        "ALTER TABLE aura_remote_commands DROP COLUMN IF EXISTS approval_id",
        "ALTER TABLE aura_remote_commands DROP CONSTRAINT IF EXISTS aura_remote_commands_project_fkey",
        "ALTER TABLE aura_remote_commands DROP COLUMN IF EXISTS project_id",
        "ALTER TABLE aura_remote_links DROP CONSTRAINT IF EXISTS aura_remote_links_desktop_device_fkey",
        "ALTER TABLE aura_remote_links DROP CONSTRAINT IF EXISTS aura_remote_links_phone_device_fkey",
        "ALTER TABLE aura_remote_links DROP COLUMN IF EXISTS desktop_device_id",
        "ALTER TABLE aura_remote_links DROP COLUMN IF EXISTS phone_device_id",
        "ALTER TABLE aura_remote_links DROP COLUMN IF EXISTS revoked_at",
        "DROP TRIGGER IF EXISTS aura_sync_watermarks_monotonic ON aura_sync_watermarks",
        "DROP FUNCTION IF EXISTS aura_watermark_monotonic()",
        "DROP TABLE IF EXISTS aura_sync_watermarks",
        "DROP TABLE IF EXISTS aura_repository_installations",
        "DROP TABLE IF EXISTS aura_upload_sessions",
        "DROP TABLE IF EXISTS aura_message_assets",
        "DROP TABLE IF EXISTS aura_assets",
        "DROP TABLE IF EXISTS aura_sync_operations",
        "ALTER TABLE aura_files DROP CONSTRAINT IF EXISTS aura_files_current_version_fkey",
        "DROP TRIGGER IF EXISTS aura_file_versions_immutable ON aura_file_versions",
        "DROP TABLE IF EXISTS aura_file_versions",
        "DROP TABLE IF EXISTS aura_files",
        "DROP TABLE IF EXISTS aura_code_projects",
        "DROP TABLE IF EXISTS aura_devices",
    )
    for statement in statements:
        op.execute(statement)
