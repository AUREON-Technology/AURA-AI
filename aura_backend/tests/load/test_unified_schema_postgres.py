"""The unified schema (revisions 0050-0055) on a real PostgreSQL.

Two ways to reach it are tested, because production takes the second: a **clean build** (``alembic upgrade
head`` on an empty database) and an **upgrade from the integrated base** (revision 0049, the head of
``fares`` at 4b2ae4ea; the recorded baseline 84ce058d was 0045 and fares added the cloud-session
revisions 0047-0049 since) with representative existing rows. Then every constraint, trigger and role rule the
migrations promise is exercised against the real database.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create
databases and roles (the knowledge-role test needs ``CREATEROLE``).
"""

from __future__ import annotations

import os
import uuid
from datetime import timedelta

import pytest

from tests.postgres_migrations import BACKEND, migrate, migrated_database, with_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")

#: The 34 tables revisions 0050-0054 create (the unified-schema register: 85 at the integrated base 0049 -> 119).
NEW_TABLES = frozenset({
    # 0050
    "aura_organizations", "aura_organization_members", "aura_archives", "aura_archive_objects",
    "aura_archive_requests", "aura_archive_holds",
    # 0051
    "aura_billing_accounts", "aura_plans", "aura_payment_methods", "aura_subscription_periods",
    "aura_invoices", "aura_payment_currency_attestations",
    # 0052
    "aura_devices", "aura_code_projects", "aura_files", "aura_file_versions", "aura_sync_operations",
    "aura_assets", "aura_message_assets", "aura_upload_sessions", "aura_repository_installations",
    "aura_sync_watermarks",
    # 0053
    "aura_source_snapshots", "aura_claims", "aura_knowledge_versions", "aura_claim_evidence",
    "aura_knowledge_analyses", "aura_review_events", "aura_ingestion_jobs", "aura_refresh_jobs",
    "aura_analysis_runs", "aura_change_events",
    # 0054
    "aura_training_datasets", "aura_learning_events",
})
#: Tables at the integrated base: the 82 recorded at 84ce058d plus the 3 cloud-session tables fares added (0047, 0048).
BASELINE_TABLE_COUNT = 85


@pytest.fixture
async def head_url():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "unified") as url:
        yield url


@pytest.fixture
async def baseline_url():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "baseline", revision="0049") as url:
        yield url


async def _connect(url):
    import asyncpg

    return await asyncpg.connect(url)


async def _tables(conn) -> set[str]:
    rows = await conn.fetch(
        "SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
    )
    return {r["tablename"] for r in rows}


async def _user(conn, subject: str | None = None, idp: str | None = None, status: str = "active") -> tuple[uuid.UUID, str]:
    subject = subject or f"u_{uuid.uuid4().hex[:10]}"
    user_id = uuid.uuid4()
    await conn.execute(
        "INSERT INTO users (id, auth_subject, email, idp_subject, status) VALUES ($1, $2, $3, $4, $5)",
        user_id, subject, f"{subject}@aura.test", idp or subject, status,
    )
    return user_id, subject


async def _workspace(conn, owner: str, kind: str = "team") -> str:
    wid = uuid.uuid4().hex
    await conn.execute(
        "INSERT INTO aura_workspaces (id, kind, name, created_by, personal_owner) VALUES ($1, $2, 'W', $3, $4)",
        wid, kind, owner, owner if kind == "personal" else None,
    )
    return wid


async def _expect_violation(conn, sql: str, *args, exc=None):
    import asyncpg

    with pytest.raises(exc or (asyncpg.IntegrityConstraintViolationError, asyncpg.PostgresError)):
        await conn.execute(sql, *args)


# ------------------------------------------------------------------ clean build


async def test_clean_build_has_exactly_the_unified_tables(head_url) -> None:
    conn = await _connect(head_url)
    try:
        tables = await _tables(conn)
        assert NEW_TABLES <= tables
        assert len(tables) == BASELINE_TABLE_COUNT + len(NEW_TABLES) == 119
        assert await conn.fetchval("SELECT version_num FROM alembic_version") == "0055"
    finally:
        await conn.close()


