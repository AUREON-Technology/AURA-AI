"""The in-memory consent and usage stores satisfy the shared cases (Postgres: ``tests/load``)."""

from __future__ import annotations

import pytest

from aura_core.adapters.memory_cloud_limits import (
    InMemoryCloudConsentStore,
    InMemorySandboxUsageStore,
)
from tests.cloud_limits_store_cases import CloudConsentStoreCases, SandboxUsageStoreCases


class TestInMemoryConsent(CloudConsentStoreCases):
    @pytest.fixture
    def consent(self):
        return InMemoryCloudConsentStore()


class TestInMemoryUsage(SandboxUsageStoreCases):
    @pytest.fixture
    def usage(self):
        return InMemorySandboxUsageStore()
