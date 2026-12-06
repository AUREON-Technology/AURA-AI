"""the shared-knowledge lifecycle: snapshots, claims, evidence, versions, reviews, jobs, history

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-07

One PostgreSQL database holds private user data and shared knowledge (decision: single database). What
keeps them apart is a **dedicated role** for shared-knowledge writes (``aura_knowledge_writer``) and its own
connection pool (``AURA_KNOWLEDGE_DATABASE_URL``):

* ``aura_grant_knowledge_writer(role)`` grants exactly the knowledge tables and **nothing else**; the platform
  owner creates the role and its credential (never in a migration, never in source control) and runs the
  function. If the role already exists when this revision runs, the function is applied here.
* ``aura_documents``, ``aura_chunks`` and ``aura_knowledge_sources`` hold private and public rows together
  (public = ``owner_id IS NULL``). Row-level security is switched on with a permissive allow-all policy, so
  nothing changes for any existing connection; the function adds a RESTRICTIVE policy for the knowledge role
  that limits it to ``owner_id IS NULL`` for reads and writes. Table owners bypass RLS as before.
* ``tests/load/test_knowledge_role_postgres.py`` proves the role cannot write any private table.

Tables: ``aura_source_snapshots`` (a dated, hashed capture of each fetch), ``aura_claims`` (status,
volatility, validity), ``aura_knowledge_versions`` (immutable; a predecessor must belong to the same claim),
``aura_claim_evidence`` (only public documents may support a claim: trigger), ``aura_knowledge_analyses``,
``aura_review_events``, ``aura_ingestion_jobs``, ``aura_refresh_jobs``, ``aura_analysis_runs`` and the
append-only ``aura_change_events``.

**Dynamic knowledge.** An approved dynamic claim must have been verified, be reviewed within 30 days of that
verification and expire within 90 days (a CHECK). Expired knowledge is excluded at read time by the
application's SQL (``status = 'approved' AND valid_until > now()``), so it needs no purge to disappear.

No data exists to migrate: every table is new. ``aura_documents.snapshot_id`` is NULL for existing documents.
Downgrade restores 0052 exactly and is refused by the global downgrade guard (KAN-80) unless allowed.
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0053"
down_revision: Union[str, None] = "0052"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_HEX = "'^[0-9a-f]{64}$'"
_MIXED = ("aura_documents", "aura_chunks", "aura_knowledge_sources")

_GRANT_FUNCTION = """
CREATE OR REPLACE FUNCTION aura_grant_knowledge_writer(p_role text DEFAULT 'aura_knowledge_writer') RETURNS void AS $$
DECLARE t text;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = p_role) THEN
    RAISE EXCEPTION 'role % does not exist: the platform owner must create it first', p_role;
  END IF;
  EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', p_role);
  EXECUTE format('GRANT USAGE ON SCHEMA public TO %I', p_role);
  FOREACH t IN ARRAY ARRAY['aura_source_snapshots', 'aura_claims', 'aura_ingestion_jobs', 'aura_refresh_jobs',
                           'aura_knowledge_analyses', 'aura_analysis_runs'] LOOP
    EXECUTE format('GRANT SELECT, INSERT, UPDATE ON %I TO %I', t, p_role);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['aura_knowledge_versions', 'aura_claim_evidence', 'aura_review_events',
                           'aura_change_events'] LOOP
    EXECUTE format('GRANT SELECT, INSERT ON %I TO %I', t, p_role);
  END LOOP;
  FOREACH t IN ARRAY ARRAY['aura_documents', 'aura_chunks', 'aura_knowledge_sources'] LOOP
    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON %I TO %I', t, p_role);
    EXECUTE format('DROP POLICY IF EXISTS %I ON %I', t || '_knowledge_public_only', t);
    EXECUTE format('CREATE POLICY %I ON %I AS RESTRICTIVE FOR ALL TO %I USING (owner_id IS NULL) WITH CHECK (owner_id IS NULL)',
                   t || '_knowledge_public_only', t, p_role);
  END LOOP;
  EXECUTE format('GRANT INSERT ON aura_audit_events TO %I', p_role);
END $$ LANGUAGE plpgsql
"""

_APPLY_IF_ROLE_EXISTS = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'aura_knowledge_writer') THEN
    PERFORM aura_grant_knowledge_writer('aura_knowledge_writer');
  END IF;
END $$
"""

_DROP_ROLE_POLICIES = """
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['aura_documents', 'aura_chunks', 'aura_knowledge_sources'] LOOP
    EXECUTE format('DROP POLICY IF EXISTS %I ON %I', t || '_knowledge_public_only', t);
  END LOOP;
END $$
"""

