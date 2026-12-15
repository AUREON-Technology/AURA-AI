"""Agent tasks and a restart: what ``/health/ready`` says, the boot warning, the interrupted notice."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.config import load_settings  # noqa: E402
from tests.unit.test_agent_task_projects import AUTH_E, ENG, TASKS, _app, _engineer_ready  # noqa: E402


def test_readiness_reports_whether_tasks_survive_a_restart(container):
    health = asyncio.run(container.health())
    block = health["task_store"]
    assert set(block) == {"enabled", "backend", "durable"}
    # The test container is pinned to the in-memory substrate on purpose (conftest).
    assert block["backend"] == "memory" and block["durable"] is False


def test_redis_counts_as_durable(container):
    infra = container.settings.infrastructure  # frozen: set through object, and put back
    before = infra.cache_backend
    object.__setattr__(infra, "cache_backend", "redis")
    try:
        assert container.task_store_status()["durable"] is True
    finally:
        object.__setattr__(infra, "cache_backend", before)


def _production_env(monkeypatch, cache: str) -> None:
    # Only the cache setting matters here: validation may still raise for unrelated production
    # requirements, which this test does not exercise.
    monkeypatch.setenv("AURA_ENVIRONMENT", "production")
    monkeypatch.setenv("AURA_CACHE_BACKEND", cache)
    monkeypatch.setenv("AURA_REDIS_URL", "redis://localhost:6379/0")


def _cache_warnings(caplog):
    return [r for r in caplog.records if "AURA_CACHE_BACKEND" in r.getMessage()]


@pytest.mark.parametrize("cache,expected", [("memory", True), ("redis", False)])
def test_production_warns_about_a_memory_cache_only(monkeypatch, caplog, cache, expected):
    _production_env(monkeypatch, cache)
    with caplog.at_level(logging.WARNING, logger="aura_core.config"):
        try:
            load_settings(refresh=True, validate=True)
        except Exception:
            pass  # unrelated production requirements may refuse; the warning is emitted before
    assert bool(_cache_warnings(caplog)) is expected


def test_a_task_found_interrupted_is_notified_once(container):
    from aura_core.tasks import AgentTask

    long_ago = datetime.now(timezone.utc) - timedelta(minutes=30)
    orphan = AgentTask(
        id="orphan-eng", owner=ENG, goal="lost", persona="engineer", status="running",
        priority="normal", created_at=long_ago, updated_at=long_ago, started_at=long_ago,
        heartbeat_at=long_ago, attempts=1,
    )
    asyncio.run(container.agent_task_store.create(orphan, {"message": "lost"}))
    with TestClient(_app(container)) as client:
        _engineer_ready(container, client)
        for _ in range(3):  # three reads, one notice
            body = client.get(f"{TASKS}/orphan-eng", headers=AUTH_E).json()["task"]
            assert body["status"] == "failed" and body["error"]["kind"] == "interrupted"
        inbox = client.get("/api/v3/notifications", headers=AUTH_E).json()
        items = list(inbox.get("notifications") or inbox.get("items") or [])
        mine = [n for n in items if n["kind"] == "task_finished" and n["params"]["task_id"] == "orphan-eng"]
        assert len(mine) == 1 and mine[0]["params"]["status"] == "failed"
