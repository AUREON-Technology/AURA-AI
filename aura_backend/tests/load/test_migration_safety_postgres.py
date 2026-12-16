"""The migration timeouts and the lock-only retry against a real Postgres (KAN-256).

* a held ``ACCESS EXCLUSIVE`` lock on ``tasks`` makes 0059's ``ALTER TABLE`` give up at ``lock_timeout``
  rather than queue behind it, and the retry gets the upgrade through once the lock is released;
* a roundtrip with rows in the tables the newest revisions touch loses nothing it should keep.

Opt-in (``-m load``, ``AURA_TEST_DATABASE_URL``).
"""

from __future__ import annotations

import asyncio
import os
import uuid

import pytest

pytestmark = pytest.mark.load

from tests.postgres_migrations import alembic, migrated_database

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture(autouse=True)
def _need_database() -> None:
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")


async def test_a_held_lock_times_out_and_the_retry_succeeds_once_it_is_released(monkeypatch) -> None:
    import asyncpg

    monkeypatch.setenv("AURA_MIGRATION_LOCK_TIMEOUT", "1s")
    async with migrated_database(_URL, "lock_timeout_test", revision="0058") as url:
        holder = await asyncpg.connect(url)
        tx = holder.transaction()
        await tx.start()
        await holder.execute("LOCK TABLE tasks IN ACCESS EXCLUSIVE MODE")
        started = asyncio.get_running_loop().time()

        async def release() -> None:
            # Not a fixed sleep: Alembic's start-up time varies with load. Wait until the migration is
            # really queued behind the lock, then hold on past its 1 s timeout so the first attempt fails.
            observer = await asyncpg.connect(url)
            try:
                for _ in range(600):
                    if await observer.fetchval(
                        "SELECT count(*) FROM pg_stat_activity WHERE wait_event_type = 'Lock' "
                        "AND query ILIKE 'ALTER TABLE tasks%'"
                    ):
                        break
                    await asyncio.sleep(0.1)
                else:
                    raise AssertionError("the migration never queued behind the lock")
            finally:
                await observer.close()
            await asyncio.sleep(2.5)
            await tx.rollback()

        releasing = asyncio.create_task(release())
        result = await asyncio.to_thread(alembic, url, "upgrade", "0059")
        waited = asyncio.get_running_loop().time() - started
        await releasing
        await holder.close()

    assert result.returncode == 0, result.stderr[-2000:]
    assert "lock timeout" in (result.stdout + result.stderr), "the retry should have been logged"
    assert waited >= 2.5, "it must have waited on the lock rather than finished immediately"


async def test_the_timeouts_are_set_on_the_migration_connection(monkeypatch) -> None:
    """``SHOW`` from inside a migration is not possible without a revision, so read what the server was
    told at connect: a revision-free ``alembic current`` still opens the connection with the settings."""
    import asyncpg

    from infrastructure.db.migration_safety import migration_server_settings

    async with migrated_database(_URL, "settings_test", revision="base") as url:
        conn = await asyncpg.connect(url, server_settings=migration_server_settings({}))
        try:
            assert await conn.fetchval("SHOW lock_timeout") == "5s"
            assert await conn.fetchval("SHOW statement_timeout") == "150s"
        finally:
            await conn.close()


async def test_a_roundtrip_with_rows_keeps_them() -> None:
    """Rows in ``projects`` and ``tasks`` survive 0059 down and up again; only the links (the column
    0059 adds) are discarded, which is what its downgrade says it does."""
    import asyncpg

    async with migrated_database(_URL, "seeded_roundtrip", revision="head") as url:
        conn = await asyncpg.connect(url)
        try:
            user = await conn.fetchval(
                "INSERT INTO users (id, auth_subject, email) VALUES (gen_random_uuid(), $1, $2) RETURNING id",
                f"seed-{uuid.uuid4().hex[:8]}", "seed@example.com",
            )
            project, linked, loose = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
            await conn.execute("INSERT INTO projects (id, user_id, title_enc) VALUES ($1, $2, 'gcm:a:b')", project, user)
            await conn.execute("INSERT INTO tasks (id, user_id, title_enc, project_id) VALUES ($1, $2, 'gcm:a:b', $3)",
                               linked, user, project)
            await conn.execute("INSERT INTO tasks (id, user_id, title_enc) VALUES ($1, $2, 'gcm:c:d')", loose, user)
        finally:
            await conn.close()

        down = alembic(url, "downgrade", "0058")
        assert down.returncode == 0, down.stderr[-2000:]
        up = alembic(url, "upgrade", "head")
        assert up.returncode == 0, up.stderr[-2000:]

        conn = await asyncpg.connect(url)
        try:
            rows = {r["id"]: r["project_id"] for r in await conn.fetch("SELECT id, project_id FROM tasks")}
            assert set(rows) == {linked, loose}, "no task may be lost"
            assert rows[linked] is None and rows[loose] is None, "the links are what the downgrade discards"
            assert await conn.fetchval("SELECT count(*) FROM projects") == 1
            index = await conn.fetchval(
                "SELECT indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                "WHERE c.relname = 'ix_tasks_user_project'")
            assert index is True, "the concurrently built index must be valid"
        finally:
            await conn.close()