UPGRADE_STATEMENTS = (
    """
    CREATE TABLE IF NOT EXISTS aura_source_snapshots (
        id           TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        source_id    TEXT        NOT NULL REFERENCES aura_knowledge_sources (id) ON DELETE RESTRICT,
        fetched_at   TIMESTAMPTZ NOT NULL,
        content_hash TEXT        NOT NULL CHECK (content_hash ~ __HEX__),
        object_key   TEXT        CHECK (object_key IS NULL OR length(object_key) > 0),
        created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """.replace("__HEX__", _HEX),
    "CREATE INDEX IF NOT EXISTS ix_aura_source_snapshots_source ON aura_source_snapshots (source_id, fetched_at DESC)",
    "CREATE INDEX IF NOT EXISTS ix_aura_source_snapshots_hash ON aura_source_snapshots (content_hash)",
    "ALTER TABLE aura_documents ADD COLUMN IF NOT EXISTS snapshot_id TEXT",
    "ALTER TABLE aura_documents ADD CONSTRAINT aura_documents_snapshot_fkey FOREIGN KEY (snapshot_id) REFERENCES aura_source_snapshots (id) ON DELETE SET NULL",
    """
    CREATE TABLE IF NOT EXISTS aura_claims (
        id               TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        statement        TEXT        NOT NULL CHECK (length(statement) > 0),
        topic            TEXT        NOT NULL CHECK (length(topic) > 0),
        status           TEXT        NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'superseded')),
        volatility       TEXT        NOT NULL CHECK (volatility IN ('stable', 'dynamic')),
        valid_until      TIMESTAMPTZ,
        next_review_at   TIMESTAMPTZ,
        last_verified_at TIMESTAMPTZ,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
        CHECK (
            volatility = 'stable' OR status <> 'approved' OR (
                last_verified_at IS NOT NULL AND valid_until IS NOT NULL AND next_review_at IS NOT NULL
                AND next_review_at <= last_verified_at + interval '30 days'
                AND valid_until <= last_verified_at + interval '90 days'
                AND next_review_at <= valid_until
            )
        )
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_claims_status_validity ON aura_claims (status, valid_until)",
    "CREATE INDEX IF NOT EXISTS ix_aura_claims_review ON aura_claims (next_review_at) WHERE status = 'approved'",
    """
    CREATE TABLE IF NOT EXISTS aura_knowledge_versions (
        id                 TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        claim_id           TEXT        NOT NULL REFERENCES aura_claims (id) ON DELETE RESTRICT,
        previous_version_id TEXT,
        statement_snapshot TEXT        NOT NULL CHECK (length(statement_snapshot) > 0),
        effective_at       TIMESTAMPTZ NOT NULL,
        UNIQUE (claim_id, id),
        FOREIGN KEY (claim_id, previous_version_id) REFERENCES aura_knowledge_versions (claim_id, id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_knowledge_versions_claim ON aura_knowledge_versions (claim_id, effective_at)",
    "DROP TRIGGER IF EXISTS aura_knowledge_versions_immutable ON aura_knowledge_versions",
    "CREATE TRIGGER aura_knowledge_versions_immutable BEFORE UPDATE ON aura_knowledge_versions FOR EACH ROW EXECUTE FUNCTION aura_refuse_change()",
    """
    CREATE TABLE IF NOT EXISTS aura_claim_evidence (
        claim_id         TEXT        NOT NULL REFERENCES aura_claims (id) ON DELETE RESTRICT,
        document_id      TEXT        NOT NULL,
        document_version INTEGER     NOT NULL,
        excerpt_ref      TEXT        NOT NULL CHECK (length(excerpt_ref) > 0),
        stance           TEXT        NOT NULL CHECK (stance IN ('supports', 'contradicts')),
        PRIMARY KEY (claim_id, document_id, document_version, excerpt_ref),
        FOREIGN KEY (document_id, document_version) REFERENCES aura_documents (id, version) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_claim_evidence_document ON aura_claim_evidence (document_id, document_version)",
    # Only a public document (no owner) may support a shared claim: private text must never become evidence.
    """
    CREATE OR REPLACE FUNCTION aura_claim_evidence_public_only() RETURNS trigger AS $$
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM aura_documents d
                     WHERE d.id = NEW.document_id AND d.version = NEW.document_version AND d.owner_id IS NULL) THEN
        RAISE EXCEPTION 'document % v% is not a public document and cannot be claim evidence', NEW.document_id, NEW.document_version
          USING ERRCODE = 'integrity_constraint_violation';
      END IF;
      RETURN NEW;
    END $$ LANGUAGE plpgsql
    """,
    "DROP TRIGGER IF EXISTS aura_claim_evidence_public_only ON aura_claim_evidence",
    "CREATE TRIGGER aura_claim_evidence_public_only BEFORE INSERT ON aura_claim_evidence FOR EACH ROW EXECUTE FUNCTION aura_claim_evidence_public_only()",
    """
    CREATE TABLE IF NOT EXISTS aura_knowledge_analyses (
        id             TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        claim_id       TEXT        REFERENCES aura_claims (id) ON DELETE RESTRICT,
        version_id     TEXT,
        input_ref      TEXT        NOT NULL CHECK (length(input_ref) > 0),
        input_hash     TEXT        NOT NULL CHECK (input_hash ~ __HEX__),
        method_version TEXT        NOT NULL CHECK (length(method_version) > 0),
        outcome        TEXT        NOT NULL CHECK (length(outcome) > 0),
        result_enc     TEXT,
        started_at     TIMESTAMPTZ NOT NULL,
        ended_at       TIMESTAMPTZ,
        CHECK (version_id IS NULL OR claim_id IS NOT NULL),
        FOREIGN KEY (claim_id, version_id) REFERENCES aura_knowledge_versions (claim_id, id) ON DELETE RESTRICT
    )
    """.replace("__HEX__", _HEX),
    "CREATE INDEX IF NOT EXISTS ix_aura_knowledge_analyses_version ON aura_knowledge_analyses (version_id)",
    "CREATE INDEX IF NOT EXISTS ix_aura_knowledge_analyses_input ON aura_knowledge_analyses (input_hash)",
    """
    CREATE TABLE IF NOT EXISTS aura_review_events (
        id          TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        claim_id    TEXT        NOT NULL REFERENCES aura_claims (id) ON DELETE RESTRICT,
        version_id  TEXT        NOT NULL,
        analysis_id TEXT        REFERENCES aura_knowledge_analyses (id) ON DELETE SET NULL,
        outcome     TEXT        NOT NULL CHECK (outcome IN ('approved', 'rejected', 'needs_work')),
        reviewer_ref TEXT       NOT NULL CHECK (length(reviewer_ref) > 0),
        reason_enc  TEXT,
        reviewed_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        FOREIGN KEY (claim_id, version_id) REFERENCES aura_knowledge_versions (claim_id, id) ON DELETE RESTRICT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_review_events_version ON aura_review_events (version_id, reviewed_at)",
    """
    CREATE TABLE IF NOT EXISTS aura_ingestion_jobs (
        id             TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        query_hash     TEXT        NOT NULL CHECK (query_hash ~ __HEX__),
        status         TEXT        NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
        retries        INTEGER     NOT NULL DEFAULT 0 CHECK (retries >= 0),
        started_at     TIMESTAMPTZ,
        correlation_id TEXT,
        created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """.replace("__HEX__", _HEX),
    "CREATE INDEX IF NOT EXISTS ix_aura_ingestion_jobs_status ON aura_ingestion_jobs (status, started_at)",
    "CREATE INDEX IF NOT EXISTS ix_aura_ingestion_jobs_query ON aura_ingestion_jobs (query_hash)",
    """
    CREATE TABLE IF NOT EXISTS aura_refresh_jobs (
        id        TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        claim_id  TEXT        NOT NULL REFERENCES aura_claims (id) ON DELETE RESTRICT,
        due_at    TIMESTAMPTZ NOT NULL,
        state     TEXT        NOT NULL DEFAULT 'scheduled' CHECK (state IN ('scheduled', 'running', 'done', 'failed', 'skipped')),
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_refresh_jobs_due ON aura_refresh_jobs (state, due_at)",
    "CREATE INDEX IF NOT EXISTS ix_aura_refresh_jobs_claim ON aura_refresh_jobs (claim_id)",
    """
    CREATE TABLE IF NOT EXISTS aura_analysis_runs (
        id               TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        start_event_id   TEXT        REFERENCES aura_audit_events (id) ON DELETE SET NULL,
        finish_event_id  TEXT        REFERENCES aura_audit_events (id) ON DELETE SET NULL,
        kind             TEXT        NOT NULL CHECK (length(kind) > 0),
        input_version_ref TEXT       NOT NULL CHECK (length(input_version_ref) > 0),
        model_version    TEXT        NOT NULL CHECK (length(model_version) > 0),
        state            TEXT        NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'succeeded', 'failed')),
        result_enc       TEXT,
        started_at       TIMESTAMPTZ NOT NULL,
        ended_at         TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_analysis_runs_start_event ON aura_analysis_runs (start_event_id)",
    "CREATE INDEX IF NOT EXISTS ix_aura_analysis_runs_state ON aura_analysis_runs (state, started_at)",
    """
    CREATE TABLE IF NOT EXISTS aura_change_events (
        id             TEXT        PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 200),
        claim_id       TEXT        REFERENCES aura_claims (id) ON DELETE RESTRICT,
        version_id     TEXT        REFERENCES aura_knowledge_versions (id) ON DELETE RESTRICT,
        review_id      TEXT        REFERENCES aura_review_events (id) ON DELETE RESTRICT,
        analysis_id    TEXT        REFERENCES aura_knowledge_analyses (id) ON DELETE RESTRICT,
        actor_ref      TEXT        NOT NULL CHECK (length(actor_ref) > 0),
        actor_kind     TEXT        NOT NULL CHECK (actor_kind IN ('user', 'service', 'system', 'agent')),
        action         TEXT        NOT NULL CHECK (length(action) > 0),
        target_type    TEXT        NOT NULL CHECK (length(target_type) > 0),
        target_ref     TEXT        NOT NULL CHECK (length(target_ref) > 0),
        before_ref     TEXT,
        after_ref      TEXT,
        outcome        TEXT        NOT NULL CHECK (length(outcome) > 0),
        occurred_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        correlation_id TEXT
    )
    """,
    "CREATE INDEX IF NOT EXISTS ix_aura_change_events_correlation ON aura_change_events (correlation_id)",
    "CREATE INDEX IF NOT EXISTS ix_aura_change_events_target ON aura_change_events (target_type, target_ref, occurred_at)",
    "CREATE INDEX IF NOT EXISTS ix_aura_change_events_claim ON aura_change_events (claim_id)",
    "DROP TRIGGER IF EXISTS aura_change_events_append_only ON aura_change_events",
    "CREATE TRIGGER aura_change_events_append_only BEFORE UPDATE OR DELETE ON aura_change_events FOR EACH ROW EXECUTE FUNCTION aura_refuse_change()",
    # Row-level security on the three mixed tables, allow-all for everyone: no existing connection changes.
    *[
        statement
        for table in _MIXED
        for statement in (
            f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY",
            f"DROP POLICY IF EXISTS {table}_allow_all ON {table}",
            f"CREATE POLICY {table}_allow_all ON {table} AS PERMISSIVE FOR ALL TO PUBLIC USING (true) WITH CHECK (true)",
        )
    ],
    _GRANT_FUNCTION,
    _APPLY_IF_ROLE_EXISTS,
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(statement)


def downgrade() -> None:
    # The statements are inline so the global downgrade guard (KAN-80) reads them: it classifies a
    # revision from the source of downgrade() itself and cannot see a module-level constant.
    statements = (
        _DROP_ROLE_POLICIES,
        "DROP POLICY IF EXISTS aura_documents_allow_all ON aura_documents",
        "DROP POLICY IF EXISTS aura_chunks_allow_all ON aura_chunks",
        "DROP POLICY IF EXISTS aura_knowledge_sources_allow_all ON aura_knowledge_sources",
        "ALTER TABLE aura_documents DISABLE ROW LEVEL SECURITY",
        "ALTER TABLE aura_chunks DISABLE ROW LEVEL SECURITY",
        "ALTER TABLE aura_knowledge_sources DISABLE ROW LEVEL SECURITY",
        "DROP FUNCTION IF EXISTS aura_grant_knowledge_writer(text)",
        "DROP TRIGGER IF EXISTS aura_change_events_append_only ON aura_change_events",
        "DROP TABLE IF EXISTS aura_change_events",
        "DROP TABLE IF EXISTS aura_analysis_runs",
        "DROP TABLE IF EXISTS aura_refresh_jobs",
        "DROP TABLE IF EXISTS aura_ingestion_jobs",
        "DROP TABLE IF EXISTS aura_review_events",
        "DROP TABLE IF EXISTS aura_knowledge_analyses",
        "DROP TRIGGER IF EXISTS aura_claim_evidence_public_only ON aura_claim_evidence",
        "DROP FUNCTION IF EXISTS aura_claim_evidence_public_only()",
        "DROP TABLE IF EXISTS aura_claim_evidence",
        "DROP TRIGGER IF EXISTS aura_knowledge_versions_immutable ON aura_knowledge_versions",
        "DROP TABLE IF EXISTS aura_knowledge_versions",
        "DROP TABLE IF EXISTS aura_claims",
        "ALTER TABLE aura_documents DROP CONSTRAINT IF EXISTS aura_documents_snapshot_fkey",
        "ALTER TABLE aura_documents DROP COLUMN IF EXISTS snapshot_id",
        "DROP TABLE IF EXISTS aura_source_snapshots",
    )
    for statement in statements:
        op.execute(statement)
