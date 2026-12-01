"""A project task's delivery reaches the turn and its tools (Phase 3, ADR-063).

The task's ``delivery`` intent rides on the turn (``TurnRequest.delivery``, kept in the stored
request), and the kernel hands ``task_id`` and ``delivery`` to every tool call through
``ToolContext.metadata`` -- which is what lets the GitHub tools enforce the recorded branch and
``package_workspace`` file its ZIP under the right task.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.domain.tools import ToolCategory, ToolSensitivity  # noqa: E402
from aura_core.kernel import TurnRequest  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402
from aura_core.tasks import AgentTask, spec_to_turn, turn_to_spec  # noqa: E402
from aura_core.tools.base import tool  # noqa: E402
from tests.unit.test_agent_task_projects import AUTH_A, TASKS, _app, _wait  # noqa: E402

DELIVERY = {"repo": "acme/app", "base": "develop", "target": "cloud", "mode": "pull_request",
            "agent_branch": "aura/3f2a9c1e-todo-api"}


def test_the_stored_request_round_trips_delivery() -> None:
    turn = TurnRequest(message="m", user_id=UserId("u"), delivery=DELIVERY)
    now = datetime.now(timezone.utc)
    task = AgentTask(id="t1", owner="u", goal="m", persona="engineer", status="queued",
                     priority="normal", created_at=now, updated_at=now)
    assert dict(spec_to_turn(turn_to_spec(turn), task=task).delivery) == DELIVERY


def test_tools_see_the_task_id_and_delivery(container) -> None:
    seen: list[dict] = []

    @tool("record_delivery_context", "Records what it was given.",
          category=ToolCategory.UTILITY, sensitivity=ToolSensitivity.PUBLIC)
    async def record_delivery_context(context) -> str:  # noqa: ANN001
        seen.append(dict(context.metadata))
        return "ok"

    container.tools.register(record_delivery_context, overwrite=True)
    container.router.get("echo").queue(
        ScriptedTurn(text='{"steps": [{"id": "s1", "kind": "tool", "tool": "record_delivery_context", '
                          '"arguments": {}, "description": "record"}]}'),
        ScriptedTurn(text="done"),
    )
    with TestClient(_app(container)) as client:
        created = client.post(TASKS, headers=AUTH_A, json={
            "goal": "record the delivery context please", "plan": True,
            "delivery": {"repo": "acme/app", "base": "develop"},
        })
        assert created.status_code == 202, created.text
        task = created.json()["task"]
        _wait(client, task["id"], AUTH_A, {"succeeded", "failed"})
    assert seen, "the tool ran"
    assert seen[0]["task_id"] == task["id"]
    assert seen[0]["delivery"] == task["delivery"]
    time.sleep(0)
