"""The operator console's cross-user run read (ENG-A01) against a real Postgres.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN. The database is
built by ``alembic upgrade head``. What the in-memory store cannot show: the SQL window and order
(``created_at DESC, id DESC``), ``timestamptz`` coming back in UTC, and that the read returns the
metadata type only, so a transcript or diff stored on the row never comes back on this path.
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.postgres_engineer_runs import PostgresEngineerRunStore
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.domain.engineering import EngineerRun, EngineerRunMeta
from aura_core.domain.identifiers import EngineerRunId, UserId
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load
_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
T0 = datetime(2026, 12, 9, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
async def runs():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "engineer_operator_read") as url:
        pool = PostgresPool(url, min_size=1, max_size=2)
        try:
            yield PostgresEngineerRunStore(url, pool=pool)
        finally:
            await pool.close()


def _run(run_id: str, user: str, at: datetime, status: str = "succeeded") -> EngineerRun:
    return EngineerRun(
        id=EngineerRunId(run_id), user_id=UserId(user), turn_id="t", correlation_id="c", persona="engineer",
        tool="run_command", call_id=f"call-{run_id}", status=status, created_at=at, updated_at=at,
        sandbox_transcript="secret output", diff="+token = 1", path="src/secret.py",
    )


async def test_the_window_order_and_metadata_only(runs) -> None:
    await runs.record_many([
        _run("r1", "alice", T0 - timedelta(minutes=3)),
        _run("r2", "bob", T0 - timedelta(minutes=2), status="failed"),
        _run("r3", "alice", T0 - timedelta(minutes=1)),
        _run("old", "carol", T0 - timedelta(days=2)),
    ])
    rows = await runs.list_recent_across_users(since=T0 - timedelta(hours=1), limit=10)
    assert [r.id.value for r in rows] == ["r3", "r2", "r1"]
    assert all(type(r) is EngineerRunMeta for r in rows)
    assert {r.user_id.value for r in rows} == {"alice", "bob"}
    assert rows[1].status == "failed"
    assert rows[0].created_at == T0 - timedelta(minutes=1)
    assert rows[0].created_at.tzinfo is not None

    limited = await runs.list_recent_across_users(since=T0 - timedelta(hours=1), limit=2)
    assert [r.id.value for r in limited] == ["r3", "r2"]
