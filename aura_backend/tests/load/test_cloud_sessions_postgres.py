"""Cloud sessions (migration 0048) against a real Postgres.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN. The database is
built by ``alembic upgrade head``. What the in-memory store cannot show: the one-open-session rule is
the *database's* (two pools racing, and a raw INSERT that bypasses the adapter is refused), the payload
is ciphertext in the column and bound to its row, and timestamptz/JSONB round-trip.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from aura_core.adapters.field_crypto import FieldCipher
from aura_core.adapters.postgres_cloud_sessions import PostgresCloudSessionStore
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.domain.cloud_sessions import CloudSession, CloudSessionPayload
from aura_core.domain.errors import DataIntegrityError
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load
_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)
KEY = Fernet.generate_key().decode()  # generated per run; never a stored secret


@pytest.fixture
async def stores():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "cloud_sessions") as url:
        a, b = PostgresPool(url, min_size=1, max_size=4), PostgresPool(url, min_size=1, max_size=4)
        cipher = FieldCipher([KEY])
        try:
            yield (url, PostgresCloudSessionStore(url, pool=a, cipher=cipher),
                   PostgresCloudSessionStore(url, pool=b, cipher=cipher), a)
        finally:
            await a.close()
            await b.close()


def _s(sid: str, owner: str = "alice", repo: str = "acme/app", **kw) -> CloudSession:
    return CloudSession(session_id=sid, owner_id=owner, repo=repo, status="running",
                        created_at=T0, updated_at=T0, last_activity_at=T0, **kw)


async def test_concurrent_creates_across_workers_make_one_row(stores) -> None:
    _, a, b, pool = stores
    results = await asyncio.gather(*(s.create_or_get(_s(f"s{i}")) for i, s in enumerate([a, b] * 6)))
    assert sum(1 for _, created in results if created) == 1
    assert len({r.session_id for r, _ in results}) == 1
    async with (await pool._get_pool()).acquire() as conn:
        assert await conn.fetchval("SELECT count(*) FROM aura_cloud_sessions") == 1


async def test_the_database_itself_refuses_a_second_open_session(stores) -> None:
    import asyncpg

    _, a, _, pool = stores
    await a.create_or_get(_s("s1"))
    async with (await pool._get_pool()).acquire() as conn:
        with pytest.raises(asyncpg.UniqueViolationError):
            await conn.execute(
                "INSERT INTO aura_cloud_sessions (owner_id, session_id, repo, status, created_at, updated_at, "
                "last_activity_at) VALUES ('alice', 'raw', 'ACME/APP', 'running', now(), now(), now())")
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(
                "INSERT INTO aura_cloud_sessions (owner_id, session_id, repo, status, created_at, updated_at, "
                "last_activity_at) VALUES ('alice', 'bad', 'x/y', 'sleeping', now(), now(), now())")


async def test_case_slot_owner_and_archive_semantics(stores) -> None:
    _, a, b, _ = stores
    first, _ = await a.create_or_get(_s("s1"))
    again, created = await b.create_or_get(_s("s2", repo="Acme/APP"))
    assert not created and again.session_id == "s1" and again.repo == "acme/app"
    assert (await a.create_or_get(_s("s3", "bob")))[1]
    await a.archive("alice", "s1", T0 + timedelta(hours=1))
    assert (await b.create_or_get(_s("s4")))[1]
    assert [r.session_id for r in await a.list("alice")] == ["s4"]
    assert {r.session_id for r in await a.list("alice", include_archived=True)} == {"s1", "s4"}
    assert await a.get("bob", "s1") is None and await a.delete("bob", "s1") is False
    assert await a.delete("alice", "s1") is True and await a.get("alice", "s1") is None


async def test_payload_is_ciphertext_in_the_column_and_round_trips(stores) -> None:
    _, a, _, pool = stores
    secret = CloudSessionPayload(title="Fix PELICAN-7731", text="rm -rf secrets", output="token=abc",
                                 events=({"kind": "step", "text": "ran tests"},))
    await a.create_or_get(_s("s1", payload=secret))
    async with (await pool._get_pool()).acquire() as conn:
        raw = await conn.fetchval("SELECT payload::text FROM aura_cloud_sessions WHERE session_id = 's1'")
    assert "aura-enc:v1:" in raw
    for leaked in ("PELICAN", "rm -rf", "token=abc", "ran tests"):
        assert leaked not in raw
    got = await a.get("alice", "s1")
    assert got.payload == secret and got.created_at == T0 and got.archived_at is None
    later = T0 + timedelta(minutes=3)
    upd = await a.update("alice", "s1", at=later, status="waiting_approval",
                         payload=CloudSessionPayload(title="t2", output="o2"))
    assert upd.payload.title == "t2" and upd.status == "waiting_approval" and upd.last_activity_at == later
    only_status = await a.update("alice", "s1", at=later, status="done")
    assert only_status.payload.title == "t2"  # status-only update leaves the sealed payload alone


async def test_a_conditional_update_has_one_winner_across_workers(stores) -> None:
    _, a, b, _ = stores
    await a.create_or_get(_s("s1"))
    for n in range(1, 6):
        read = await a.get("alice", "s1")
        got = await asyncio.gather(*(
            s.update("alice", "s1", at=T0 + timedelta(minutes=n, microseconds=i + 1), status="done",
                     if_updated_at=read.updated_at) for i, s in enumerate([a, b] * 4)))
        assert sum(1 for row in got if row is not None) == 1


async def test_a_payload_moved_to_another_row_fails_authentication(stores) -> None:
    _, a, _, pool = stores
    await a.create_or_get(_s("s1", payload=CloudSessionPayload(title="alice only")))
    await a.create_or_get(_s("s2", "bob", "acme/other"))
    async with (await pool._get_pool()).acquire() as conn:
        await conn.execute(
            "UPDATE aura_cloud_sessions b SET payload = a.payload FROM aura_cloud_sessions a "
            "WHERE a.session_id = 's1' AND b.session_id = 's2'")
    with pytest.raises(DataIntegrityError):
        await a.get("bob", "s2")


async def test_downgrade_removes_the_table_and_upgrade_restores_it() -> None:
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    from tests.postgres_migrations import alembic

    async with migrated_database(_URL, "cloud_sessions_rt") as url:
        import asyncpg

        assert (r := alembic(url, "downgrade", "0047")).returncode == 0, r.stderr[-1500:]
        conn = await asyncpg.connect(url)
        try:
            assert await conn.fetchval("SELECT to_regclass('aura_cloud_sessions')") is None
        finally:
            await conn.close()
        assert (r := alembic(url, "upgrade", "0048")).returncode == 0, r.stderr[-1500:]


async def test_list_refs_finds_old_rows_across_owners_without_decrypting(stores) -> None:
    """WP-07: the retention query. Metadata only, so a row whose key is lost is still found and deletable."""
    url, store, _, pool = stores
    old, fresh = T0 - timedelta(days=31), T0 - timedelta(days=29)
    for sid, owner, repo, at in (("o1", "alice", "acme/a", old), ("o2", "bob", "acme/a", old),
                                 ("n1", "alice", "acme/b", fresh)):
        await store.create_or_get(_s(sid, owner, repo, payload=CloudSessionPayload(title="x")))
        await store.update(owner, sid, at=at)

    cutoff = T0 - timedelta(days=30)
    due = await store.list_refs(inactive_before=cutoff)
    assert [(r.owner_id, r.session_id) for r in due] == [("alice", "o1"), ("bob", "o2")]
    assert [r.session_id for r in await store.list_refs(owner_id="alice")] == ["o1", "n1"]
    assert [r.session_id for r in await store.list_refs(owner_id="bob", session_id="o1")] == []

    wrong_key = PostgresCloudSessionStore(url, pool=pool, cipher=FieldCipher([Fernet.generate_key().decode()]))
    assert len(await wrong_key.list_refs(inactive_before=cutoff)) == 2  # no decryption needed
    assert await wrong_key.delete("alice", "o1") is True


async def test_two_workers_editing_one_payload_lose_nothing(stores) -> None:
    """The conversation and the repository copy's progress share one encrypted payload. Each edit reads
    and writes it under the row's lock, so edits from two workers at once all stay."""
    _, a, b, _pool = stores
    await a.create_or_get(_s("s1"))

    def add(n: int):
        return lambda p: CloudSessionPayload(title=p.title, text=p.text, output=p.output,
                                             events=(*p.events, {"id": f"e{n}"}), clone=p.clone)

    await asyncio.gather(*(s.edit_payload("alice", "s1", add(n), at=T0) for n, s in enumerate([a, b] * 10)))
    found = await a.get("alice", "s1")
    assert {e["id"] for e in found.payload.events} == {f"e{n}" for n in range(20)}
    assert await b.edit_payload("mallory", "s1", add(99), at=T0) is None
    assert len((await a.get("alice", "s1")).payload.events) == 20
