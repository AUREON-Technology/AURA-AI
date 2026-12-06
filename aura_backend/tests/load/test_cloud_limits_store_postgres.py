"""The Postgres consent and usage stores on a real server, built by ``alembic upgrade head``.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a server where the role may
create databases.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adapters.postgres_cloud_limits import (
    PostgresCloudConsentStore,
    PostgresSandboxUsageStore,
)
from tests.cloud_limits_store_cases import CloudConsentStoreCases, SandboxUsageStoreCases
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "cloudlimits") as url:
        yield url


class TestPostgresConsent(CloudConsentStoreCases):
    @pytest.fixture
    async def consent(self, database):
        store = PostgresCloudConsentStore(database)
        yield store
        await store.close()


class TestPostgresUsage(SandboxUsageStoreCases):
    @pytest.fixture
    async def usage(self, database):
        store = PostgresSandboxUsageStore(database)
        yield store
        await store.close()
