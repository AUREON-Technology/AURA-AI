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
        created = client.post(TASKS, headers=AUTH_A, json={"persona": task_persona(client, AUTH_A), 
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


# -- Task 4: the planner is told how to deliver; the download; what was delivered -----------

import asyncio  # noqa: E402

from aura_core.domain.delivery import delivery_note  # noqa: E402
from aura_core.domain.engineering import EngineerRun, EngineerRunStatus  # noqa: E402
from aura_core.domain.identifiers import EngineerRunId  # noqa: E402
from aura_core.tasks.artifacts import build_workspace_zip  # noqa: E402
from tests.unit.test_agent_task_projects import AUTH_B  # noqa: E402


def test_the_planner_is_told_how_to_deliver_per_mode() -> None:
    pr = delivery_note(DELIVERY)
    assert "aura/3f2a9c1e-todo-api" in pr and "develop" in pr and "draft pull request" in pr
    assert "package_workspace" in delivery_note({"mode": "zip", "target": "cloud"})
    assert "own folder" in delivery_note({"mode": "folder", "target": "desktop"})
    assert delivery_note({"mode": "pull_request", "repo": "a/b", "base": None,
                          "agent_branch": "aura/x-y"}).count("default branch") >= 1
    assert delivery_note(None) == ""


async def test_an_engineer_turn_with_a_delivery_plans_with_the_note(container) -> None:
    from tests.unit.test_file_authoring import _Planner, _rig
    from aura_core.domain.engineering import ENGINEER_CONSENT_NOTICE_VERSION

    planner = _Planner()
    goals: list[str] = []
    original = planner.plan

    async def plan(goal, **kwargs):
        goals.append(goal.description)
        return await original(goal, **kwargs)

    planner.plan = plan
    await _rig(container, planner)
    await container.engineer_consent.accept(UserId("dn"), ENGINEER_CONSENT_NOTICE_VERSION,
                                            at=datetime.now(timezone.utc))
    container.router.get("echo").queue(ScriptedTurn(text="x = 1\n"), ScriptedTurn(text="ok"))
    await container.kernel.run(TurnRequest(
        message="Build it", user_id=UserId("dn"), agent="engineer", capabilities=("engineer_agent",),
        plan=True, delivery={"mode": "zip", "target": "cloud"}))
    assert goals and "package_workspace" in goals[0]


from tests.unit._task_personas import task_persona  # noqa: E402

def _alice_task(client) -> dict:
    created = client.post(TASKS, headers=AUTH_A, json={"persona": task_persona(client, AUTH_A), 
        "goal": "Build a Todo API", "plan": False, "use_tools": False,
        "delivery": {"target": "cloud"}})
    assert created.status_code == 202, created.text
    return created.json()["task"]


def test_the_artifact_downloads_for_its_owner_only(container) -> None:
    container.router.get("echo").queue(ScriptedTurn(text="ok"))
    with TestClient(_app(container)) as client:
        task = _alice_task(client)
        assert client.get(f"{TASKS}/{task['id']}/artifact", headers=AUTH_A).status_code == 404
        data = build_workspace_zip([("app.py", "x = 1\n")])
        asyncio.run(container.task_artifacts.put("alice", task["id"], data=data,
                                                 meta={"name": "project-abc.zip", "files": 1, "skipped": []}))
        got = client.get(f"{TASKS}/{task['id']}/artifact", headers=AUTH_A)
        assert got.status_code == 200 and got.content == data
        assert got.headers["content-type"] == "application/zip"
        assert 'filename="project-abc.zip"' in got.headers["content-disposition"]
        assert client.get(f"{TASKS}/{task['id']}/artifact", headers=AUTH_B).status_code == 404
        view = client.get(f"{TASKS}/{task['id']}", headers=AUTH_A).json()["task"]
        assert view["delivered"]["artifact"]["name"] == "project-abc.zip"
        assert view["delivered"]["artifact"]["files"] == 1


def test_delivered_reports_the_pr_url_from_the_runs(container) -> None:
    container.router.get("echo").queue(ScriptedTurn(text="ok"))
    with TestClient(_app(container)) as client:
        task = _alice_task(client)
        stored = asyncio.run(container.agent_task_store.get("alice", task["id"]))
        now = datetime.now(timezone.utc)
        url = "https://github.com/acme/app/pull/7"
        for correlation, pr in ((stored.correlation_id, url), ("another-task", "https://x/pull/9")):
            asyncio.run(container.engineer_runs.record(EngineerRun(
                id=EngineerRunId.new(), user_id=UserId("alice"), turn_id="t", correlation_id=correlation,
                persona="engineer", tool="github_create_draft_pull_request", call_id="c",
                status=EngineerRunStatus.SUCCEEDED, created_at=now, updated_at=now, pr_url=pr)))
        view = client.get(f"{TASKS}/{task['id']}", headers=AUTH_A).json()["task"]
        assert view["delivered"]["pr_url"] == url