async def test_no_foreign_key_still_cascades_into_users_or_workspaces(head_url) -> None:
    """Deleting a workspace or an account must never erase content as a side effect (archive instead)."""
    conn = await _connect(head_url)
    try:
        rows = await conn.fetch(
            """
            SELECT conrelid::regclass::text AS child, confrelid::regclass::text AS parent
            FROM pg_constraint
            WHERE contype = 'f' AND confdeltype = 'c' AND confrelid IN ('users'::regclass, 'aura_workspaces'::regclass)
            """
        )
        assert rows == []
    finally:
        await conn.close()


# ------------------------------------------------------------------ upgrade from the baseline


async def test_upgrade_from_the_baseline_keeps_and_backfills_existing_data(baseline_url) -> None:
    conn = await _connect(baseline_url)
    subject = "u_legacy"
    other = "u_other"
    ws_personal, ws_team = uuid.uuid4().hex, uuid.uuid4().hex
    try:
        uid, other_uid = uuid.uuid4(), uuid.uuid4()
        for u, s in ((uid, subject), (other_uid, other)):
            await conn.execute("INSERT INTO users (id, auth_subject, email) VALUES ($1, $2, $3)", u, s, f"{s}@x.test")
        await conn.execute(
            "INSERT INTO aura_workspaces (id, kind, name, created_by, personal_owner) VALUES ($1,'personal','P',$2,$2)",
            ws_personal, subject)
        await conn.execute(
            "INSERT INTO aura_workspaces (id, kind, name, created_by) VALUES ($1,'team','T',$2)", ws_team, subject)
        # a memory revised twice (a -> b -> c) and one never revised
        for mid, nxt in (("m_a", "m_b"), ("m_b", "m_c"), ("m_c", None), ("m_solo", None)):
            await conn.execute(
                "INSERT INTO aura_memories (id, kind, owner_id, content, prov_source, superseded_by) "
                "VALUES ($1,'fact',$2,'c','user',$3)", mid, subject, nxt)
        await conn.execute(
            "INSERT INTO aura_shared_conversations (id, workspace_id, shared_by, source_id, title, messages) "
            "VALUES ('sc1',$1,$2,'src1','T','[]'::jsonb)", ws_team, subject)
        await conn.execute(
            "INSERT INTO aura_subscriptions (workspace_id, plan_id, seats, status, provider, period_start, period_end) "
            "VALUES ($1,'team',3,'active','manual', now(), now() + interval '30 days')", ws_team)
        await conn.execute(
            "INSERT INTO aura_payments (id, workspace_id, plan_id, seats, amount_piastres, method, purpose, status) "
            "VALUES ('pay1',$1,'team',3,90000,'card','initial','paid')", ws_team)
        await conn.execute(
            "INSERT INTO aura_push_devices (user_id, device_id, token, platform, updated_at) "
            "VALUES ($1,'phone-1','tok-1','ios', now())", subject)
        await conn.execute(
            "INSERT INTO aura_remote_links (link_id, owner_id, device_name, daemon_device_id, created_at) "
            "VALUES ('link1',$1,'Laptop','daemon-1', now())", subject)
        for role in ("user", "assistant"):
            await conn.execute(
                "INSERT INTO messages (id, conversation_id, role, content_enc, user_id) VALUES ($1,'chat-old',$2,'gcm2:x',$3)",
                uuid.uuid4(), role, uid)
        await conn.execute("INSERT INTO tasks (id, title_enc, user_id) VALUES ($1,'gcm2:t',$2)", uuid.uuid4(), uid)
    finally:
        await conn.close()

    migrate(baseline_url, "head")

    conn = await _connect(baseline_url)
    try:
        assert await conn.fetchval("SELECT version_num FROM alembic_version") == "0055"
        # identity: the owner key is unchanged and the provider subject is backfilled equal to it
        assert await conn.fetchval("SELECT idp_subject FROM users WHERE auth_subject=$1", subject) == subject
        assert await conn.fetchval("SELECT status FROM users WHERE auth_subject=$1", subject) == "active"
        # memory revisions: one item per chain, numbered in order; the superseded ones say so
        rows = {r["id"]: r for r in await conn.fetch("SELECT id, item_id, revision, state, consent_state FROM aura_memories")}
        assert [rows[i]["item_id"] for i in ("m_a", "m_b", "m_c")] == ["m_a"] * 3
        assert [rows[i]["revision"] for i in ("m_a", "m_b", "m_c")] == [1, 2, 3]
        assert [rows[i]["state"] for i in ("m_a", "m_b", "m_c", "m_solo")] == ["superseded", "superseded", "active", "active"]
        assert rows["m_solo"]["item_id"] == "m_solo" and rows["m_solo"]["consent_state"] == "implicit"
        # a share keeps working: active, never expires (the 30-day policy is prospective)
        share = await conn.fetchrow("SELECT expires_at, revoked_at, revoked_reason FROM aura_shared_conversations WHERE id='sc1'")
        assert (share["expires_at"], share["revoked_at"], share["revoked_reason"]) == (None, None, None)
        # billing: a payer, a first period, history untouched; the historical payment keeps an unknown currency
        assert await conn.fetchval("SELECT count(*) FROM aura_billing_accounts WHERE user_id=$1", subject) == 1
        period = await conn.fetchrow(
            "SELECT plan_id, seats, ends_at FROM aura_subscription_periods WHERE workspace_id=$1", ws_team)
        assert (period["plan_id"], period["seats"], period["ends_at"]) == ("team", 3, None)
        assert await conn.fetchval("SELECT period_id FROM aura_subscriptions WHERE workspace_id=$1", ws_team) is not None
        pay = await conn.fetchrow("SELECT currency, currency_source, kind, invoice_id, invoice_required FROM aura_payments WHERE id='pay1'")
        assert (pay["currency"], pay["currency_source"], pay["kind"], pay["invoice_id"], pay["invoice_required"]) == (None, "unknown", "charge", None, False)
        # devices registered from push tokens and the remote link; the link is tied to its device
        devices = {(r["owner_id"], r["client_device_id"]) for r in await conn.fetch("SELECT owner_id, client_device_id FROM aura_devices")}
        assert devices == {(subject, "phone-1"), (subject, "daemon-1")}
        assert await conn.fetchval("SELECT desktop_device_id IS NOT NULL FROM aura_remote_links WHERE link_id='link1'") is True
        # orphan messages gained a parent conversation, and the new key validated
        assert await conn.fetchval("SELECT count(*) FROM conversations WHERE conversation_key='chat-old' AND user_id=$1", uid) == 1
        assert await conn.fetchval("SELECT count(*) FROM messages WHERE conversation_id='chat-old'") == 2
        assert await conn.fetchval("SELECT convalidated FROM pg_constraint WHERE conname='messages_conversation_fkey'") is True
        # nothing was lost
        assert await conn.fetchval("SELECT count(*) FROM tasks") == 1
        assert len(await _tables(conn)) == 119
    finally:
        await conn.close()


