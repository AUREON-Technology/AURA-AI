"""KAN-230 against a real migrated Postgres: tombstone purge, the resync signal, the bounded
unpaged pull, and the per-user push quotas, driven through the real ``/api/v3/sync`` routes.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN.
"""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
USER = {"uid": "sync-retention-user", "email": "retention@example.com"}


@pytest.fixture
async def stack(monkeypatch):
    """A migrated database, the legacy ORM engine pointed at it, and an ASGI client for the sync router."""
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    import httpx
    from fastapi import FastAPI

    import infrastructure.db.base as db_base
    import infrastructure.db.models  # noqa: F401
    from api.v2 import sync
    from config import settings
    from services import sync_retention
    from services.jwt_auth import verify_access_token

    async with migrated_database(_URL, "syncret") as url:
        monkeypatch.setattr(settings, "database_url", url.replace("postgresql://", "postgresql+asyncpg://", 1))
        db_base._engine = None
        db_base._session_factory = None
        sync_retention.forget_usage()
        app = FastAPI()
        app.include_router(sync.router)
        app.dependency_overrides[verify_access_token] = lambda: dict(USER)
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield type("Stack", (), {"client": client, "url": url, "sync": sync, "retention": sync_retention})
        await db_base.get_engine().dispose()
        db_base._engine = None
        db_base._session_factory = None


async def _user_id(url: str) -> uuid.UUID:
    import asyncpg

    conn = await asyncpg.connect(url)
    try:
        return await conn.fetchval("SELECT id FROM users WHERE auth_subject = $1", USER["uid"])
    finally:
        await conn.close()


async def _seed_user(stack) -> uuid.UUID:
    response = await stack.client.get("/api/v3/sync")  # creates the account
    assert response.status_code == 200
    return await _user_id(stack.url)


def _mutation(task_id: uuid.UUID, title: str = "gcm2:x:y:z", *, op: str = "upsert") -> dict:
    return {"table": "tasks", "op": op, "id": str(task_id), "client_updated_at": "2026-01-01T00:00:00Z",
            "payload": None if op == "delete" else {"title_enc": title, "priority": "high"}}


async def _insert_tasks(url: str, user: uuid.UUID, count: int, *, deleted_days_ago: int | None) -> None:
    import asyncpg

    conn = await asyncpg.connect(url)
    try:
        await conn.execute(
            "INSERT INTO tasks (id, title_enc, user_id, deleted_at) "
            "SELECT gen_random_uuid(), CASE WHEN $3::int IS NULL THEN 'gcm2:a:b:c' ELSE '' END, $1, "
            "CASE WHEN $3::int IS NULL THEN NULL ELSE now() - ($3::int * interval '1 day') END "
            "FROM generate_series(1, $2)", user, count, deleted_days_ago)
    finally:
        await conn.close()


async def _count(url: str, where: str = "true") -> int:
    import asyncpg

    conn = await asyncpg.connect(url)
    try:
        return await conn.fetchval(f"SELECT count(*) FROM tasks WHERE {where}")  # noqa: S608
    finally:
        await conn.close()


class TestTombstoneGc:
    async def test_ten_thousand_old_tombstones_are_purged_and_a_stale_cursor_must_resync(self, stack) -> None:
        user = await _seed_user(stack)
        stale = (await stack.client.get("/api/v3/sync?limit=10")).json()["cursor"]   # a device's cursor, from before
        await _insert_tasks(stack.url, user, 10_000, deleted_days_ago=200)     # long past the 90-day window
        await _insert_tasks(stack.url, user, 50, deleted_days_ago=5)           # a recent delete: must stay
        await _insert_tasks(stack.url, user, 30, deleted_days_ago=None)        # live rows: must stay
        assert await _count(stack.url) == 10_080

        from infrastructure.db.base import get_session_factory

        report = await stack.retention.purge_tombstones(get_session_factory(), max_age_days=90)

        assert report["status"] == "ok" and report["purged"] == {"tasks": 10_000}
        assert await _count(stack.url) == 80
        assert await _count(stack.url, "deleted_at IS NOT NULL") == 50
        # A purge is idempotent.
        again = await stack.retention.purge_tombstones(get_session_factory(), max_age_days=90)
        assert again["total"] == 0

        # The device whose cursor predates the purge is told to start over, and gets no rows.
        behind = (await stack.client.get("/api/v3/sync", params={"since": stale, "limit": 100})).json()
        assert behind["resync_required"] is True and behind["cursor"] == "" and not any(behind["data"].values())

        # A new device, and one that resyncs from scratch, are not.
        first = (await stack.client.get("/api/v3/sync", params={"limit": 100})).json()
        assert first["resync_required"] is False and len(first["data"]["tasks"]) == 80
        # ... and its fresh cursor is ahead of the watermark, so its next pull is a normal one.
        later = (await stack.client.get("/api/v3/sync", params={"since": first["cursor"], "limit": 100})).json()
        assert later["resync_required"] is False

    async def test_no_purge_means_no_watermark_and_no_forced_resync(self, stack) -> None:
        await _seed_user(stack)
        cursor = (await stack.client.get("/api/v3/sync", params={"limit": 10})).json()["cursor"]
        body = (await stack.client.get("/api/v3/sync", params={"since": cursor, "limit": 10})).json()
        assert body["resync_required"] is False

    async def test_a_disabled_window_keeps_every_tombstone(self, stack) -> None:
        user = await _seed_user(stack)
        await _insert_tasks(stack.url, user, 20, deleted_days_ago=999)
        from infrastructure.db.base import get_session_factory

        report = await stack.retention.purge_tombstones(get_session_factory(), max_age_days=0)
        assert report["status"] == "disabled" and await _count(stack.url) == 20


