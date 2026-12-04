"""The facts the alert rules read (module-readiness: Grafana monitoring).

Grafana scrapes only the gateway, so every fact a rule needs has to be exported by it, whether a
worker knows it or a dependency is the one failing.
"""

from __future__ import annotations

import asyncio
import json
import time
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


def _stub_router_health(container, monkeypatch, healthy):
    calls = []

    async def health():
        calls.append(1)
        return {name: {"healthy": ok} for name, ok in healthy.items()}

    monkeypatch.setattr(container.router, "health", health)
    monkeypatch.setattr(type(container.router), "provider_names", property(lambda self: tuple(healthy)))
    return calls


async def test_a_provider_this_gateway_no_longer_has_is_not_exported(container, monkeypatch):
    # The shared state outlives a deploy, so it can name a provider the deploy removed.
    await container.cache_backend.set(
        scrape_health.PROVIDER_HEALTH_KEY,
        json.dumps({"at": time.time(), "providers": {"removed": False, "kept": True}}).encode(),
        ttl_s=600,
    )
    _stub_router_health(container, monkeypatch, {"kept": True})
    await scrape_health.refresh_provider_gauges(container)
    assert _dependency(container, "provider:kept") == 1
    assert _dependency(container, "provider:removed") is None


async def test_a_probe_runs_on_every_scrape_when_scrape_and_interval_match(container, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(scrape_health.time, "time", lambda: now[0])
    calls = _stub_router_health(container, monkeypatch, {"a": True})
    fast = container.router.health

    async def slow_health():
        now[0] += 2.0  # the probe itself takes time
        return await fast()

    monkeypatch.setattr(container.router, "health", slow_health)
    for scrape in range(3):
        now[0] = 1000.0 + 60.0 * scrape - (0.2 if scrape else 0.0)  # scrapes arrive slightly early too
        await scrape_health.refresh_provider_gauges(container)
    assert len(calls) == 3


def _break_cache(container, monkeypatch):
    async def boom(*args, **kwargs):
        raise RuntimeError("redis down")

    monkeypatch.setattr(container.cache_backend, "get", boom)
    monkeypatch.setattr(container.cache_backend, "set", boom)


async def test_providers_are_probed_once_per_interval(container, monkeypatch):
    calls = _stub_router_health(container, monkeypatch, {"a": False, "b": False})
    await scrape_health.refresh_provider_gauges(container)
    await scrape_health.refresh_provider_gauges(container)
    assert len(calls) == 1
    assert [_dependency(container, f"provider:{n}") for n in "ab"] == [0, 0]


async def test_an_interval_of_zero_never_probes(container, monkeypatch):
    calls = _stub_router_health(container, monkeypatch, {"a": True})
    monkeypatch.setattr(scrape_health, "_interval", lambda c: 0.0)
    await scrape_health.refresh_provider_gauges(container)
    assert calls == []


async def test_a_dead_cache_does_not_probe_on_every_scrape(container, monkeypatch):
    calls = _stub_router_health(container, monkeypatch, {"a": True})
    _break_cache(container, monkeypatch)
    await scrape_health.refresh_provider_gauges(container)
    await scrape_health.refresh_provider_gauges(container)
    assert len(calls) == 1


async def test_a_scrape_answers_when_everything_hangs(container, monkeypatch):
    async def hang(*args, **kwargs):
        await asyncio.sleep(60)

    for name in ("get", "set"):
        monkeypatch.setattr(container.cache_backend, name, hang)
    monkeypatch.setattr(scrape_health, "datastore_pings", lambda c: {"postgres": hang, "redis": hang})
    monkeypatch.setattr(container.router, "health", hang)
    monkeypatch.setattr(container.event_outbox, "stats", hang, raising=False)
    await asyncio.wait_for(refresh_scrape_gauges(container), timeout=10.0)


def test_the_all_providers_rule_reads_probed_health():
    rule = _rule("AuraAllProvidersUnhealthy")
    assert rule["expr"].strip() == 'sum(aura_dependency_up{dependency=~"provider:.+"}) == 0'
    assert rule["for"] == "2m"


def test_losing_the_metrics_alerts_even_without_an_up_series():
    rule = _rule("AuraGatewayDown")
    # Grafana Cloud's Metrics Endpoint puts the job name in `scrape_job` and writes its own `job`
    # (seen live, 2026-12-03); the VPS Prometheus uses `job`. Selecting only one of them made the
    # absent() half true on the other, a critical alert that never cleared. `on()` keeps one
    # outage to one alert.
    assert " ".join(rule["expr"].split()) == (
        '(up{scrape_job="aura-gateway"} == 0 or up{job="aura-gateway"} == 0) '
        'or on() (absent(aura_billing_enabled{scrape_job="aura-gateway"}) '
        'and on() absent(aura_billing_enabled{job="aura-gateway"}))')
    assert rule["for"] == "2m"


def test_the_presence_metric_is_always_exported():
    text = Metrics().render()
    text = text.decode() if isinstance(text, bytes) else text
    assert any(line.startswith("aura_billing_enabled ") for line in text.splitlines())


def test_the_datastore_rules():
    database = _rule("AuraDatabaseDown")
    assert database["expr"].strip() == 'aura_dependency_up{dependency="postgres"} == 0'
    assert (database["for"], database["labels"]["severity"]) == ("2m", "critical")
    assert _rule("AuraDependencyDown")["expr"].strip() == 'aura_dependency_up{dependency!="postgres"} == 0'
