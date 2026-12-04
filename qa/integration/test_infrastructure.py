"""The real stores and workers behind the gateway, checked directly."""

from __future__ import annotations

import asyncio
import os
import uuid

import httpx
import pytest

from conftest import evidence


def query(sql: str, *args):
    asyncpg = pytest.importorskip("asyncpg")

    async def run():
        connection = await asyncpg.connect(os.environ["AURA_DATABASE_URL"])
        try:
            return await connection.fetch(sql, *args)
        finally:
            await connection.close()

    return asyncio.run(run())


class TestPostgres:
    def test_migrations_are_at_the_single_head(self):
        from alembic.config import Config
        from alembic.script import ScriptDirectory

        heads = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
        assert len(heads) == 1, f"branched migration history: {heads}"
        applied = [r["version_num"] for r in query("select version_num from alembic_version")]
        assert applied == list(heads)

    def test_an_ingested_document_is_persisted_with_its_owner(self, client, alice):
        response = client.post("/api/v3/knowledge/documents", headers=alice.headers,
                               json={"title": "Persisted", "content": f"row {uuid.uuid4().hex}"})
        assert response.status_code == 200, evidence(response)
        document = response.json()["document_id"]
        tables = [r["table_name"] for r in query(
            "select table_name from information_schema.columns where table_schema='public' "
            "and column_name='owner_id' intersect select table_name from information_schema.columns "
            "where table_schema='public' and column_name='id' and table_name like '%document%'")]
        assert tables, "no document table with an owner column"
        found = [t for t in tables if query(f'select owner_id from "{t}" where id=$1', document)]
        assert found, f"document {document} not found in {tables}"
        assert query(f'select owner_id from "{found[0]}" where id=$1', document)[0]["owner_id"] == alice.uid


class TestQdrant:
    def test_vectors_reach_the_vector_store(self, client, alice):
        url = os.environ["AURA_QDRANT_URL"]

        def points() -> int:
            names = [c["name"] for c in httpx.get(f"{url}/collections", timeout=20).json()["result"]["collections"]]
            return sum(httpx.post(f"{url}/collections/{n}/points/count", json={"exact": True}, timeout=20)
                       .json()["result"]["count"] for n in names)

        client.get("/api/v3/knowledge", headers=alice.headers)
        before = points() if httpx.get(f"{url}/collections", timeout=20).json()["result"]["collections"] else 0
        response = client.post("/api/v3/knowledge/documents", headers=alice.headers,
                               json={"title": "Vectors", "content": f"embed me {uuid.uuid4().hex}"})
        assert response.status_code == 200, evidence(response)
        assert points() >= before + response.json()["chunks"] >= before + 1


class TestRedis:
    def test_the_gateway_writes_session_state_to_redis(self, client, alice):
        redis = pytest.importorskip("redis")
        session = f"redis-{uuid.uuid4().hex}"
        response = client.post("/api/v3/chat", headers=alice.headers,
                               json={"message": "persist me", "session_id": session})
        assert response.status_code == 200, evidence(response)
        store = redis.Redis.from_url(os.environ["AURA_REDIS_URL"])
        keys = list(store.scan_iter(match=f"*{session}*", count=500))
        assert keys, "no Redis key carries the session id"
        assert any(alice.uid.encode() in key for key in keys), f"session key is not owner-scoped: {keys}"
        assert all(store.ttl(key) > 0 for key in keys), "session state has no expiry"


class TestCelery:
    def test_a_worker_answers_and_serves_every_queue(self):
        from celery_app import celery_app

        inspect = celery_app.control.inspect(timeout=15)
        assert inspect.ping(), "no Celery worker replied"
        queues = {q["name"] for replies in (inspect.active_queues() or {}).values() for q in replies}
        assert {"realtime", "ingestion", "learning"} <= queues, queues

    def test_every_scheduled_task_is_registered_on_a_worker(self):
        from celery_app import celery_app

        scheduled = {entry["task"] for entry in celery_app.conf.beat_schedule.values()}
        assert scheduled, "beat schedule is empty"
        registered = set()
        for names in (celery_app.control.inspect(timeout=15).registered() or {}).values():
            registered.update(n.split(" ")[0] for n in names)
        assert scheduled <= registered, f"beat would queue tasks no worker knows: {scheduled - registered}"
