"""The in-memory system care store (ADR-093). The Postgres one runs the same cases: tests/load/test_care_postgres.py."""

import pytest

from aura_core.adapters.care_store import InMemoryCareStore
from tests.care_store_cases import CareStoreCases


class TestInMemory(CareStoreCases):
    @pytest.fixture
    def store(self) -> InMemoryCareStore:
        return InMemoryCareStore()
