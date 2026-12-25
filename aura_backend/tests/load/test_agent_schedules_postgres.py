"""The Postgres agent schedule store on a real server, built by ``alembic upgrade head`` (KAN-284).

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create
databases. The racing claim uses concurrent connections from the pool against the primary key.
"""

from __future__ import annotations

import asyncio
import os

import asyncpg
import pytest

from aura_core.adapters.postgres_agent_schedules import PostgresAgentScheduleStore
from tests.agent_schedule_store_cases import AgentScheduleStoreCases, occurrence, schedule
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "agentsched") as url:
        yield url


class TestPostgres(AgentScheduleStoreCases):
    @pytest.fixture
    async def store(self, database):
        return PostgresAgentScheduleStore(database)

    async def test_a_claim_racing_the_delete_of_its_schedule_loses_quietly(self, store, database) -> None:
        made = schedule()
        await store.create(made)
        other = await asyncpg.connect(database)
        try:
            deleting = other.transaction()
            await deleting.start()
            await other.execute("DELETE FROM aura_agent_schedules WHERE id = $1", made.id)
            claim = asyncio.create_task(store.claim(occurrence(made)))
            await asyncio.sleep(0.5)  # the claim now waits on the deleted row
            await deleting.commit()
            assert await claim is False
        finally:
            await other.close()
