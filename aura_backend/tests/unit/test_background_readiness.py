"""ADR-074 decision 6, gateway side: the background plane in /health/ready, the scrape gauges and the
alert rules that read them.

Beat and the workers are other processes; everything here reads what they leave in the shared cache,
written with the same helpers they use.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
import yaml

from aura_core.api.v3 import background_readiness, refresh_scrape_gauges
from aura_core.config.settings import ObservabilitySettings
from aura_core.observability.background_jobs import (
    BeatLock,
    ScheduledJob,
    publish_manifest,
    record_job_success,
)
from aura_core.observability.metrics import Metrics

REPO = Path(__file__).resolve().parents[3]
ALERT_FILES = (
    REPO / "deploy" / "monitoring" / "alerts" / "aura.yml",
    REPO / "aura_backend" / "aura_core" / "control" / "assets" / "aura-alerts.yml",
)
_ALERTED_JOBS = ("drain-event-outbox", "purge-audit-and-telemetry", "purge-idempotency-keys")

_JOBS = (
    ScheduledJob(entry="drain-event-outbox", task="tasks.drain_event_outbox_task", queue="realtime", interval_s=60.0),
    ScheduledJob(entry="purge-audit-and-telemetry", task="tasks.purge_audit_and_telemetry_task",
                 queue="realtime", interval_s=86400.0),
)


@pytest.fixture
def container(container):
    """The suite runs with metrics off; these tests read what a scrape would export."""
    container.metrics = Metrics(enabled=True)
    return container


def _expect_plane(container) -> None:
    container.settings = replace(
        container.settings,
        observability=replace(container.settings.observability, background_jobs_expected=True),
    )


def _client(container):
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.domain.identifiers import UserId

    async def authenticator(request):
        return Principal(user_id=UserId("bg-caller"), role="Admin")

    return TestClient(build_app(container, authenticator=authenticator))


class TestSetting:
    def test_off_by_default_and_read_from_the_environment(self, monkeypatch) -> None:
        monkeypatch.delenv("AURA_BACKGROUND_JOBS_EXPECTED", raising=False)
        assert ObservabilitySettings.from_env().background_jobs_expected is False
        monkeypatch.setenv("AURA_BACKGROUND_JOBS_EXPECTED", "true")
        assert ObservabilitySettings.from_env().background_jobs_expected is True


class TestReadiness:
    async def test_the_block_is_present_and_never_changes_healthy(self, container) -> None:
        baseline = (await container.health())["healthy"]
        await container.startup()
        with _client(container) as client:
            body = client.get("/health/ready").json()
        assert body["healthy"] is baseline
        assert body["background"] == {
            "expected": False, "beat": {"alive": False, "last_seen_age_s": None}, "jobs": [], "stale": [],
        }

    async def test_reports_what_beat_and_the_workers_left(self, container) -> None:
        _expect_plane(container)
        cache = container.cache_backend
        now = container.clock.now().timestamp()
        lock = BeatLock(cache, owner="beat-a", clock=container.clock, ttl_s=90)
        assert await lock.acquire()
        await publish_manifest(cache, _JOBS, owner="beat-a", at=now)
        await record_job_success(cache, "tasks.drain_event_outbox_task", at=now)

        status = await background_readiness(container)
        assert status["expected"] is True
        assert status["beat"]["alive"] is True
        assert [job["job"] for job in status["jobs"]] == ["drain-event-outbox", "purge-audit-and-telemetry"]
        assert status["stale"] == []

    async def test_an_unreadable_cache_is_reported_not_raised(self, container) -> None:
        async def broken(_keys):
            raise ConnectionError("redis down")

        container.cache_backend.get_many = broken  # type: ignore[method-assign]
        assert await background_readiness(container) == {"expected": False, "error": "unavailable"}


class TestTheTwoReadsRunTogether:
    """The background block and the replica lease are independent cache reads, each bounded by
    ``SCRAPE_REFRESH_TIMEOUT_S``. Run one after the other, a slow cache made a readiness probe wait
    for both bounds (4 s); run together, it waits for one.

    Only the two reads' own keys are slowed, so the provider-health refresh that also reads the cache
    in the background neither hangs nor counts."""

    @staticmethod
    def _slow(cache, wrap):
        from aura_core.observability.background_jobs import BEAT_LOCK_KEY
        from aura_core.observability.replicas import REPLICA_LEASE_KEY

        get, get_many = cache.get, cache.get_many

        async def slow_get(key, *args, **kwargs):
            if key == REPLICA_LEASE_KEY:
                return await wrap(get, key, *args, **kwargs)
            return await get(key, *args, **kwargs)

        async def slow_get_many(keys, *args, **kwargs):
            if BEAT_LOCK_KEY in keys:
                return await wrap(get_many, keys, *args, **kwargs)
            return await get_many(keys, *args, **kwargs)

        cache.get, cache.get_many = slow_get, slow_get_many  # type: ignore[method-assign]
        return lambda: setattr(cache, "get", get) or setattr(cache, "get_many", get_many)

    async def test_a_hung_cache_costs_one_bound_not_two(self, container, monkeypatch) -> None:
        import asyncio
        import time

        import aura_core.api.v3 as v3

        async def hang(read, *args, **kwargs):
            await asyncio.Event().wait()

        await container.startup()
        with _client(container) as client:
            # The app's first request builds every route's validators (hundreds of routes), which
            # on a slow runner alone can cost more than the margin below. Pay it here, untimed, so
            # the timing measures only the two bounded reads.
            client.get("/health/version")
            monkeypatch.setattr(v3, "SCRAPE_REFRESH_TIMEOUT_S", 0.5)
            restore = self._slow(container.cache_backend, hang)
            try:
                started = time.monotonic()
                body = client.get("/health/ready").json()
                elapsed = time.monotonic() - started
            finally:
                restore()

        assert body["background"] == {"expected": False, "error": "unavailable"}
        assert body["replicas"] == {"error": "unavailable"}
        assert elapsed < 0.9, f"the two bounded reads ran one after the other ({elapsed:.2f} s)"

    async def test_both_reads_are_in_flight_at_once_and_the_shape_is_unchanged(self, container) -> None:
        import asyncio

        in_flight = {"now": 0, "most": 0}

        async def overlapping(read, *args, **kwargs):
            in_flight["now"] += 1
            in_flight["most"] = max(in_flight["most"], in_flight["now"])
            try:
                await asyncio.sleep(0.05)
                return await read(*args, **kwargs)
            finally:
                in_flight["now"] -= 1

        await container.startup()
        with _client(container) as client:
            restore = self._slow(container.cache_backend, overlapping)
            try:
                body = client.get("/health/ready").json()
            finally:
                restore()

        assert in_flight["most"] == 2
        assert body["background"] == {
            "expected": False, "beat": {"alive": False, "last_seen_age_s": None}, "jobs": [], "stale": [],
        }
        assert body["replicas"] == {"single": True}
        assert {"healthy", "release", "background", "replicas"} <= set(body)


class TestGauges:
    async def test_a_scrape_exports_the_plane(self, container) -> None:
        _expect_plane(container)
        cache = container.cache_backend
        now = container.clock.now().timestamp()
        await publish_manifest(cache, _JOBS, owner="beat-a", at=now - 1000)
        await record_job_success(cache, "tasks.drain_event_outbox_task", at=now - 500)

        await refresh_scrape_gauges(container)
        value = container.metrics.registry.get_sample_value
        assert value("aura_background_jobs_expected") == 1
        assert value("aura_background_beat_alive") == 0
        outbox = {"job": "drain-event-outbox"}
        purge = {"job": "purge-audit-and-telemetry"}
        assert value("aura_background_job_last_success_timestamp_seconds", outbox) == pytest.approx(now - 500)
        assert value("aura_background_job_stale", outbox) == 1  # 500 s > 3 x 60 s
        assert value("aura_background_job_last_success_timestamp_seconds", purge) == 0
        assert value("aura_background_job_stale", purge) == 0  # 1000 s < 3 days since beat started

    async def test_the_expectation_survives_an_unreadable_cache(self, container) -> None:
        # Otherwise a cache outage would read as "no plane expected" and silence every rule below.
        _expect_plane(container)

        async def broken(_keys):
            raise ConnectionError("redis down")

        container.cache_backend.get_many = broken  # type: ignore[method-assign]
        await refresh_scrape_gauges(container)
        assert container.metrics.registry.get_sample_value("aura_background_jobs_expected") == 1


def _rules(path: Path) -> dict[str, dict]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    return {rule["alert"]: rule for group in doc["groups"] for rule in group["rules"]}


class TestAlertRules:
    @pytest.mark.parametrize("path", ALERT_FILES, ids=lambda p: p.name)
    def test_beat_absent_fires_only_where_a_plane_is_expected(self, path: Path) -> None:
        expr = _rules(path)["AuraBackgroundBeatAbsent"]["expr"]
        assert "aura_background_beat_alive" in expr
        assert "aura_background_jobs_expected" in expr

    @pytest.mark.parametrize("path", ALERT_FILES, ids=lambda p: p.name)
    def test_stale_covers_the_outbox_and_both_purges(self, path: Path) -> None:
        expr = _rules(path)["AuraBackgroundJobStale"]["expr"]
        assert "aura_background_job_stale" in expr
        assert "aura_background_jobs_expected" in expr
        for job in _ALERTED_JOBS:
            assert job in expr

    def test_every_job_the_rule_names_is_scheduled(self) -> None:
        # A renamed beat entry would leave the rule watching a series that no longer exists.
        from celery_app import _beat_schedule

        for job in _ALERTED_JOBS:
            assert job in _beat_schedule