async def test_an_old_gateway_can_still_insert_a_user_after_the_upgrade(head_url) -> None:
    """A gateway older than 0050 inserts users without idp_subject/status: a trigger and defaults keep it valid."""
    conn = await _connect(head_url)
    try:
        await conn.execute("INSERT INTO users (id, auth_subject, email) VALUES ($1,'u_old','old@x.test')", uuid.uuid4())
        row = await conn.fetchrow("SELECT idp_subject, status FROM users WHERE auth_subject='u_old'")
        assert (row["idp_subject"], row["status"]) == ("u_old", "active")
    finally:
        await conn.close()


# ------------------------------------------------------------------ identity: re-registration


async def test_a_fresh_account_for_the_same_login_cannot_reach_the_archived_one(head_url) -> None:
    conn = await _connect(head_url)
    try:
        _, old_key = await _user(conn, subject="u_old_key", idp="idp|alice")
        await conn.execute(
            "INSERT INTO aura_archives (id, scope_type, scope_id, attributed_type, attributed_id, archived_by) "
            "VALUES ('arc1','account',$1,'account',$1,'system')", old_key)
        await conn.execute("UPDATE users SET status='deleted', archived_at=now(), archive_id='arc1' WHERE auth_subject=$1", old_key)
        # the provider returns the same subject: a new account with a NEW internal key is allowed...
        _, new_key = await _user(conn, subject="u_new_key", idp="idp|alice")
        assert new_key != old_key
        # ...and the address is free again, but two live accounts for one login are not
        await _expect_violation(conn, "INSERT INTO users (id, auth_subject, email, idp_subject) VALUES ($1,'u_third','third@x.test','idp|alice')", uuid.uuid4())
        # restoring the old account while the fresh one is live is refused by the database
        await _expect_violation(conn, "UPDATE users SET status='active', archived_at=NULL, archive_id=NULL WHERE auth_subject=$1", old_key)
    finally:
        await conn.close()


