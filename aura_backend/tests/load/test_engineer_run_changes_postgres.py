"""Engineer-run file changes against a real Postgres (migration 0044): path, counts and diff round
trip, an unknown removed count stays NULL (not zero), a row from before the migration reads as "no
change recorded", and the owner scoping of ``get_for_user``.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` is set.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from aura_core.adapters.postgres_engineer_runs import PostgresEngineerRunStore
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.domain.engineering import EngineerRun, EngineerRunStatus
from aura_core.domain.identifiers import EngineerRunId, UserId
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load
_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
ALICE, BOB = UserId("alice"), UserId("bob")
NOW = datetime(2026, 12, 5, 9, 0, tzinfo=timezone.utc)


@pytest.fixture
async def store():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "engineer_runs") as url:
        pool = PostgresPool(url, min_size=2, max_size=2)
        yield PostgresEngineerRunStore(url, pool=pool), pool
        await pool.close()


def _run(call_id="step_1", tool="edit_file", **kw) -> EngineerRun:
    return EngineerRun(
        id=EngineerRunId.new(), user_id=ALICE, turn_id="t", correlation_id="c", persona="engineer",
        tool=tool, call_id=call_id, status=EngineerRunStatus.SUCCEEDED, created_at=NOW, updated_at=NOW, **kw,
    )


async def test_a_change_round_trips_through_both_write_paths(store) -> None:
    pg, _ = store
    one = _run(path="src/a.py", lines_added=9, lines_removed=2, change_diff="-x\n+y\n")
    many = [_run("step_2#1", path="b.py", lines_added=1, lines_removed=None), _run("step_2#2", path="c.py", lines_added=0, lines_removed=4)]
    await pg.record(one)
    await pg.record_many(many)
    got = {r.call_id: r for r in await pg.list_for_user(ALICE)}
    assert (got["step_1"].path, got["step_1"].lines_added, got["step_1"].lines_removed, got["step_1"].change_diff) == (
        "src/a.py", 9, 2, "-x\n+y\n")
    assert got["step_2#1"].lines_removed is None and got["step_2#2"].lines_removed == 4


async def test_a_row_without_a_change_reads_as_none_recorded(store) -> None:
    pg, _ = store
    await pg.record(_run(tool="run_command"))
    (row,) = await pg.list_for_user(ALICE)
    assert (row.path, row.lines_added, row.lines_removed, row.change_diff) == (None, None, None, None)


async def test_get_for_user_is_owner_scoped(store) -> None:
    pg, _ = store
    run = _run(path="a.py", lines_added=1, lines_removed=0)
    await pg.record(run)
    assert (await pg.get_for_user(ALICE, run.id.value)).path == "a.py"
    assert await pg.get_for_user(BOB, run.id.value) is None
    assert await pg.get_for_user(ALICE, "missing") is None
