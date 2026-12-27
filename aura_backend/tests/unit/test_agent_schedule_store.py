"""The in-memory schedule store (KAN-284)."""

from __future__ import annotations

import pytest

from aura_core.adapters.agent_schedules import InMemoryAgentScheduleStore
from tests.agent_schedule_store_cases import AgentScheduleStoreCases


class TestInMemory(AgentScheduleStoreCases):
    @pytest.fixture
    def store(self):
        return InMemoryAgentScheduleStore()
