"""The in-memory tool pre-approval store (WP-TL-03); the same cases run on Postgres under tests/load."""

from __future__ import annotations

import pytest

from aura_core.adapters.tool_preapprovals import InMemoryToolPreapprovalStore
from tests.tool_preapproval_store_cases import ToolPreapprovalStoreCases


class TestInMemory(ToolPreapprovalStoreCases):
    @pytest.fixture
    def store(self):
        return InMemoryToolPreapprovalStore()
