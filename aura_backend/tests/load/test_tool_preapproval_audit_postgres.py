"""DATA-TL-01 on a real server: the audit row of a pre-approved call on a tainted run persists with its fields.

End to end over Postgres: the pre-approval is read from ``aura_tool_preapprovals`` and the row is written to
the audit table, both built by ``alembic upgrade head``. Opt-in (``-m load``); skips unless
``AURA_TEST_DATABASE_URL`` names a server where the role may create databases.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_audit import PostgresAuditSink
from aura_core.adapters.postgres_store import PostgresPool
from aura_core.adapters.postgres_tool_preapprovals import PostgresToolPreapprovalStore
from tests.postgres_migrations import migrated_database
from tests.unit.test_tool_preapprovals_policy import AGENT, OWNER, Rig

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database_url():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "preaudit") as url:
        yield url


async def test_the_honoured_row_persists_with_every_field_and_a_revoke_is_held(database_url) -> None:
    pool = PostgresPool(database_url, min_size=1, max_size=3)
    try:
        sink = PostgresAuditSink(database_url, pool=pool)
        rig = Rig(store=PostgresToolPreapprovalStore(database_url, pool=pool), audit=sink)
        record = await rig.approve()
        ctx = rig.ctx()
        ctx.taint_sources.append("tool:fetch_url")

        result, _ = await rig.call(context=ctx)
        assert result.ok and rig.ran == ["create_task"]

        events = [e for e in await sink.query(limit=50) if e.action == "tool.create_task.preapproved"]
        assert len(events) == 1
        (row,) = events
        assert row.actor == OWNER and row.outcome == "honoured" and row.resource == "create_task"
        assert row.detail["preapproval_id"] == record.id and row.detail["agent"] == AGENT
        assert row.detail["run_id"] == "run-7" and row.detail["tainted"] is True
        assert row.detail["taint_source"] == ["tool:fetch_url"]
        assert any(e.action == "tool.create_task" for e in await sink.query(limit=50)), "the normal rows too"

        # SEC-TL-06 criterion 3 against the real store: revoked, so the next call is held.
        assert await rig.store.revoke(OWNER, AGENT, "create_task", at=record.approved_at)
        rig.ran.clear()
        _, report = await rig.call(context=rig.ctx())
        assert report.needs_confirmation and rig.ran == []
    finally:
        await pool.close()
