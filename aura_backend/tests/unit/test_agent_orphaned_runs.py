"""A run whose worker died reads as finished (FR-AG-10, AG-104, KAN-294).

Before, only *cancel* closed such a run, so a client following ``/logs`` never stopped.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.api.agent_runs import STALE_RUN_S
from aura_core.domain.agent_runs import AgentRun, AgentRunStatus
from aura_core.domain.identifiers import AgentRunId, UserId
from aura_core.execution.cancellation import RunCancellation

ALICE = {"Authorization": "Bearer alice"}


@pytest.fixture
def client(container):
    async def authenticator(request):
        return Principal(user_id=UserId("alice"), email="alice@example.com", email_verified=True)

    with TestClient(build_app(container, authenticator=authenticator)) as c:
        yield c


async def _running(container, *, silent_for_s: int) -> AgentRun:
    at = datetime.now(timezone.utc) - timedelta(seconds=silent_for_s)
    run = AgentRun(id=AgentRunId.new(), user_id=UserId("alice"), agent_id="orchestrator", turn_id="t",
                   correlation_id="c", status=AgentRunStatus.RUNNING, created_at=at, updated_at=at)
    await container.agent_runs.save_run(run)
    return run


def _read(client, run_id: str, where: str) -> dict:
    if where == "list":
        return client.get("/api/v3/agents/runs", headers=ALICE).json()["runs"][0]
    suffix = "" if where == "detail" else f"/{where}"
    return client.get(f"/api/v3/agents/runs/{run_id}{suffix}", headers=ALICE).json()


@pytest.mark.parametrize("where", ["status", "logs", "detail", "list"])
async def test_an_orphaned_run_reads_as_cancelled(client, container, where) -> None:
    run = await _running(container, silent_for_s=STALE_RUN_S + 60)

    body = _read(client, run.id.value, where)

    assert body["status"] == "cancelled", body
    if where in ("status", "logs"):
        assert body["terminal"] is True
    stored = await container.agent_runs.get_run(run.id, user_id=UserId("alice"))
    assert (stored.status, stored.stop_reason) == ("cancelled", "orphaned")


@pytest.mark.parametrize("where", ["status", "logs", "detail", "list"])
async def test_a_run_saved_recently_stays_running(client, container, where) -> None:
    run = await _running(container, silent_for_s=60)

    assert _read(client, run.id.value, where)["status"] == "running"


async def test_a_quiet_run_this_server_is_executing_stays_running(client, container) -> None:
    run = await _running(container, silent_for_s=STALE_RUN_S + 60)

    watch = container.run_cancellation.watch("alice", run.id.value)
    try:
        assert _read(client, run.id.value, "status")["status"] == "running"
    finally:
        await watch.close()


@pytest.mark.parametrize("cancel_asked", [False, True])
async def test_a_quiet_run_another_server_is_executing_stays_running(client, container, cancel_asked) -> None:
    # A long tool or a pause can leave the run row unsaved past STALE_RUN_S (the loop saves once a pass).
    run = await _running(container, silent_for_s=STALE_RUN_S + 60)
    other_server = RunCancellation(container.cache_backend, poll_interval_s=0.01)
    if cancel_asked:  # a cancelled run still finishes its current step
        await other_server.request("alice", run.id.value)

    watch = other_server.watch("alice", run.id.value)
    try:
        await asyncio.sleep(0.05)
        assert _read(client, run.id.value, "status")["status"] == "running"
    finally:
        await watch.close()


async def test_a_run_stays_running_when_the_cache_cannot_answer(client, container, monkeypatch) -> None:
    run = await _running(container, silent_for_s=STALE_RUN_S + 60)

    async def down(key):
        raise ConnectionError("cache is down")

    monkeypatch.setattr(container.cache_backend, "get", down)

    assert await container.run_cancellation.is_alive("alice", run.id.value) is True


@pytest.mark.parametrize("path", ["search", "timeline"])
async def test_history_reads_an_orphaned_run_as_cancelled(client, container, path) -> None:
    await _running(container, silent_for_s=STALE_RUN_S + 60)

    body = client.get(f"/api/v3/agents/runs/{path}", headers=ALICE).json()

    found = body["runs"][0] if path == "search" else body["days"][0]["items"][0]
    assert found["status"] == "cancelled", body


async def test_an_orphaned_run_can_be_retried(client, container) -> None:
    run = await _running(container, silent_for_s=STALE_RUN_S + 60)

    answer = client.post("/api/v3/chat", headers=ALICE, json={"message": "again", "retry_of": run.id.value})

    assert answer.status_code == 200, answer.text