# ------------------------------------------------------------------ archive rules


async def test_archive_tables_enforce_their_rules(head_url) -> None:
    conn = await _connect(head_url)
    try:
        await conn.execute(
            "INSERT INTO aura_archives (id, scope_type, scope_id, attributed_type, attributed_id, archived_by) "
            "VALUES ('a1','workspace','w1','workspace','w1','u1')")
        # one live archive per scope
        await _expect_violation(conn, "INSERT INTO aura_archives (id, scope_type, scope_id, attributed_type, attributed_id, archived_by) VALUES ('a2','workspace','w1','workspace','w1','u1')")
        # permanent erasure is not enabled: only 'restore' requests exist
        await _expect_violation(conn, "INSERT INTO aura_archive_requests (id, archive_id, kind, requested_by, identity_verification, reason, scope) VALUES ('r0','a1','erase','u1','v','r','workspace')")
        # a restore needs a different approver than the requester
        await _expect_violation(conn, "INSERT INTO aura_archive_requests (id, archive_id, kind, requested_by, identity_verification, reason, scope, approver) VALUES ('r1','a1','restore','u1','v','r','workspace','u1')")
        await conn.execute("INSERT INTO aura_archive_requests (id, archive_id, kind, requested_by, identity_verification, reason, scope, approver) VALUES ('r2','a1','restore','u1','v','r','workspace','u2')")
        # an archive that has requests or holds cannot be deleted
        await _expect_violation(conn, "DELETE FROM aura_archives WHERE id='a1'")
        # a hold names a whole archive or one record, never half of one
        await _expect_violation(conn, "INSERT INTO aura_archive_holds (id, archive_id, source_table, reason, placed_by) VALUES ('h1','a1','tasks','r','u1')")
        await conn.execute("INSERT INTO aura_archive_holds (id, archive_id, reason, placed_by) VALUES ('h2','a1','legal','u1')")
    finally:
        await conn.close()


async def test_a_withdrawn_memory_must_be_archived(head_url) -> None:
    conn = await _connect(head_url)
    try:
        await conn.execute(
            "INSERT INTO aura_archives (id, scope_type, scope_id, attributed_type, attributed_id, archived_by) "
            "VALUES ('am1','memory_item','mem1','account','u1','u1')")
        await conn.execute("INSERT INTO aura_memories (id, kind, owner_id, content, prov_source) VALUES ('mem1','fact','u1','c','user')")
        await _expect_violation(conn, "UPDATE aura_memories SET consent_state='withdrawn' WHERE id='mem1'")
        await conn.execute("UPDATE aura_memories SET consent_state='withdrawn', archived_at=now(), archive_id='am1', state='archived' WHERE id='mem1'")
    finally:
        await conn.close()


# ------------------------------------------------------------------ billing rules


