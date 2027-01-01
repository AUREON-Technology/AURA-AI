"""The Postgres system care store on a real server, built by ``alembic upgrade head`` (ADR-093).

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may create databases.
"""

from __future__ import annotations

import os

import asyncpg
import pytest

from aura_core.adapters.postgres_care_store import PostgresCareStore
from tests.care_store_cases import CareStoreCases
from tests.postgres_migrations import alembic, migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
_TABLES = "SELECT count(*) FROM information_schema.tables WHERE table_name LIKE 'aura_care_%'"


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "care") as url:
        yield url


class TestPostgres(CareStoreCases):
    @pytest.fixture
    async def store(self, database):
        return PostgresCareStore(database)


async def test_the_migration_goes_down_and_up_again(database) -> None:
    async def tables() -> int:
        conn = await asyncpg.connect(database)
        try:
            return await conn.fetchval(_TABLES)
        finally:
            await conn.close()

    assert await tables() == 4
    assert alembic(database, "downgrade", "0073").returncode == 0
    assert await tables() == 0
    assert alembic(database, "upgrade", "head").returncode == 0
    assert await tables() == 4