class TestBoundedPull:
    async def test_a_pull_without_limit_is_capped_and_pageable(self, stack, monkeypatch) -> None:
        user = await _seed_user(stack)
        await _insert_tasks(stack.url, user, 250, deleted_days_ago=None)
        monkeypatch.setattr(stack.sync, "MAX_PULL_LIMIT", 100)

        first = (await stack.client.get("/api/v3/sync")).json()      # no limit at all
        assert len(first["data"]["tasks"]) == 100, "capped at MAX_PULL_LIMIT, not the whole account"
        assert first["has_more"] is True and first["next_page"]

        rows, page = list(first["data"]["tasks"]), first["next_page"]
        while page:
            body = (await stack.client.get("/api/v3/sync", params={"page": page})).json()
            rows += body["data"]["tasks"]
            page = body["next_page"] if body["has_more"] else None
        assert len(rows) == 250 and len({r["id"] for r in rows}) == 250

    async def test_a_limit_above_the_maximum_is_clamped(self, stack, monkeypatch) -> None:
        user = await _seed_user(stack)
        await _insert_tasks(stack.url, user, 30, deleted_days_ago=None)
        monkeypatch.setattr(stack.sync, "MAX_PULL_LIMIT", 10)
        body = (await stack.client.get("/api/v3/sync", params={"limit": 1_000_000})).json()
        assert len(body["data"]["tasks"]) == 10 and body["has_more"] is True


class TestPushQuota:
    async def test_pushes_over_the_row_quota_are_refused_but_edits_and_deletes_are_not(self, stack, monkeypatch) -> None:
        monkeypatch.setenv("AURA_SYNC_MAX_ROWS_PER_USER", "5")
        monkeypatch.setattr(stack.retention, "USAGE_TTL_S", 0.0)
        ids = [uuid.uuid4() for _ in range(8)]
        results = (await stack.client.post("/api/v3/sync", json={"mutations": [_mutation(i) for i in ids]})).json()
        assert [r["status"] for r in results] == ["applied"] * 5 + ["error"] * 3
        refused = results[5]
        assert refused["retryable"] is False and "row quota" in refused["detail"]

        edit = (await stack.client.post("/api/v3/sync", json={"mutations": [
            {**_mutation(ids[0], "gcm2:new:v:v"), "client_updated_at": "2026-02-01T00:00:00Z"}]})).json()
        assert edit[0]["status"] == "applied", "an edit adds no row, so it is never refused"
        gone = (await stack.client.post("/api/v3/sync", json={"mutations": [
            {**_mutation(ids[1], op="delete"), "client_updated_at": "2026-03-01T00:00:00Z"}]})).json()
        assert gone[0]["status"] == "applied", "a delete is never refused: it is how a person gets under the quota"

    async def test_pushes_over_the_ciphertext_quota_are_refused(self, stack, monkeypatch) -> None:
        monkeypatch.setenv("AURA_SYNC_MAX_CIPHERTEXT_BYTES_PER_USER", "200")
        monkeypatch.setattr(stack.retention, "USAGE_TTL_S", 0.0)
        small = (await stack.client.post("/api/v3/sync", json={"mutations": [_mutation(uuid.uuid4(), "gcm2:" + "a" * 50)]})).json()
        big = (await stack.client.post("/api/v3/sync", json={"mutations": [_mutation(uuid.uuid4(), "gcm2:" + "b" * 500)]})).json()
        assert small[0]["status"] == "applied"
        assert big[0]["status"] == "error" and "storage quota" in big[0]["detail"] and big[0]["retryable"] is False

    async def test_zero_disables_a_quota(self, stack, monkeypatch) -> None:
        monkeypatch.setenv("AURA_SYNC_MAX_ROWS_PER_USER", "0")
        monkeypatch.setenv("AURA_SYNC_MAX_CIPHERTEXT_BYTES_PER_USER", "0")
        results = (await stack.client.post("/api/v3/sync", json={"mutations": [_mutation(uuid.uuid4()) for _ in range(6)]})).json()
        assert [r["status"] for r in results] == ["applied"] * 6

    async def test_one_persons_quota_is_not_anothers(self, stack, monkeypatch) -> None:
        monkeypatch.setenv("AURA_SYNC_MAX_ROWS_PER_USER", "2")
        monkeypatch.setattr(stack.retention, "USAGE_TTL_S", 0.0)
        first = (await stack.client.post("/api/v3/sync", json={"mutations": [_mutation(uuid.uuid4()) for _ in range(3)]})).json()
        assert [r["status"] for r in first] == ["applied", "applied", "error"]
        from fastapi import FastAPI  # a second person, same database
        import httpx
        from services.jwt_auth import verify_access_token

        app = FastAPI()
        app.include_router(stack.sync.router)
        app.dependency_overrides[verify_access_token] = lambda: {"uid": "someone-else", "email": "else@example.com"}
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as other:
            theirs = (await other.post("/api/v3/sync", json={"mutations": [_mutation(uuid.uuid4()) for _ in range(2)]})).json()
        assert [r["status"] for r in theirs] == ["applied", "applied"]


class TestBeforeTheMigration:
    async def test_a_pull_still_works_when_the_watermark_table_does_not_exist(self, stack) -> None:
        """Code deployed ahead of migration 0058 (or a schema built without Alembic, as the legacy
        integration test does) must not turn every pull into a 500."""
        import asyncpg

        await _seed_user(stack)
        conn = await asyncpg.connect(stack.url)
        try:
            await conn.execute("DROP TABLE aura_sync_state")
        finally:
            await conn.close()
        body = await stack.client.get("/api/v3/sync", params={"since": "txid:1", "limit": 10})
        assert body.status_code == 200 and body.json()["resync_required"] is False