async def test_billing_rules(head_url) -> None:
    conn = await _connect(head_url)
    try:
        _, owner = await _user(conn)
        ws = await _workspace(conn, owner)
        await conn.execute(
            "INSERT INTO aura_billing_accounts (id, user_id, provider) VALUES ('acct1',$1,'manual')", owner)
        # a payer is a person or an organization, never both or neither
        await _expect_violation(conn, "INSERT INTO aura_billing_accounts (id, provider) VALUES ('acct0','manual')")
        # a period is a term; only one may be open per workspace
        await conn.execute(
            "INSERT INTO aura_subscription_periods (id, workspace_id, account_id, plan_id, seats, status, provider, starts_at) "
            "VALUES ('p1',$1,'acct1','free',1,'active','manual', now())", ws)
        await _expect_violation(conn,
            "INSERT INTO aura_subscription_periods (id, workspace_id, account_id, plan_id, seats, status, provider, starts_at) "
            "VALUES ('p2',$1,'acct1','team',2,'active','manual', now())", ws)
        # a plan change closes the old period, then the new one may open
        await conn.execute("UPDATE aura_subscription_periods SET ends_at = now() + interval '1 second', closed_reason='plan_changed' WHERE id='p1'")
        await conn.execute(
            "INSERT INTO aura_subscription_periods (id, workspace_id, account_id, plan_id, seats, status, provider, starts_at) "
            "VALUES ('p2',$1,'acct1','team',2,'active','manual', now() + interval '1 second')", ws)
        # plans are immutable once published
        await conn.execute("INSERT INTO aura_plans (id, code, version, limits_json) VALUES ('team_v1','team',1,'{}'::jsonb)")
        await _expect_violation(conn, "UPDATE aura_plans SET limits_json='{\"a\":1}'::jsonb WHERE id='team_v1'")
        await _expect_violation(conn, "INSERT INTO aura_plans (id, code, version, limits_json) VALUES ('team_v1b','team',1,'{}'::jsonb)")
        # an invoice cannot be issued without a number; totals add up
        await _expect_violation(conn, "INSERT INTO aura_invoices (id, period_id, status, currency, subtotal_minor, total_minor) VALUES ('i0','p2','issued','EGP',100,100)")
        await _expect_violation(conn, "INSERT INTO aura_invoices (id, period_id, currency, subtotal_minor, tax_minor, total_minor) VALUES ('i0','p2','EGP',100,14,100)")
        await conn.execute("INSERT INTO aura_invoices (id, period_id, number, status, issued_at, currency, subtotal_minor, tax_minor, total_minor) VALUES ('i1','p2','INV-1','issued', now(),'EGP',100,14,114)")
        # payments: a known currency needs a value; an invoice-required payment needs an invoice
        await conn.execute("INSERT INTO aura_payments (id, workspace_id, plan_id, seats, amount_piastres, method, purpose, status) VALUES ('c1',$1,'team',2,11400,'card','initial','paid')", ws)
        await _expect_violation(conn, "UPDATE aura_payments SET currency_source='recorded' WHERE id='c1'")
        await _expect_violation(conn, "UPDATE aura_payments SET currency='EGP' WHERE id='c1'")
        await _expect_violation(conn, "UPDATE aura_payments SET invoice_required=true WHERE id='c1'")
        await conn.execute("UPDATE aura_payments SET currency='EGP', currency_source='recorded', invoice_id='i1', invoice_required=true WHERE id='c1'")
        # a refund is a row that names its charge; a charge cannot name a parent
        await _expect_violation(conn, "INSERT INTO aura_payments (id, workspace_id, plan_id, seats, amount_piastres, method, purpose, status, kind) VALUES ('r0',$1,'team',2,100,'card','initial','paid','refund')", ws)
        await conn.execute("INSERT INTO aura_payments (id, workspace_id, plan_id, seats, amount_piastres, method, purpose, status, kind, parent_id) VALUES ('r1',$1,'team',2,100,'card','initial','paid','refund','c1')", ws)
        await _expect_violation(conn, "DELETE FROM aura_payments WHERE id='c1'")
    finally:
        await conn.close()


