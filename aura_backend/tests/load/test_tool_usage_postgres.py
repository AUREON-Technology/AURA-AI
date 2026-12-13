"""The Postgres tool usage counter on a real server, built by ``alembic upgrade head`` (DATA-TL-02).

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create
databases. The racing-callers case uses forty concurrent connections from the pool against a cap of ten.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_tool_usage import PostgresToolUsageCounter
from tests.postgres_migrations import migrated_database
from tests.tool_usage_counter_cases import ToolUsageCounterCases

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "toolusage") as url:
        yield url


class TestPostgres(ToolUsageCounterCases):
    @pytest.fixture
    async def counter(self, database):
        return PostgresToolUsageCounter(database)
