"""ADR-075: one gateway replica until its per-process state is shared, and a second one is seen.

A second replica is not refused: a rolling deploy runs two briefly, and refusing would turn every
deploy into an outage. It is *detected*, through a lease in the shared cache that each replica holds
under its own id, reported in /health/ready and as a gauge, and alerted on when it outlasts a deploy.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from aura_core.adapters.runtime import FrozenClock
from aura_core.api.v3 import refresh_scrape_gauges, replica_readiness
from aura_core.config.settings import ReleaseSettings
from aura_core.llm.cache import InMemoryCache
from aura_core.observability.metrics import Metrics
from aura_core.observability.replicas import LEASE_TTL_S, REPLICA_LEASE_KEY, check_single_replica

REPO = Path(__file__).resolve().parents[3]
ALERT_FILES = (
    REPO / "deploy" / "monitoring" / "alerts" / "aura.yml",
    REPO / "aura_backend" / "aura_core" / "control" / "assets" / "aura-alerts.yml",
)


def _cache(clock: FrozenClock) -> InMemoryCache:
    return InMemoryCache(time_source=lambda: clock.now().timestamp())


def _now(clock: FrozenClock) -> float:
    return clock.now().timestamp()


class TestLease:
    async def test_the_first_replica_takes_the_lease(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        status = await check_single_replica(cache, replica="r-1", now=_now(clock))
        assert status == {"single": True, "replica": "r-1"}
        assert json.loads(await cache.get(REPLICA_LEASE_KEY))["replica"] == "r-1"

    async def test_workers_of_the_same_replica_share_it(self) -> None:
        # The gateway runs several uvicorn workers per replica; they share the replica id.
        clock = FrozenClock()
        cache = _cache(clock)
        assert (await check_single_replica(cache, replica="r-1", now=_now(clock)))["single"]
        clock.advance(10)
        assert (await check_single_replica(cache, replica="r-1", now=_now(clock)))["single"]

    async def test_a_second_replica_sees_the_first(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        await check_single_replica(cache, replica="r-1", now=_now(clock))
        clock.advance(30)
        status = await check_single_replica(cache, replica="r-2", now=_now(clock))
        assert status["single"] is False
        assert status["replica"] == "r-2" and status["other"] == "r-1"
        assert status["other_age_s"] == pytest.approx(30)

    async def test_the_holder_refreshes_and_keeps_it(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        for _ in range(5):  # longer than two TTLs, refreshed well inside each
            await check_single_replica(cache, replica="r-1", now=_now(clock))
            clock.advance(LEASE_TTL_S / 2)
        assert (await check_single_replica(cache, replica="r-2", now=_now(clock)))["single"] is False

    async def test_a_stopped_replicas_lease_lapses(self) -> None:
        # After a deploy the old replica stops refreshing; the new one is then alone.
        clock = FrozenClock()
        cache = _cache(clock)
        await check_single_replica(cache, replica="old", now=_now(clock))
        clock.advance(LEASE_TTL_S + 1)
        assert await check_single_replica(cache, replica="new", now=_now(clock)) == {"single": True, "replica": "new"}


class TestIdentity:
    def test_the_platform_replica_id_wins(self, monkeypatch) -> None:
        monkeypatch.delenv("AURA_REPLICA_ID", raising=False)
        monkeypatch.setenv("RAILWAY_REPLICA_ID", "rep-abc")
        assert ReleaseSettings.from_env().replica_id == "rep-abc"

    def test_an_explicit_id_wins_over_the_platform(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_REPLICA_ID", "mine")
        monkeypatch.setenv("RAILWAY_REPLICA_ID", "rep-abc")
        assert ReleaseSettings.from_env().replica_id == "mine"

    def test_never_empty(self, monkeypatch) -> None:
        for name in ("AURA_REPLICA_ID", *ReleaseSettings.PLATFORM_REPLICA_VARS):
            monkeypatch.delenv(name, raising=False)
        assert ReleaseSettings.from_env().replica_id

    def test_not_published_by_health_version(self, monkeypatch) -> None:
        monkeypatch.setenv("RAILWAY_REPLICA_ID", "rep-abc")
        assert "rep-abc" not in json.dumps(ReleaseSettings.from_env().to_public_dict())


@pytest.fixture
def container(container):
    container.metrics = Metrics(enabled=True)
    return container


def _as_replica(container, replica: str) -> None:
    container.settings = replace(
        container.settings, release=replace(container.settings.release, replica_id=replica),
    )


class TestGateway:
    async def test_readiness_reports_a_second_replica(self, container) -> None:
        _as_replica(container, "r-2")
        await check_single_replica(container.cache_backend, replica="r-1",
                                   now=container.clock.now().timestamp())
        status = await replica_readiness(container)
        assert status["single"] is False and status["other"] == "r-1"

    async def test_an_unreadable_cache_is_reported_not_raised(self, container) -> None:
        async def broken(*_args, **_kwargs):
            raise ConnectionError("redis down")

        container.cache_backend.get = broken  # type: ignore[method-assign]
        assert await replica_readiness(container) == {"error": "unavailable"}

    async def test_the_scrape_exports_the_conflict(self, container) -> None:
        _as_replica(container, "r-2")
        value = container.metrics.registry.get_sample_value
        await refresh_scrape_gauges(container)
        assert value("aura_gateway_replica_conflict") == 0  # r-2 took the free lease
        _as_replica(container, "r-3")
        await refresh_scrape_gauges(container)
        assert value("aura_gateway_replica_conflict") == 1


class TestAlert:
    @pytest.mark.parametrize("path", ALERT_FILES, ids=lambda p: p.name)
    def test_the_rule_outlasts_a_deploy_overlap(self, path: Path) -> None:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        rules = {r["alert"]: r for g in doc["groups"] for r in g["rules"]}
        rule = rules["AuraGatewayMultipleReplicas"]
        assert "aura_gateway_replica_conflict" in rule["expr"]
        minutes = int(str(rule["for"]).rstrip("m"))
        assert minutes >= 10  # a rolling deploy overlaps for a minute or two, not ten