async def test_currency_attestations_are_super_admin_evidence_and_append_only(head_url) -> None:
    conn = await _connect(head_url)
    try:
        _, owner = await _user(conn)
        ws = await _workspace(conn, owner)
        await conn.execute("INSERT INTO aura_payments (id, workspace_id, plan_id, seats, amount_piastres, method, purpose, status) VALUES ('h1',$1,'team',1,100,'card','initial','paid')", ws)
        base = "INSERT INTO aura_payment_currency_attestations (id, payment_id, currency, evidence_kind, evidence_ref, attested_by, attested_role{extra}) VALUES ($1,'h1','EGP','bank_transaction','stmt-2026-01-14','sa1','{role}'{vals})"
        await _expect_violation(conn, base.format(extra="", role="Admin", vals=""), "att0")
        await conn.execute(base.format(extra="", role="SuperAdmin", vals=""), "att1")
        # a correction supersedes; the earlier row can neither be edited nor deleted
        await conn.execute(base.format(extra=", supersedes_id", role="SuperAdmin", vals=",'att1'").replace("'EGP'", "'USD'"), "att2")
        await _expect_violation(conn, "UPDATE aura_payment_currency_attestations SET currency='EGP' WHERE id='att1'")
        await _expect_violation(conn, "DELETE FROM aura_payment_currency_attestations WHERE id='att1'")
        # the chain stays linear: a row can be superseded only once
        await _expect_violation(conn, base.format(extra=", supersedes_id", role="SuperAdmin", vals=",'att1'"), "att3")
    finally:
        await conn.close()


# ------------------------------------------------------------------ files, uploads, sync


async def test_file_version_rules(head_url) -> None:
    conn = await _connect(head_url)
    try:
        _, owner = await _user(conn)
        ws = await _workspace(conn, owner)
        h = "a" * 64
        await conn.execute("INSERT INTO aura_code_projects (id, workspace_id, name_enc, created_by) VALUES ('proj1',$1,'enc','u')", ws)
        await conn.execute("INSERT INTO aura_files (id, project_id, logical_path_enc, path_bidx) VALUES ('f1','proj1','enc',$1)", h)
        # one active path per project
        await _expect_violation(conn, "INSERT INTO aura_files (id, project_id, logical_path_enc, path_bidx) VALUES ('f2','proj1','enc',$1)", h)
        await conn.execute("INSERT INTO aura_file_versions (id, file_id, revision, object_key, sha256, byte_size) VALUES ('v1','f1',1,'k/1',$1,10)", h)
        await conn.execute("INSERT INTO aura_file_versions (id, file_id, revision, object_key, sha256, byte_size) VALUES ('v2','f1',2,'k/2',$1,12)", h)
        await _expect_violation(conn, "INSERT INTO aura_file_versions (id, file_id, revision, object_key, sha256, byte_size) VALUES ('v1b','f1',2,'k/3',$1,12)", h)
        await _expect_violation(conn, "UPDATE aura_file_versions SET byte_size=1 WHERE id='v1'")
        # the current version must be one of the file's own
        await conn.execute("INSERT INTO aura_files (id, project_id, logical_path_enc, path_bidx) VALUES ('f3','proj1','enc',$1)", "b" * 64)
        await conn.execute("INSERT INTO aura_file_versions (id, file_id, revision, object_key, sha256, byte_size) VALUES ('v3','f3',1,'k/4',$1,1)", h)
        await _expect_violation(conn, "UPDATE aura_files SET current_version_id='v3' WHERE id='f1'")
        await conn.execute("UPDATE aura_files SET current_version_id='v2' WHERE id='f1'")
        # pruning may remove an old version but never the current one
        await conn.execute("DELETE FROM aura_file_versions WHERE id='v1'")
        await _expect_violation(conn, "DELETE FROM aura_file_versions WHERE id='v2'")
    finally:
        await conn.close()


async def test_upload_sessions_stay_open_at_most_24_hours_and_floors_only_rise(head_url) -> None:
    conn = await _connect(head_url)
    try:
        _, owner = await _user(conn)
        ws = await _workspace(conn, owner)
        h = "c" * 64
        ok = "INSERT INTO aura_upload_sessions (id, uploader_id, workspace_id, object_key, sha256, byte_size, created_at, expires_at) VALUES ($1,'u',$2,$3,$4,1, now(), now() + $5::interval)"
        await conn.execute(ok, "s1", ws, "k/u1", h, timedelta(hours=24))
        await _expect_violation(conn, ok, "s2", ws, "k/u2", h, timedelta(hours=25))
        user_id, _ = await _user(conn)
        await conn.execute("INSERT INTO aura_sync_watermarks (id, user_id, min_cursor) VALUES ('w1',$1,100)", user_id)
        await _expect_violation(conn, "INSERT INTO aura_sync_watermarks (id, user_id, min_cursor) VALUES ('w2',$1,5)", user_id)
        await conn.execute("UPDATE aura_sync_watermarks SET min_cursor = 200 WHERE id='w1'")
        await _expect_violation(conn, "UPDATE aura_sync_watermarks SET min_cursor = 150 WHERE id='w1'")
    finally:
        await conn.close()


