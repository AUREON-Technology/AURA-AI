"""``/health/ready`` answers from a provider report kept fresh in the background.

Measured over a week in production (Dec 2026): the Grafana synthetic check on readiness, with a
3 s timeout, failed 13 times. Most failures came minutes after a deploy, when the server took
2.5-3.0 s to answer. Readiness called every model provider live, on every request, in each of the
four workers, and the first call in a fresh worker also opened every provider's connection. So the
check was as slow as the slowest provider's cold start.

Now each gateway worker probes the providers at startup and then on an interval, and readiness
reads that report. These tests hold the parts of that which matter: readiness stops calling the
providers, the report is still fresh enough to be true, a stalled refresher cannot freeze it, and
concurrent readers share one probe.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import ObservabilitySettings
from aura_core.llm import ProviderRouter
from aura_core.llm.providers.echo import EchoProvider


class _GatedProvider(EchoProvider):
    """An echo provider whose health check waits until the test opens the gate."""

    def __init__(self, **kwargs) -> None:
        super().__init__(**kwargs)
        self.gate = asyncio.Event()

    async def health(self):  # noqa: ANN201
        await self.gate.wait()
        return await super().health()


async def _until(predicate, *, timeout: float = 2.0) -> None:
    async def wait() -> None:
        while not predicate():
            await asyncio.sleep(0.005)

    await asyncio.wait_for(wait(), timeout)


class TestReadinessReadsTheLastReport:
    async def test_a_fresh_report_is_served_without_calling_the_provider(self) -> None:
        clock = FrozenClock()
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=clock.monotonic)
        await router.health()
        assert provider.health_calls == 1

        clock.advance(30)
        report = await router.health(max_age_s=60)

        assert provider.health_calls == 1, "readiness called the provider though a fresh report existed"
        assert report["hosted"]["healthy"] is True

    async def test_a_report_older_than_the_limit_is_refreshed(self) -> None:
        clock = FrozenClock()
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=clock.monotonic)
        await router.health()

        clock.advance(61)
        await router.health(max_age_s=60)

        assert provider.health_calls == 2

    async def test_with_no_report_yet_it_probes(self) -> None:
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)

        report = await router.health(max_age_s=60)

        assert provider.health_calls == 1
        assert report["hosted"]["detail"] == "scripted"

    async def test_without_a_limit_it_still_probes_live(self) -> None:
        """The scrape-time gauges and every existing caller keep the live probe."""
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)
        await router.health()
        await router.health()

        assert provider.health_calls == 2

    async def test_a_reader_cannot_change_the_cached_report(self) -> None:
        router = ProviderRouter([EchoProvider(name="hosted")], clock=FrozenClock().monotonic)
        await router.health()

        first = await router.health(max_age_s=60)
        first["hosted"]["healthy"] = False

        assert (await router.health(max_age_s=60))["hosted"]["healthy"] is True

    async def test_an_outage_reaches_readiness_within_the_limit(self) -> None:
        """Caching must not hide a provider going down for longer than the limit allows."""
        clock = FrozenClock()
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=clock.monotonic)
        await router.health()

        provider._healthy = False
        clock.advance(181)

        assert (await router.health(max_age_s=180))["hosted"]["healthy"] is False


class TestOneProbeAtATime:
    async def test_concurrent_readers_share_one_probe(self) -> None:
        provider = _GatedProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)

        readers = [asyncio.create_task(router.health(max_age_s=60)) for _ in range(5)]
        await asyncio.sleep(0)
        provider.gate.set()
        reports = await asyncio.gather(*readers)

        assert provider.health_calls == 1
        assert all(r["hosted"]["healthy"] for r in reports)

    async def test_a_reader_that_gives_up_does_not_cancel_the_probe(self) -> None:
        """A readiness request cut off by its client (the synthetic check at 3 s) must not throw
        away the probe that the next request, and the refresher, are waiting for."""
        provider = _GatedProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)

        with pytest.raises(asyncio.TimeoutError):
            await asyncio.wait_for(router.health(max_age_s=60), timeout=0.05)
        provider.gate.set()
        report = await router.health(max_age_s=60)

        assert provider.health_calls == 1
        assert report["hosted"]["healthy"] is True


class TestTheBackgroundRefresher:
    async def test_it_probes_at_once_then_on_its_interval(self) -> None:
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)
        try:
            assert router.start_health_refresh(0.01) is True
            await _until(lambda: provider.health_calls >= 3)
        finally:
            await router.stop_health_refresh()

    async def test_its_first_probe_is_the_report_readiness_reads(self) -> None:
        """The warm-up: a worker's first readiness check finds the startup probe's report."""
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)
        try:
            router.start_health_refresh(60)
            await _until(lambda: provider.health_calls == 1)
            await router.health(max_age_s=180)
            assert provider.health_calls == 1
        finally:
            await router.stop_health_refresh()

    async def test_the_first_readiness_check_joins_a_startup_probe_still_running(self) -> None:
        provider = _GatedProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)
        try:
            router.start_health_refresh(60)
            reader = asyncio.create_task(router.health(max_age_s=180))
            await asyncio.sleep(0.01)
            provider.gate.set()
            report = await reader
            assert provider.health_calls == 1
            assert report["hosted"]["healthy"] is True
        finally:
            await router.stop_health_refresh()

    async def test_starting_twice_runs_one_refresher(self) -> None:
        router = ProviderRouter([EchoProvider(name="hosted")], clock=FrozenClock().monotonic)
        try:
            assert router.start_health_refresh(60) is True
            assert router.start_health_refresh(60) is False
        finally:
            await router.stop_health_refresh()

    async def test_zero_starts_nothing(self) -> None:
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)

        assert router.start_health_refresh(0) is False
        await asyncio.sleep(0.01)
        assert provider.health_calls == 0

    async def test_stopping_it_stops_the_probes(self) -> None:
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)
        router.start_health_refresh(0.01)
        await _until(lambda: provider.health_calls >= 1)

        await router.stop_health_refresh()
        calls = provider.health_calls
        await asyncio.sleep(0.05)

        assert provider.health_calls == calls
        await router.stop_health_refresh()  # idempotent

    async def test_close_stops_it(self) -> None:
        provider = EchoProvider(name="hosted")
        router = ProviderRouter([provider], clock=FrozenClock().monotonic)
        router.start_health_refresh(0.01)
        await _until(lambda: provider.health_calls >= 1)

        await router.close()
        calls = provider.health_calls
        await asyncio.sleep(0.05)

        assert provider.health_calls == calls

    async def test_a_passive_provider_is_still_never_called(self) -> None:
        from aura_core.domain import ProviderCapabilities

        space = EchoProvider(name="space", capabilities=ProviderCapabilities(
            model_id="m", context_window=8192, max_output_tokens=512, passive_health=True))
        router = ProviderRouter([space], clock=FrozenClock().monotonic)
        try:
            router.start_health_refresh(0.01)
            await asyncio.sleep(0.05)
            report = await router.health(max_age_s=180)
        finally:
            await router.stop_health_refresh()

        assert space.health_calls == 0
        assert report["space"]["probe"] == "passive"


class TestTheSetting:
    def test_the_default_is_five_minutes(self, monkeypatch) -> None:
        """Five minutes keeps the background probe within the providers' daily request limits."""
        monkeypatch.delenv("AURA_READINESS_PROVIDER_REFRESH_S", raising=False)
        assert ObservabilitySettings().readiness_provider_refresh_s == 300.0
        assert ObservabilitySettings.from_env().readiness_provider_refresh_s == 300.0

    def test_it_is_read_from_the_environment(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_READINESS_PROVIDER_REFRESH_S", "120")
        assert ObservabilitySettings.from_env().readiness_provider_refresh_s == 120.0

    def test_a_negative_interval_is_refused(self, monkeypatch) -> None:
        from aura_core.domain.errors import ConfigurationError

        monkeypatch.setenv("AURA_READINESS_PROVIDER_REFRESH_S", "-1")
        with pytest.raises(ConfigurationError):
            ObservabilitySettings.from_env()


def _with_refresh(container, seconds: float):
    container.settings = replace(
        container.settings,
        observability=replace(container.settings.observability, readiness_provider_refresh_s=seconds),
    )
    return container


class TestTheGatewayWiring:
    async def test_readiness_reads_the_report_the_startup_probe_made(self, container) -> None:
        _with_refresh(container, 60)
        provider = next(iter(container.router._providers.values()))
        try:
            assert container.start_provider_health_refresh() is True
            await _until(lambda: container.router._health_report is not None)
            calls = getattr(provider, "health_calls", None)

            health = await container.health()
            health_again = await container.health()

            assert health["providers"] == health_again["providers"]
            if calls is not None:
                assert provider.health_calls == calls, "readiness probed the provider itself"
        finally:
            await container.router.stop_health_refresh()

    async def test_zero_keeps_the_live_probe(self, container) -> None:
        _with_refresh(container, 0)
        assert container.start_provider_health_refresh() is False
        assert container._provider_health_max_age_s() is None

    def test_readiness_accepts_three_intervals(self, container) -> None:
        assert _with_refresh(container, 300)._provider_health_max_age_s() == 900

    def test_the_gateway_starts_it_at_startup(self, container) -> None:
        from fastapi.testclient import TestClient

        from aura_core.api import Principal, build_app
        from aura_core.domain.identifiers import UserId

        async def authenticator(request):
            return Principal(user_id=UserId("readiness-caller"), role="Admin")

        _with_refresh(container, 60)
        with TestClient(build_app(container, authenticator=authenticator)) as client:
            refresher = container.router._health_refresher
            assert refresher is not None and not refresher.done()
            body = client.get("/health/ready").json()
            assert body["providers"], "readiness lost the provider block"
        assert container.router._health_refresher is None, "shutdown left the refresher running"
