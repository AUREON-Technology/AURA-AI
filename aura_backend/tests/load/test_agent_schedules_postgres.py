"""The Postgres agent schedule store on a real server, built by ``alembic upgrade head`` (KAN-284).

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create
databases. The racing claim uses concurrent connections from the pool against the primary key.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_agent_schedules import PostgresAgentScheduleStore
from tests.agent_schedule_store_cases import AgentScheduleStoreCases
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