# ------------------------------------------------------------------ shared knowledge


async def test_knowledge_lifecycle_rules(head_url) -> None:
    conn = await _connect(head_url)
    try:
        # a dynamic claim, once approved, must be verified, reviewed within 30 days and valid at most 90
        base = "INSERT INTO aura_claims (id, statement, topic, status, volatility, last_verified_at, next_review_at, valid_until) VALUES ($1,'s','t','approved','dynamic', now(), now() + $2::interval, now() + $3::interval)"
        await conn.execute(base, "c_ok", timedelta(days=30), timedelta(days=90))
        await _expect_violation(conn, base, "c_late_review", timedelta(days=31), timedelta(days=90))
        await _expect_violation(conn, base, "c_long_validity", timedelta(days=30), timedelta(days=91))
        await _expect_violation(conn, "INSERT INTO aura_claims (id, statement, topic, status, volatility) VALUES ('c_unverified','s','t','approved','dynamic')")
        await conn.execute("INSERT INTO aura_claims (id, statement, topic, volatility) VALUES ('c_pending','s','t','dynamic')")
        # versions are immutable and a predecessor must belong to the same claim
        await conn.execute("INSERT INTO aura_knowledge_versions (id, claim_id, statement_snapshot, effective_at) VALUES ('kv1','c_ok','s', now())")
        await _expect_violation(conn, "UPDATE aura_knowledge_versions SET statement_snapshot='x' WHERE id='kv1'")
        await conn.execute("INSERT INTO aura_knowledge_versions (id, claim_id, statement_snapshot, effective_at) VALUES ('kv_other','c_pending','s', now())")
        await _expect_violation(conn, "INSERT INTO aura_knowledge_versions (id, claim_id, previous_version_id, statement_snapshot, effective_at) VALUES ('kv2','c_ok','kv_other','s', now())")
        await conn.execute("INSERT INTO aura_knowledge_versions (id, claim_id, previous_version_id, statement_snapshot, effective_at) VALUES ('kv3','c_ok','kv1','s', now())")
        # only a public document may support a shared claim
        await conn.execute("INSERT INTO aura_documents (id, version, content, content_hash, owner_id) VALUES ('d_pub',1,'c','h',NULL)")
        await conn.execute("INSERT INTO aura_documents (id, version, content, content_hash, owner_id) VALUES ('d_priv',1,'c','h','someone')")
        await conn.execute("INSERT INTO aura_claim_evidence (claim_id, document_id, document_version, excerpt_ref, stance) VALUES ('c_ok','d_pub',1,'p1','supports')")
        await conn.execute("INSERT INTO aura_claim_evidence (claim_id, document_id, document_version, excerpt_ref, stance) VALUES ('c_ok','d_pub',1,'p2','contradicts')")
        await _expect_violation(conn, "INSERT INTO aura_claim_evidence (claim_id, document_id, document_version, excerpt_ref, stance) VALUES ('c_ok','d_priv',1,'p1','supports')")
        # knowledge history is append-only
        await conn.execute("INSERT INTO aura_change_events (id, actor_ref, actor_kind, action, target_type, target_ref, outcome) VALUES ('ce1','svc','service','approve','claim','c_ok','ok')")
        await _expect_violation(conn, "UPDATE aura_change_events SET outcome='x' WHERE id='ce1'")
        await _expect_violation(conn, "DELETE FROM aura_change_events WHERE id='ce1'")
    finally:
        await conn.close()


# ------------------------------------------------------------------ the knowledge role (A1)


