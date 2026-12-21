"""``/health/ready`` reports whether the cache is shared across workers (KAN-249)."""

from __future__ import annotations

import dataclasses

from aura_core.config.settings import InfrastructureSettings, load_settings
from aura_core.container import Container


class TestReadinessCacheShared:
    async def test_the_in_memory_cache_is_reported_as_not_shared(self, container) -> None:
        health = await container.health()
        assert health["cache"] == {"backend": "memory", "shared": False}

    async def test_the_redis_adapter_is_reported_as_shared_without_connecting(self) -> None:
        base = load_settings(refresh=True, validate=False)
        infra = dataclasses.replace(
            base.infrastructure, cache_backend="redis", redis_url="redis://localhost:6399/0")
        container = Container(dataclasses.replace(base, infrastructure=infra))
        # Construction opens no connection, so this reads the adapter's own declaration.
        assert container.cache_status() == {"backend": "redis", "shared": True}

    async def test_the_field_is_informational_and_existing_keys_remain(self, container) -> None:
        health = await container.health()
        for key in ("providers", "redis", "index", "task_store", "healthy"):
            assert key in health
        assert health["task_store"]["backend"] == health["cache"]["backend"]
