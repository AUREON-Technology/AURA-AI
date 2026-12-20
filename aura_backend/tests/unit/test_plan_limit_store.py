"""The in-memory plan limit store (daily and hourly limits, 2026-12-20) and the console's routes."""

from __future__ import annotations

import pytest

from aura_core.adapters.plans import InMemoryPlanLimitStore
from tests.plan_limit_store_cases import PlanLimitStoreCases

pytestmark = pytest.mark.asyncio


class TestInMemoryStore(PlanLimitStoreCases):
    @pytest.fixture
    def store(self):
        return InMemoryPlanLimitStore()


class TestContainer:
    async def test_the_container_wires_a_store_and_the_day_zone(self, container) -> None:
        assert container.plans.plan_limits is not None
        assert container.plans.day_tz == "UTC"
        assert {row["plan"] for row in await container.plans.limit_table()} == set(container.plans.catalogue)
