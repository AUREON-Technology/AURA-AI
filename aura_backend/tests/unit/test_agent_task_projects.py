"""Project tasks over the agent task gateway: delivery intent and plan mode (Phase 1).

The real stack on the in-memory substrate, as in ``test_agent_task_gateway.py``: the ASGI app,
the real queue and store, and the real kernel running each task on the scripted echo provider.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.api import Principal, build_app  # noqa: E402
from aura_core.domain.errors import AuthenticationError  # noqa: E402
from aura_core.domain.identifiers import UserId  # noqa: E402
from aura_core.llm.providers.echo import ScriptedTurn  # noqa: E402

ALICE, BOB = "alice", "bob"
AUTH_A = {"Authorization": f"Bearer {ALICE}"}
AUTH_B = {"Authorization": f"Bearer {BOB}"}
TASKS = "/api/v3/agents/tasks"


def _app(container):
    people = {ALICE: (), BOB: ()}

    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in people:
            raise AuthenticationError("unknown principal")
        name = header[7:]
        return Principal(user_id=UserId(name), email=f"{name}@example.com",
                         capabilities=people[name], email_verified=True)

    return build_app(container, authenticator=authenticator)


def _wait(client, task_id, headers, want, timeout=15.0):
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        last = client.get(f"{TASKS}/{task_id}", headers=headers).json()["task"]
        if last["status"] in want:
            return last
        time.sleep(0.03)
    raise AssertionError(f"task never reached {want}: {last}")


def _submit(client, goal="Build a Todo API", headers=AUTH_A, **extra):
    return client.post(TASKS, json={"goal": goal, "plan": False, "use_tools": False, **extra},
                       headers=headers)


class TestDelivery:
    def test_delivery_is_stored_with_mode_and_agent_branch(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            created = _submit(client, delivery={"repo": "acme/app", "base": "develop", "target": "cloud"})
            assert created.status_code == 202, created.text
            task = created.json()["task"]
            assert task["delivery"] == {
                "repo": "acme/app", "base": "develop", "target": "cloud", "mode": "pull_request",
                "agent_branch": f"aura/{task['id'].replace('-', '')[:8]}-build-a-todo-api",
            }
            # Kept on the stored record, not only echoed back.
            again = client.get(f"{TASKS}/{task['id']}", headers=AUTH_A).json()["task"]
            assert again["delivery"] == task["delivery"]
            assert again["handoff"] is None

    def test_no_repo_on_desktop_is_folder_delivery(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            task = _submit(client, delivery={"target": "desktop"}).json()["task"]
            assert task["delivery"] == {"repo": None, "base": None, "target": "desktop", "mode": "folder"}

    def test_no_delivery_is_null(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            task = _submit(client).json()["task"]
            assert task["delivery"] is None and task["handoff"] is None

    @pytest.mark.parametrize("delivery", [
        {"repo": "acme"}, {"repo": "a/b/c"}, {"repo": "acme/app", "base": "-x"},
        {"repo": "acme/app", "base": "a..b"}, {"target": "moon"}, {"repo": "acme/app", "extra": 1},
    ])
    def test_bad_delivery_is_422(self, container, delivery) -> None:
        with TestClient(_app(container)) as client:
            assert _submit(client, delivery=delivery).status_code == 422


class TestPlanMode:
    def test_plan_mode_is_accepted_and_an_unknown_one_is_422(self, container) -> None:
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            assert _submit(client, plan_mode="fast").status_code == 202
            assert _submit(client, plan_mode="whenever").status_code == 422

    def test_plan_mode_survives_the_queue(self, container) -> None:
        """The queue runs a task from its stored request; a field missing there is silently
        dropped between submission and the run."""
        container.router.get("echo").queue(ScriptedTurn(text="ok"))
        with TestClient(_app(container)) as client:
            task = _submit(client, plan_mode="fast").json()["task"]
            spec = asyncio.run(container.agent_task_store.spec(ALICE, task["id"]))
            assert spec["plan_mode"] == "fast"


def test_the_stored_request_round_trips_plan_mode() -> None:
    from aura_core.domain.identifiers import UserId as _UserId
    from aura_core.kernel.kernel import TurnRequest
    from aura_core.tasks import AgentTask, spec_to_turn, turn_to_spec

    turn = TurnRequest(message="m", user_id=_UserId("u"), plan_mode="review")
    spec = turn_to_spec(turn)
    now = datetime.now(timezone.utc)
    task = AgentTask(id="t1", owner="u", goal="m", persona="orchestrator", status="queued",
                     priority="normal", created_at=now, updated_at=now)
    assert spec_to_turn(spec, task=task).plan_mode == "review"
