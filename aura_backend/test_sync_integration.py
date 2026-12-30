"""Integration test for /api/v3/sync against a REAL Postgres (Doc/
V2_BLUEPRINT.md §11: "pytest + testcontainers-python spinning up real
Postgres/Redis in CI, not mocks"). Every other backend test in this suite
either needs no database (SSE splitter, JWT auth with the in-process
refresh-token fallback) or constructs SQLAlchemy model objects directly
without a session (the encryption-boundary tests) — this is the one test
that exercises the actual async engine, a real migration-equivalent
schema, and the full FastAPI request/response cycle together.

Needs Docker to spin up the Postgres container, which is not available in
the sandbox that wrote this file (confirmed via `docker ps` failing) — it
is designed to run in backend-ci.yml's GitHub Actions runner, which does
have Docker. Skips itself cleanly (not an error, not a silent no-op) when
Docker isn't reachable, so `python -m unittest discover` stays green
locally without ever having actually run this test's assertions.
"""
import unittest

import legacy_postgres
import uuid




@unittest.skipUnless(legacy_postgres.available(), legacy_postgres.SKIP_REASON)
class TestSyncApiIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.postgres = legacy_postgres.container()
        cls.postgres.start()
        # Registered as a cleanup, not left to tearDownClass: if setUpClass raises below, unittest
        # never runs tearDownClass and the database would stay behind on the server.
        cls.addClassCleanup(cls.postgres.stop)

        # testcontainers gives a psycopg2 URL by default; the app's async
        # engine (infrastructure/db/base.py) needs the asyncpg dialect.
        sync_url = cls.postgres.get_connection_url()
        async_url = sync_url.replace("postgresql+psycopg2", "postgresql+asyncpg")

        from config import settings

        settings.database_url = async_url

        # infrastructure.db.base lazily caches the engine on first use —
        # reset that cache so it picks up the container's URL instead of
        # whatever (if anything) DATABASE_URL was set to before this test ran.
        import infrastructure.db.base as db_base

        db_base._engine = None
        db_base._session_factory = None

    def setUp(self):
        """Give each test its own engine, and hand it over with an empty pool.

        Both halves are needed, because asyncpg binds every connection to the loop that opened it
        and this test crosses loops twice.

        **A fresh engine per test.** `infrastructure.db.base` caches the engine in a module global,
        so without this reset test 2 inherits the engine whose pool test 1's `TestClient` filled on
        *its* loop -- long since closed. That was the surviving failure after the first fix: the
        error moved out of the request and into `_create_schema` itself.

        **An empty pool before the loop dies.** `asyncio.run` closes its loop on return, so the
        connections schema creation opened would otherwise be handed to `TestClient`, which drives
        the app on a different loop again. `dispose()` drops them; the pool refills on whichever
        loop next asks.

        Net effect: schema creation and the requests each get connections belonging to the loop
        actually running them, and no state leaks between tests.
        """
        import asyncio

        import infrastructure.db.base as db_base
        # Registers every model class onto Base.metadata -- without this import, create_all()
        # below has nothing to create. This test previously only passed as part of a full
        # `unittest discover` run, which happened to import infrastructure.db.models via some
        # earlier test module first; run standalone (`python -m unittest test_sync_integration`)
        # it failed with "relation users does not exist" (found while adding
        # test_insights_integration.py, Phase E3, which hit the identical bug).
        import infrastructure.db.models  # noqa: F401
        from infrastructure.db.base import Base, get_engine

        db_base._engine = None
        db_base._session_factory = None

        async def _create_schema():
            engine = get_engine()
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            await engine.dispose()

        asyncio.run(_create_schema())

    def test_push_then_pull_round_trip(self):
        from fastapi.testclient import TestClient

        from aura_service import app
        from services.jwt_auth import verify_access_token

        app.dependency_overrides[verify_access_token] = lambda: {
            "uid": "integration_test_user",
            "email": "it@aura.ai",
            "name": "Integration Test",
            "picture": None,
            "role": "User",
        }
        # Entered as a context manager, not constructed bare. A bare TestClient opens a fresh
        # anyio portal -- and so a fresh event loop -- for *every* request, which strands the
        # asyncpg pool from the previous request on a closed loop; the second call in this test
        # would fail with "attached to a different loop" before reaching an assertion. Entering
        # it once runs every request below on one loop, and also fires the app's lifespan
        # events, which an integration test should exercise anyway.
        client = self.enterContext(TestClient(app))
        task_id = str(uuid.uuid4())

        try:
            push_response = client.post(
                "/api/v3/sync",
                json={
                    "mutations": [
                        {
                            "table": "tasks",
                            "op": "upsert",
                            "id": task_id,
                            "client_updated_at": "2026-01-01T00:00:00Z",
                            "payload": {
                                "title_enc": "gcm:fake_iv:fake_ciphertext",
                                "description_enc": None,
                                "priority": "high",
                                "category": "personal",
                                "due_date": None,
                                "completed_at": None,
                                "google_task_id": None,
                            },
                        }
                    ]
                },
            )
            self.assertEqual(push_response.status_code, 200)
            self.assertEqual(push_response.json()[0]["status"], "applied")

            pull_response = client.get("/api/v3/sync")
            self.assertEqual(pull_response.status_code, 200)
            tasks = pull_response.json()["data"]["tasks"]
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0]["id"], task_id)
            # Round-trips as the exact ciphertext the client sent — the
            # same pass-through property test_sync_encryption_boundary.py
            # asserts at the unit level, now proven against a real DB too.
            self.assertEqual(tasks[0]["title_enc"], "gcm:fake_iv:fake_ciphertext")
            self.assertIsNone(tasks[0]["deleted_at"])

            # A second push marking it deleted should soft-delete, and the
            # deletion should be visible on the next pull.
            delete_response = client.post(
                "/api/v3/sync",
                json={
                    "mutations": [
                        {
                            "table": "tasks",
                            "op": "delete",
                            "id": task_id,
                            "client_updated_at": "2026-01-01T00:01:00Z",
                            "payload": None,
                        }
                    ]
                },
            )
            self.assertEqual(delete_response.status_code, 200)

            pull_after_delete = client.get("/api/v3/sync")
            tasks_after_delete = pull_after_delete.json()["data"]["tasks"]
            self.assertEqual(len(tasks_after_delete), 1)
            self.assertIsNotNone(tasks_after_delete[0]["deleted_at"])
        finally:
            app.dependency_overrides.clear()

    def test_conflicting_push_is_reported_not_silently_overwritten(self):
        from fastapi.testclient import TestClient

        from aura_service import app
        from services.jwt_auth import verify_access_token

        app.dependency_overrides[verify_access_token] = lambda: {
            "uid": "integration_test_user_2",
            "email": "it2@aura.ai",
            "name": "Integration Test 2",
            "picture": None,
            "role": "User",
        }
        # Entered as a context manager, not constructed bare. A bare TestClient opens a fresh
        # anyio portal -- and so a fresh event loop -- for *every* request, which strands the
        # asyncpg pool from the previous request on a closed loop; the second call in this test
        # would fail with "attached to a different loop" before reaching an assertion. Entering
        # it once runs every request below on one loop, and also fires the app's lifespan
        # events, which an integration test should exercise anyway.
        client = self.enterContext(TestClient(app))
        task_id = str(uuid.uuid4())

        try:
            base_mutation = {
                "table": "tasks",
                "id": task_id,
                "op": "upsert",
                "payload": {
                    "title_enc": "gcm:a:a",
                    "description_enc": None,
                    "priority": "medium",
                    "category": "personal",
                    "due_date": None,
                    "completed_at": None,
                    "google_task_id": None,
                },
            }

            # First write establishes the row with a later timestamp...
            client.post("/api/v3/sync", json={"mutations": [{**base_mutation, "client_updated_at": "2026-01-02T00:00:00Z"}]})

            # ...a second push claiming an EARLIER client clock must be
            # reported as a conflict, not silently accepted and overwritten.
            stale_response = client.post("/api/v3/sync", json={"mutations": [{**base_mutation, "client_updated_at": "2026-01-01T00:00:00Z"}]})
            self.assertEqual(stale_response.json()[0]["status"], "conflict")
        finally:
            app.dependency_overrides.clear()

    def test_a_reminder_syncs_the_servers_marks_do_not_and_the_zone_is_kept(self):
        """ADR-091: a device sets the reminder and the repeat; only the reminder job writes its marks."""
        import asyncio

        import asyncpg
        from fastapi.testclient import TestClient

        from aura_service import app
        from services.jwt_auth import verify_access_token

        app.dependency_overrides[verify_access_token] = lambda: {
            "uid": "integration_test_user_3", "email": "it3@aura.ai", "name": "Three", "picture": None, "role": "User",
        }
        client = self.enterContext(TestClient(app))
        task_id = str(uuid.uuid4())
        try:
            pushed = client.post("/api/v3/sync", headers={"X-Client-Timezone": "Africa/Cairo"}, json={"mutations": [{
                "table": "tasks", "op": "upsert", "id": task_id, "client_updated_at": "2026-01-01T00:00:00Z",
                "payload": {
                    "title_enc": "gcm:a:a", "remind_at": "2036-05-01T07:00:00Z", "repeat_rule": "daily",
                    "reminded_at": "2036-05-01T07:00:00Z", "next_remind_at": "2036-05-02T07:00:00Z",
                },
            }]})
            self.assertEqual(pushed.json()[0]["status"], "applied")
            (task,) = client.get("/api/v3/sync").json()["data"]["tasks"]
        finally:
            app.dependency_overrides.clear()
        self.assertEqual(task["remind_at"], "2036-05-01T07:00:00+00:00")
        self.assertEqual(task["repeat_rule"], "daily")
        self.assertNotIn("reminded_at", task)
        self.assertNotIn("next_remind_at", task)

        async def _stored():
            conn = await asyncpg.connect(
                self.postgres.get_connection_url().replace("postgresql+psycopg2", "postgresql"))
            try:
                return await conn.fetchrow(
                    "SELECT u.timezone, t.reminded_at, t.next_remind_at FROM tasks t JOIN users u ON u.id = t.user_id "
                    "WHERE t.id = $1", uuid.UUID(task_id))
            finally:
                await conn.close()

        self.assertEqual(tuple(asyncio.run(_stored())), ("Africa/Cairo", None, None))


if __name__ == "__main__":
    unittest.main()
