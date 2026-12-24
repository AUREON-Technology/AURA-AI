"""The model picker's stored price line on a real server, built by ``alembic upgrade head`` (2026-12-24)."""

from __future__ import annotations

import os
from datetime import datetime, timezone

import pytest

from aura_core.adapters.postgres_model_choices import PostgresModelChoiceStore
from aura_core.domain.model_choices import ModelChoicePolicy
from tests.postgres_migrations import migrated_database

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")


@pytest.fixture
async def database():
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    async with migrated_database(_URL, "modelchoices") as url:
        yield url


async def test_nothing_is_stored_until_somebody_sets_it_and_a_second_save_replaces_the_first(database) -> None:
    store = PostgresModelChoiceStore(database)
    assert await store.get() is None

    at = datetime(2026, 12, 24, 12, 0, tzinfo=timezone.utc)
    first = ModelChoicePolicy(max_input_usd_per_m=1.5, max_output_usd_per_m=0.0,
                              hidden=frozenset({"qwen", "haiku"}), updated_at=at, updated_by="ops@example.com")
    await store.put(first)
    assert await PostgresModelChoiceStore(database).get() == first

    # NULL is "the deployment's own price", and must not come back as 0.
    second = ModelChoicePolicy(updated_at=at, updated_by="other@example.com")
    await store.put(second)
    assert await store.get() == second
