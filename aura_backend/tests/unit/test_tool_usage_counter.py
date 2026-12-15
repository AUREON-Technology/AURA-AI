"""The in-memory tool usage counter (FR-TL-02); the same cases run on Postgres under tests/load."""

from __future__ import annotations

import pytest

from aura_core.adapters.tool_usage import InMemoryToolUsageCounter
from tests.tool_usage_counter_cases import ToolUsageCounterCases


class TestInMemory(ToolUsageCounterCases):
    @pytest.fixture
    def counter(self):
        return InMemoryToolUsageCounter()
