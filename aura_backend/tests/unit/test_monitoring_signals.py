"""The facts the alert rules read (module-readiness: Grafana monitoring).

Grafana scrapes only the gateway, so every fact a rule needs has to be exported by it, whether a
worker knows it or a dependency is the one failing.
"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
import yaml

from aura_core.api import scrape_health
from aura_core.api.v3 import refresh_scrape_gauges
from aura_core.learning.refresh_state import last_state, record_attempt, record_result
from aura_core.observability.metrics import Metrics

REPO = Path(__file__).resolve().parents[3]


@pytest.fixture
def container(container):
    """The suite runs with metrics off; these tests read what a scrape would export."""
    container.metrics = Metrics(enabled=True)
    return container


def _rule(name: str) -> dict:
    doc = yaml.safe_load((REPO / "deploy" / "monitoring" / "alerts" / "aura.yml").read_text(encoding="utf-8"))
    return next(r for g in doc["groups"] for r in g["rules"] if r["alert"] == name)


# -- the nightly refresh runs in a worker -------------------------------------------------


async def test_a_workers_refresh_result_is_exported_by_the_gateway(container):
    await record_attempt(container.cache_backend, at=1000.0)
    await record_result(container.cache_backend, at=2000.0, succeeded=True, held=2)
    await refresh_scrape_gauges(container)
    value = container.metrics.registry.get_sample_value
    assert value("aura_refresh_last_attempt_timestamp_seconds") == 1000.0
    assert value("aura_refresh_last_success_timestamp_seconds") == 2000.0
    assert value("aura_refresh_sources_held") == 2


async def test_a_failed_run_keeps_the_earlier_success(container):
    await record_result(container.cache_backend, at=10.0, succeeded=True, held=0)
    await record_result(container.cache_backend, at=20.0, succeeded=False, held=0)
    assert (await last_state(container.cache_backend))["last_success"] == 10.0


async def test_a_real_run_is_recorded_and_a_dry_run_is_not(container):
    await container.refresh_pipeline.run(dry_run=True)
    assert await last_state(container.cache_backend) is None
    await container.refresh_pipeline.run()
    state = await last_state(container.cache_backend)
    assert state["last_success"] >= state["last_attempt"] > 0


def test_the_stale_rule_is_silent_until_a_refresh_was_attempted():
    assert _rule("AuraKnowledgeStale")["expr"].strip() == (
        "(aura_refresh_last_attempt_timestamp_seconds > 0) "
        "and (time() - aura_refresh_last_success_timestamp_seconds > 172800)")


# -- datastores ---------------------------------------------------------------------------


def _dependency(container, name):
    return container.metrics.registry.get_sample_value("aura_dependency_up", {"dependency": name})


async def test_an_unreachable_datastore_reads_zero(container, monkeypatch):
    async def down():
        return False

    async def boom():
        raise RuntimeError("unreachable")

    async def up():
        return True

    monkeypatch.setattr(scrape_health, "datastore_pings",
                        lambda c: {"postgres": down, "redis": boom, "qdrant": up})
    await scrape_health.refresh_datastore_gauges(container)
    assert [_dependency(container, d) for d in ("postgres", "redis", "qdrant")] == [0, 0, 1]


async def test_a_hanging_datastore_reads_zero_quickly(container, monkeypatch):
    async def hang():
        await asyncio.sleep(60)
        return True

    monkeypatch.setattr(scrape_health, "datastore_pings", lambda c: {"postgres": hang, "redis": hang})
    monkeypatch.setattr(scrape_health, "DATASTORE_TIMEOUT_S", 0.05)
    await asyncio.wait_for(scrape_health.refresh_datastore_gauges(container), timeout=1.0)
    assert _dependency(container, "postgres") == 0


def test_an_unused_datastore_is_not_checked(container):
    assert dict(scrape_health.datastore_pings(container)) == {}


def test_the_datastore_rules():
    database = _rule("AuraDatabaseDown")
    assert database["expr"].strip() == 'aura_dependency_up{dependency="postgres"} == 0'
    assert (database["for"], database["labels"]["severity"]) == ("2m", "critical")
    assert _rule("AuraDependencyDown")["expr"].strip() == 'aura_dependency_up{dependency!="postgres"} == 0'
