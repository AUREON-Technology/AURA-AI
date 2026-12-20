"""The Postgres plan limit store on a real server, built by ``alembic upgrade head`` (2026-12-20)."""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_plans import PostgresPlanLimitStore
from tests.plan_limit_store_cases import PlanLimitStoreCases
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "planlimits") as url:
        yield url


class TestPostgres(PlanLimitStoreCases):
    @pytest.fixture
    async def store(self, database):
        return PostgresPlanLimitStore(database)
