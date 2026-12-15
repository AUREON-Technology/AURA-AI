"""A custom agent built on the analyst keeps the plan-approval gate (KAN-196, D-6).

The task runner held the analyst's answer for the person (``plan_ready``) only when the persona
that ran was literally ``analyst``; a custom agent resolves to ``custom:<id>``, so its project plan
came back ``succeeded`` and skipped the approval before any Engineer work. It now keys on the base
persona the agent actually resolved to. The real gateway, queue, kernel and registry run; the only
stand-in is the model.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from tests.unit.test_agent_task_gateway import AUTH_A, _submit, _wait  # noqa: E402
from tests.unit.test_agent_task_projects import PLAN, _app, _plan_ready  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402


def _make_agent(client, base: str, headers=AUTH_A) -> str:
    made = client.post("/api/v3/agents", headers=headers, json={"name": f"On {base}", "base_agent": base})
    assert made.status_code == 201, made.text
    return made.json()["id"]


def _inbox(client, headers) -> list[dict]:
    body = client.get("/api/v3/notifications", headers=headers).json()
    return list(body.get("notifications") or body.get("items") or [])


def test_a_task_run_as_a_custom_analyst_ends_plan_ready(container) -> None:
    container.router.get("echo").queue(ScriptedTurn(text=PLAN))
    with TestClient(_app(container)) as client:
        agent_id = _make_agent(client, "analyst")
        task = _submit(client, "Build a Todo API", persona=agent_id).json()["task"]
        done = _wait(client, task["id"], AUTH_A, {"plan_ready", "succeeded", "failed"})
    assert done["status"] == "plan_ready", done
    assert done["result"]["resolved_agent"] == f"custom:{agent_id}"
    assert done["result"]["resolved_base_agent"] == "analyst"


def test_the_person_is_told_the_custom_analysts_plan_waits_for_them(container) -> None:
    container.router.get("echo").queue(ScriptedTurn(text=PLAN))
    with TestClient(_app(container)) as client:
        agent_id = _make_agent(client, "analyst")
        task = _submit(client, "Build a Todo API", persona=agent_id).json()["task"]
        _wait(client, task["id"], AUTH_A, {"plan_ready", "succeeded", "failed"})
        mine = [n for n in _inbox(client, AUTH_A) if n["kind"] == "plan_ready"]
    assert [n["params"] for n in mine] == [{"task_id": task["id"]}]


def test_a_custom_agent_on_another_persona_is_not_held_for_a_plan(container) -> None:
    container.router.get("echo").queue(ScriptedTurn(text="done"))
    with TestClient(_app(container)) as client:
        agent_id = _make_agent(client, "orchestrator")
        task = _submit(client, "say hi", persona=agent_id).json()["task"]
        done = _wait(client, task["id"], AUTH_A, {"plan_ready", "succeeded", "failed"})
    assert done["status"] == "succeeded", done
    assert done["result"]["resolved_base_agent"] == "orchestrator"


def test_the_built_in_analyst_still_ends_plan_ready_and_carries_no_base_marker(container) -> None:
    with TestClient(_app(container)) as client:
        done = _plan_ready(container, client, headers=AUTH_A)
    assert done["status"] == "plan_ready", done
    assert "resolved_base_agent" not in done["result"]  # a built-in persona is its own base

