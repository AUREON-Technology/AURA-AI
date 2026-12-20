"""The Postgres plan tool-cap store on a real server, built by ``alembic upgrade head`` (WP-TL-08)."""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_plans import PostgresPlanToolCapStore
from tests.plan_tool_cap_store_cases import PlanToolCapStoreCases
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "plantoolcaps") as url:
        yield url


class TestPostgres(PlanToolCapStoreCases):
    @pytest.fixture
    async def store(self, database):
        return PostgresPlanToolCapStore(database)
