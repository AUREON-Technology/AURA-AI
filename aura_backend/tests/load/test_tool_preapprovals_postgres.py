"""The Postgres tool pre-approval store on a real server, built by ``alembic upgrade head`` (DATA-TL-02).

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create
databases. The racing cases use concurrent connections from the pool against the partial unique index and
the per-agent advisory lock.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_tool_preapprovals import PostgresToolPreapprovalStore
from tests.postgres_migrations import migrated_database
from tests.tool_preapproval_store_cases import ToolPreapprovalStoreCases

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "toolpre") as url:
        yield url


class TestPostgres(ToolPreapprovalStoreCases):
    @pytest.fixture
    async def store(self, database):
        return PostgresToolPreapprovalStore(database)
