"""The minimum app build policy's parsing, caching and environment defaults (2026-12-21)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.client_updates import InMemoryClientMinBuildStore
from aura_core.client_updates import ClientUpdatePolicyService
from aura_core.config.settings import TenancySettings
from aura_core.domain.client_updates import parse_client, required_build
from aura_core.domain.errors import ConfigurationError, ValidationError


@pytest.mark.parametrize("platform,build,expected", [
    ("android", "12", ("android", 12)),
    (" Windows ", " 7 ", ("windows", 7)),
    ("web", "1", ("web", 1)),
    (None, "1", None), ("android", None, None), ("android", "", None), ("android", "0", None),
    ("android", "-1", None), ("android", "1e3", None), ("android", "٣", None), ("android", "2147483648", None),
    ("blackberry", "1", None),
])
def test_parse_client(platform, build, expected) -> None:
    assert parse_client(platform, build) == expected


def test_required_build() -> None:
    policy = {"android": 10, "ios": None}
    assert required_build(policy, "android", 9) == 10
    assert required_build(policy, "android", 10) is None
    assert required_build(policy, "ios", 1) is None
    assert required_build(policy, "web", 1) is None


class _Clock:
    def __init__(self) -> None:
        self.at = datetime(2026, 12, 21, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self.at


class _Audit:
    def __init__(self) -> None:
        self.events: list = []

    async def record(self, event) -> None:
        self.events.append(event)


def test_cache_holds_figures_for_the_ttl_and_a_write_drops_it() -> None:
    clock, store = _Clock(), InMemoryClientMinBuildStore()
    service = ClientUpdatePolicyService(store=store, clock=clock, audit=_Audit(), ttl_s=30)
    other = ClientUpdatePolicyService(store=store, clock=clock, audit=_Audit(), ttl_s=30)

    async def run() -> None:
        assert (await other.policy())["android"] is None
        await service.set_policy("sa", {"android": 50})
        assert (await service.policy())["android"] == 50  # the worker that wrote sees it at once
        assert (await other.policy())["android"] is None  # another worker within its TTL does not
        clock.at += timedelta(seconds=31)
        assert (await other.policy())["android"] == 50

    asyncio.run(run())


def test_unchanged_write_is_not_audited_and_bad_input_is_refused() -> None:
    audit = _Audit()
    service = ClientUpdatePolicyService(store=InMemoryClientMinBuildStore(), clock=_Clock(), audit=audit)

    async def run() -> None:
        await service.set_policy("sa", {"ios": None})
        assert audit.events == []
        for bad in ({"web": 1}, {"ios": True}, {"ios": "3"}, {"ios": -1}):
            with pytest.raises(ValidationError):
                await service.set_policy("sa", bad)

    asyncio.run(run())


def test_settings_read_the_environment_defaults(monkeypatch) -> None:
    monkeypatch.setenv("AURA_CLIENT_MIN_BUILD_ANDROID", "120")
    monkeypatch.setenv("AURA_CLIENT_MIN_BUILD_IOS", "0")
    assert TenancySettings.from_env().client_min_builds == {"android": 120}
    monkeypatch.setenv("AURA_CLIENT_MIN_BUILD_MACOS", "abc")
    with pytest.raises(ConfigurationError):
        TenancySettings.from_env()
    monkeypatch.setenv("AURA_CLIENT_MIN_BUILD_MACOS", "-1")
    with pytest.raises(ConfigurationError):
        TenancySettings.from_env()
