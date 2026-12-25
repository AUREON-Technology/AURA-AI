"""``tainted_preapproved_calls`` survives a save, an update and a read on a real server (KAN-284, 0071)."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from aura_core.adapters.postgres_engineer_runs import PostgresEngineerRunStore
from aura_core.domain.agent_runs import AgentRun
from aura_core.domain.identifiers import AgentRunId, UserId
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


async def test_the_count_is_stored_and_updated() -> None:
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    at = datetime(2026, 12, 25, tzinfo=timezone.utc)
    async with migrated_database(_URL, "agentrunpre") as url:
        store = PostgresEngineerRunStore(url)
        run = AgentRun(id=AgentRunId.new(), user_id=UserId("u1"), agent_id="task_planner", turn_id="t", status="running",
                       correlation_id="c", created_at=at, updated_at=at, tainted_preapproved_calls=1)
        await store.save_run(run)
        assert (await store.get_run(run.id, user_id=run.user_id)).tainted_preapproved_calls == 1
        await store.save_run(run.with_(tainted_preapproved_calls=2))
        assert (await store.get_run(run.id, user_id=run.user_id)).tainted_preapproved_calls == 2
