"""KAN-232: refresh tokens, nonces and rate-limit state must not live on an evicting Redis.

``allkeys-lru`` forgets any key under memory pressure, silently signing people out and re-opening
replay. These tests read the compose files and the code, not a running Redis, so they run in the
default suite: the auth Redis is ``noeviction`` (or ``volatile-*``) in both stacks, the stacks agree,
every app service is pointed at it, and no auth module reads the shared cache client again.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

from infrastructure import redis_client

REPO = Path(__file__).resolve().parents[3]
BACKEND = REPO / "aura_backend"
COMPOSE = {"prod": REPO / "deploy" / "docker-compose.prod.yml", "dev": REPO / "deploy" / "docker-compose.dev.yml"}
SAFE = {"noeviction"}
VOLATILE = {"volatile-lru", "volatile-lfu", "volatile-random", "volatile-ttl"}


def _services(stack: str) -> dict:
    return yaml.safe_load(COMPOSE[stack].read_text(encoding="utf-8"))["services"]


def _policy(service: dict) -> str:
    command = service["command"]
    command = command if isinstance(command, str) else " ".join(command)
    found = re.search(r"--maxmemory-policy\s+(\S+)", command)
    assert found, "the Redis service sets no maxmemory-policy"
    return found.group(1)


@pytest.mark.parametrize("stack", ["prod", "dev"])
class TestComposePolicy:
    def test_the_auth_redis_never_evicts(self, stack) -> None:
        policy = _policy(_services(stack)["redis_auth"])
        assert policy in SAFE | VOLATILE, f"{stack}: auth state would be evicted under {policy!r}"
        assert policy in SAFE, "a dedicated auth instance should be noeviction, not merely volatile-*"

    def test_the_cache_may_evict_and_is_not_the_auth_instance(self, stack) -> None:
        services = _services(stack)
        assert _policy(services["redis"]) == "allkeys-lru"
        assert services["redis_auth"]["volumes"] != services["redis"]["volumes"]

    def test_it_has_a_memory_bound_and_a_password(self, stack) -> None:
        command = _services(stack)["redis_auth"]["command"]
        assert re.search(r"--maxmemory\s+\d+mb", command), "noeviction without maxmemory grows until the host dies"
        assert "--requirepass" in command and "--appendonly yes" in command

    def test_every_app_service_that_talks_to_the_cache_also_talks_to_the_auth_redis(self, stack) -> None:
        services = _services(stack)
        env_hosts = {}
        for name, service in services.items():
            env = service.get("environment") or {}
            if isinstance(env, list):
                env = dict(item.split("=", 1) for item in env if "=" in item)
            if env.get("REDIS_HOST") == "redis" and "REDIS_PASSWORD_FILE" not in env:  # not the backup job
                env_hosts[name] = env.get("AUTH_REDIS_HOST")
        assert env_hosts, "no service uses the cache?"
        assert all(host == "redis_auth" for host in env_hosts.values()), env_hosts


def test_prod_and_dev_agree_on_the_auth_redis() -> None:
    prod, dev = _services("prod")["redis_auth"], _services("dev")["redis_auth"]
    assert _policy(prod) == _policy(dev) == "noeviction"
    assert prod["image"] == dev["image"] == _services("prod")["redis"]["image"]


def test_the_compose_comment_no_longer_says_auth_state_lives_on_the_lru_instance() -> None:
    text = COMPOSE["prod"].read_text(encoding="utf-8")
    assert "refresh tokens and rate\n    # limit state live here" not in text


AUTH_MODULES = ["services/jwt_auth.py", "services/security.py", "services/device_pairing.py",
                "services/desktop_handoff.py", "services/github_oauth_state.py", "infrastructure/http_limits.py"]


@pytest.mark.parametrize("module", AUTH_MODULES)
def test_auth_modules_use_the_auth_client_not_the_shared_one(module) -> None:
    text = (BACKEND / module).read_text(encoding="utf-8")
    assert "get_auth_redis_client" in text
    assert not re.search(r"import get_redis_client\s*$", text, re.M), f"{module} reads the evicting cache client"


def test_core_state_goes_through_state_backend() -> None:
    for path in ["aura_core/api/v3.py", "aura_core/api/agents.py", "aura_core/api/export.py",
                 "aura_core/api/billing.py", "aura_core/api/workspaces.py", "aura_core/api/skills.py"]:
        text = (BACKEND / path).read_text(encoding="utf-8")
        assert not re.search(r"SlidingWindowRateLimiter\(\s*container\.cache_backend", text), path
    assert "AutonomyStore(self.state_backend" in (BACKEND / "aura_core" / "container.py").read_text(encoding="utf-8")


class _Info:
    def __init__(self, memory: dict, stats: dict) -> None:
        self._m, self._s = memory, stats

    def info(self, section: str) -> dict:
        return self._m if section == "memory" else self._s


class TestEvictionStatus:
    def test_noeviction_is_safe_and_reports_evictions(self) -> None:
        state = redis_client.eviction_status(_Info(
            {"maxmemory_policy": "noeviction", "maxmemory": 134217728, "used_memory": 1000}, {"evicted_keys": 0}))
        assert state["policy_safe_for_auth_state"] is True and state["evicted_keys"] == 0 and state["reachable"]

    @pytest.mark.parametrize("policy", ["allkeys-lru", "volatile-lru", "allkeys-lfu"])
    def test_an_evicting_policy_is_not_safe_for_auth_state(self, policy) -> None:
        state = redis_client.eviction_status(_Info({"maxmemory_policy": policy}, {"evicted_keys": 12}))
        assert state["policy_safe_for_auth_state"] is False and state["evicted_keys"] == 12

    def test_a_dead_redis_is_reported_unreachable_not_raised(self) -> None:
        class Dead:
            def info(self, section):
                raise ConnectionError("down")

        assert redis_client.eviction_status(Dead()) == {"reachable": False, "error": "ConnectionError"}
        assert redis_client.eviction_status(None) == {"reachable": False}


class TestAuthClientSelection:
    def test_without_configuration_it_is_the_shared_client(self, monkeypatch) -> None:
        for name in ("AURA_AUTH_REDIS_URL", "AUTH_REDIS_HOST"):
            monkeypatch.delenv(name, raising=False)
        sentinel = object()
        monkeypatch.setattr(redis_client, "get_redis_client", lambda: sentinel)
        assert redis_client.get_auth_redis_client() is sentinel
        assert redis_client.auth_redis_is_dedicated() is False

    def test_with_a_host_it_is_its_own_connection(self, monkeypatch) -> None:
        made = []

        class FakeRedis:
            def __init__(self, **kw): made.append(kw)
            def ping(self): return True

        monkeypatch.setenv("AUTH_REDIS_HOST", "redis_auth")
        monkeypatch.setattr(redis_client.redis, "Redis", FakeRedis)
        monkeypatch.setattr(redis_client, "_auth_attempted", False)
        monkeypatch.setattr(redis_client, "_auth_client", None)
        monkeypatch.setattr(redis_client, "get_redis_client", lambda: pytest.fail("must not touch the shared client"))
        client = redis_client.get_auth_redis_client()
        assert isinstance(client, FakeRedis) and made[0]["host"] == "redis_auth"
        assert redis_client.auth_redis_is_dedicated() is True

    def test_hydration_builds_the_auth_url_from_the_same_password(self, monkeypatch, tmp_path) -> None:
        from infrastructure import secret_hydration

        secret = tmp_path / "pw"
        secret.write_text("s3cret\n")
        for name in ("AURA_REDIS_URL", "AURA_AUTH_REDIS_URL"):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("AURA_REDIS_PASSWORD_FILE", str(secret))
        monkeypatch.setenv("AUTH_REDIS_HOST", "redis_auth")
        monkeypatch.setenv("REDIS_HOST", "redis")
        secret_hydration.hydrate_secrets_from_files()
        import os

        assert os.environ["AURA_AUTH_REDIS_URL"] == "redis://:s3cret@redis_auth:6379/0"
        assert os.environ["AURA_REDIS_URL"] == "redis://:s3cret@redis:6379/0"
        os.environ.pop("AURA_AUTH_REDIS_URL", None)
        os.environ.pop("AURA_REDIS_URL", None)


def test_the_alerts_exist_and_read_the_gauges() -> None:
    groups = yaml.safe_load((REPO / "deploy/monitoring/alerts/aura.yml").read_text())["groups"]
    rules = {r["alert"]: r for g in groups for r in g["rules"] if "alert" in r}
    assert "aura_redis_evicted_keys" in rules["AuraAuthRedisEvicting"]["expr"] and "> 0" in rules["AuraAuthRedisEvicting"]["expr"]
    assert 'instance="auth"' in rules["AuraAuthRedisEvicting"]["expr"]
    assert "aura_redis_policy_unsafe" in rules["AuraAuthRedisUnsafePolicy"]["expr"]
    assert (REPO / "aura_backend/aura_core/control/assets/aura-alerts.yml").read_text() == \
           (REPO / "deploy/monitoring/alerts/aura.yml").read_text()


def test_the_railway_runbook_says_what_is_unverified() -> None:
    doc = (REPO / "docs/deployment/redis-eviction.md").read_text()
    for needle in ("UNVERIFIED", "maxmemory_policy", "AURA_AUTH_REDIS_URL", "noeviction", "/health/ready"):
        assert needle in doc


class TestReadinessReportsTheEvictionState:
    async def test_the_container_sets_the_gauges_and_reports_an_unsafe_auth_policy(self, container) -> None:
        values: dict[tuple, float] = {}

        class _Gauge:
            def __init__(self, name): self.name = name
            def labels(self, **labels):
                outer, key = self, tuple(sorted(labels.items()))
                class _Child:
                    def set(self, value): values[(outer.name, key)] = value
                return _Child()

        container.metrics.redis_evicted_keys = _Gauge("evicted")
        container.metrics.redis_policy_unsafe = _Gauge("unsafe")
        object.__setattr__(container.settings.infrastructure, "cache_backend", "redis")  # the fixture runs on memory

        async def probe():
            return {"auth": {"reachable": True, "maxmemory_policy": "allkeys-lru", "evicted_keys": 7,
                             "policy_safe_for_auth_state": False, "dedicated": False},
                    "cache": {"reachable": True, "maxmemory_policy": "allkeys-lru", "evicted_keys": 900,
                              "policy_safe_for_auth_state": False}}

        container.redis_eviction_probe = probe
        state = await container._redis_eviction_state()
        assert state["configured"] is True and state["auth"]["evicted_keys"] == 7
        assert values[("evicted", (("instance", "auth"),))] == 7
        assert values[("evicted", (("instance", "cache"),))] == 900
        assert values[("unsafe", (("instance", "auth"),))] == 1

    async def test_a_failing_probe_is_reported_not_raised(self, container) -> None:
        object.__setattr__(container.settings.infrastructure, "cache_backend", "redis")

        async def broken():
            raise RuntimeError("redis down")

        container.redis_eviction_probe = broken
        assert await container._redis_eviction_state() == {"configured": True, "error": "RuntimeError"}

    async def test_without_a_probe_it_says_nothing_is_configured(self, container) -> None:
        container.redis_eviction_probe = None
        assert await container._redis_eviction_state() == {"configured": False}


def test_the_gateway_attaches_a_probe_that_reads_both_clients(monkeypatch) -> None:
    """``aura_service`` wires the probe: both clients are read, off the loop, and the auth entry says
    whether it is a dedicated instance. (The probe itself is exercised, not just its presence.)"""
    import asyncio

    import aura_service

    seen = []

    class FakeRedis:
        def __init__(self, policy, evicted): self._p, self._e = policy, evicted
        def info(self, section):
            return {"maxmemory_policy": self._p, "maxmemory": 1, "used_memory": 1} if section == "memory" \
                else {"evicted_keys": self._e}

    monkeypatch.setattr(redis_client, "get_auth_redis_client", lambda: FakeRedis("noeviction", 0))
    monkeypatch.setattr(redis_client, "get_redis_client", lambda: FakeRedis("allkeys-lru", 41))
    monkeypatch.setenv("AUTH_REDIS_HOST", "redis_auth")
    app = aura_service.create_app()
    probe = app.state.aura.redis_eviction_probe
    assert probe is not None
    state = asyncio.run(probe())
    assert state["auth"]["policy_safe_for_auth_state"] is True and state["auth"]["dedicated"] is True
    assert state["cache"]["maxmemory_policy"] == "allkeys-lru" and state["cache"]["evicted_keys"] == 41
    seen.append(state)
