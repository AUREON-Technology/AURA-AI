"""Changes to agent definitions and run cancels are audited with ids and field names only
(DATA-AG-02, KAN-291). Task actions are audited by ``agent_tasks._audit`` already."""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.domain.agent_runs import AgentRun, AgentRunStatus
from aura_core.domain.identifiers import AgentRunId, UserId

ALICE = {"Authorization": "Bearer alice"}
SECRET = "do not record these words"


@pytest.fixture
def client(container):
    async def authenticator(request):
        return Principal(user_id=UserId("alice"), email="alice@example.com", email_verified=True)

    with TestClient(build_app(container, authenticator=authenticator)) as c:
        yield c


async def _events(container, prefix: str = "agents.") -> list:
    return list(reversed(await container.audit.query(action=prefix)))


def _create(client) -> str:
    response = client.post("/api/v3/agents", headers=ALICE, json={
        "name": "Planner", "base_agent": "task_planner", "instruction": SECRET})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def test_every_definition_change_records_one_event_without_the_text(client, container) -> None:
    agent = _create(client)
    client.patch(f"/api/v3/agents/{agent}", headers=ALICE, json={"instruction": SECRET, "description": SECRET})
    client.put(f"/api/v3/agents/{agent}/config", headers=ALICE, json={"instruction": SECRET})
    copy = client.post(f"/api/v3/agents/{agent}/clone", headers=ALICE, json={"name": "Copy"}).json()["id"]
    client.delete(f"/api/v3/agents/{agent}", headers=ALICE)

    events = await _events(container)

    assert [e.action for e in events] == [
        "agents.create", "agents.update", "agents.configure", "agents.clone", "agents.delete"]
    assert [e.detail["agent_id"] for e in events] == [agent, agent, agent, copy, agent]
    assert events[0].detail["fields"] == ["base_agent", "instruction", "name"]
    assert events[1].detail["fields"] == ["description", "instruction"]
    assert events[2].detail["fields"] == ["allowed_tools", "instruction", "risk_ceiling"]
    assert events[3].detail["source_agent_id"] == agent
    assert all(e.actor == "alice@example.com" and e.outcome == "ok" for e in events)
    assert SECRET not in json.dumps([e.detail for e in events] + [e.resource for e in events])


async def test_a_refused_change_records_nothing(client, container) -> None:
    client.patch("/api/v3/agents/00000000-0000-4000-8000-000000000000", headers=ALICE, json={"name": "x"})

    assert await _events(container) == []


@pytest.mark.parametrize("silent_since, orphaned", [(None, False), (datetime(2020, 1, 1, tzinfo=timezone.utc), True)])
async def test_cancelling_a_run_is_recorded(client, container, silent_since, orphaned) -> None:
    at = silent_since or datetime.now(timezone.utc)
    run = AgentRun(id=AgentRunId.new(), user_id=UserId("alice"), agent_id="orchestrator", turn_id="t",
                   correlation_id="c", status=AgentRunStatus.RUNNING, created_at=at, updated_at=at)
    await container.agent_runs.save_run(run)

    client.post(f"/api/v3/agents/runs/{run.id.value}/cancel", headers=ALICE)

    events = await _events(container, "agents.run_cancel")
    assert [e.detail["run_id"] for e in events] == [run.id.value]
    assert events[0].detail.get("orphaned", False) is orphaned


async def test_a_failing_audit_sink_does_not_block_the_change(client, container, monkeypatch) -> None:
    async def broken(event):
        raise RuntimeError("audit store is down")

    monkeypatch.setattr(container.audit, "record", broken)

    assert _create(client)