async def test_the_knowledge_role_cannot_write_private_tables(head_url) -> None:
    """One database, one dedicated role for shared-knowledge writes: it can write shared knowledge and
    nothing private, including the private rows of the three tables that hold both kinds."""
    import asyncpg

    admin = await _connect(head_url)
    role = f"aura_knowledge_writer_{uuid.uuid4().hex[:6]}"
    try:
        await admin.execute(f"CREATE ROLE {role} LOGIN PASSWORD 'kw-test'")
        await admin.execute("SELECT aura_grant_knowledge_writer($1)", role)
        _, owner = await _user(admin)
        await admin.execute("INSERT INTO aura_documents (id, version, content, content_hash, owner_id) VALUES ('private-doc',1,'secret','h',$1)", owner)
        await admin.execute("INSERT INTO aura_knowledge_sources (id, type, uri, owner_id) VALUES ('private-src','url','http://x',$1)", owner)

        # connect as the role (same server and database, different credentials)
        from urllib.parse import urlsplit, urlunsplit

        parts = urlsplit(head_url)
        netloc = f"{role}:kw-test@{parts.hostname}" + (f":{parts.port}" if parts.port else "")
        role_url = urlunsplit(parts._replace(netloc=netloc)) if parts.hostname else None
        if role_url is None:  # socket-style URL (?host=/path): rebuild with the role as the user
            role_url = head_url.replace("postgresql://" + (parts.username or ""), f"postgresql://{role}:kw-test", 1)
        kw = await asyncpg.connect(role_url)
        try:
            # every private table: denied
            for table, cols, vals in [
                ("tasks", "id, title_enc, user_id", "gen_random_uuid(), 'x', gen_random_uuid()"),
                ("users", "id, auth_subject, email", "gen_random_uuid(), 'z', 'z@x.test'"),
                ("aura_workspaces", "id, kind, name, created_by", "repeat('e',32), 'team', 'n', 'u'"),
                ("aura_memories", "id, kind, owner_id, content, prov_source", "'km', 'fact', 'u', 'c', 'x'"),
                ("aura_payments", "id, plan_id, seats, amount_piastres, method, purpose, status", "'kp','free',1,1,'m','initial','paid'"),
                ("aura_archives", "id, scope_type, scope_id, attributed_type, attributed_id, archived_by", "'ka','workspace','w','workspace','w','u'"),
            ]:
                with pytest.raises(asyncpg.InsufficientPrivilegeError):
                    await kw.execute(f"INSERT INTO {table} ({cols}) VALUES ({vals})")
            with pytest.raises(asyncpg.InsufficientPrivilegeError):
                await kw.fetch("SELECT * FROM tasks")
            # the mixed tables: public rows only
            await kw.execute("INSERT INTO aura_documents (id, version, content, content_hash, owner_id) VALUES ('shared-doc',1,'public','h',NULL)")
            with pytest.raises(asyncpg.PostgresError):
                await kw.execute("INSERT INTO aura_documents (id, version, content, content_hash, owner_id) VALUES ('sneaky',1,'x','h',$1)", owner)
            assert await kw.execute("UPDATE aura_documents SET content='tampered' WHERE id='private-doc'") == "UPDATE 0"
            assert await kw.execute("DELETE FROM aura_knowledge_sources WHERE id='private-src'") == "DELETE 0"
            assert {r["id"] for r in await kw.fetch("SELECT id FROM aura_documents")} == {"shared-doc"}
            # the knowledge tables: allowed
            await kw.execute("INSERT INTO aura_claims (id, statement, topic, volatility) VALUES ('kc','s','t','stable')")
            await kw.execute("INSERT INTO aura_change_events (id, actor_ref, actor_kind, action, target_type, target_ref, outcome) VALUES ('kce','role','service','create','claim','kc','ok')")
            with pytest.raises(asyncpg.PostgresError):  # history stays append-only even for its own writer
                await kw.execute("DELETE FROM aura_change_events WHERE id='kce'")
        finally:
            await kw.close()
        # the private document was never touched
        assert await admin.fetchval("SELECT content FROM aura_documents WHERE id='private-doc'") == "secret"
    finally:
        await admin.execute("DROP OWNED BY " + role)
        await admin.execute("DROP ROLE IF EXISTS " + role)
        await admin.close()
