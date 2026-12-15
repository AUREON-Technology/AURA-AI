"""A delegated background sub-task answers to the kill switch, pause and redirect, and has HTTP routes (AG-016).

``delegate_to_agent(background=true)`` (ADR-040) runs a child turn in a task of its own. That turn was
registered nowhere the controls look -- stop-all, pause and redirect only reached the turns an HTTP
request awaited -- and the only way to list or cancel the task was a tool the model calls. Driven
through the real container, a real ``AIKernel.run`` and the real ASGI app.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json

from fastapi.testclient import TestClient

from aura_core.api import Principal, build_app
from aura_core.config import load_settings
from aura_core.container import Container
from aura_core.domain import ToolCall, ToolCallId
from aura_core.domain.errors import AuthenticationError
from aura_core.domain.identifiers import UserId
from aura_core.llm.providers.echo import ScriptedTurn
from aura_core.ports.runtime import ToolContext
from tests.unit.test_autonomy_profile import CAPS

ALICE, BOB = UserId("alice"), UserId("bob")


def _container() -> Container:
    base = load_settings(refresh=True, validate=False)
    return Container(dataclasses.replace(
        base, reasoning=dataclasses.replace(base.reasoning, background_delegation_enabled=True)))


def _context(user: UserId = ALICE) -> ToolContext:
    return ToolContext(user_id=user, correlation_id="c1", deadline_s=30.0, agent_id="orchestrator",
                       capabilities=(), delegation_depth=0, session_id="parent-session", allowed_tools=None)


async def _start_slow_child(container: Container, user: UserId = ALICE) -> str:
    container.providers[0].queue(ScriptedTurn(text="never", delay_ms=20_000))
    result, _ = await container.tools.execute(
        ToolCall(id=ToolCallId("t"), name="delegate_to_agent", arguments={
            "target_agent_id": "finance_advisor", "subtask": "slow", "background": True}),
        _context(user))
    assert result.ok, result.content
    await asyncio.sleep(0.1)  # the child turn has begun
    return json.loads(result.content)["agent_task_id"]


class TestTheChildTurnIsControlled:
    async def test_a_background_child_is_a_turn_the_controls_can_reach(self) -> None:
        container = _container()
        await container.startup()
        await _start_slow_child(container)
        turns = container.kernel.active_turns
        assert turns.count(ALICE.value) == 1
        assert turns.pause_user(ALICE.value) == 1
        assert turns.redirect_user(ALICE.value, "do something else") == 1
        await container.shutdown()

    async def test_stop_all_ends_a_background_child_as_cancelled(self) -> None:
        container = _container()
        await container.startup()
        task_id = await _start_slow_child(container)
        stopped = container.kernel.active_turns.stop_user(ALICE.value)
        assert [s.kind for s in stopped] == ["subtask"]
        await container.agent_tasks.drain()
        assert (await container.agent_tasks.get(ALICE.value, task_id)).status == "cancelled"
        await container.shutdown()


def _client(container: Container) -> TestClient:
    async def authenticator(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer ") or header[7:] not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(header[7:]), role="Developer", capabilities=CAPS)

    return TestClient(build_app(container, authenticator=authenticator))


def _auth(user: str) -> dict:
    return {"Authorization": f"Bearer {user}"}


class TestRoutes:
    def test_stop_all_also_cancels_background_tasks_and_says_so(self) -> None:
        container = _container()
        with _client(container) as client:
            task_id = client.portal.call(lambda: _start_slow_child(container))
            stop = client.post("/api/v3/agents/stop-all", headers=_auth("alice"))
            assert stop.status_code == 200
            assert stop.json()["background_tasks_cancelled"] == 1
            client.portal.call(container.agent_tasks.drain)
            got = client.get(f"/api/v3/agents/subtasks/{task_id}", headers=_auth("alice"))
            assert got.json()["status"] == "cancelled"

    def test_they_can_be_listed_and_cancelled_by_their_owner_only(self) -> None:
        container = _container()
        with _client(container) as client:
            task_id = client.portal.call(lambda: _start_slow_child(container))
            listed = client.get("/api/v3/agents/subtasks", headers=_auth("alice")).json()
            assert [t["agent_task_id"] for t in listed["tasks"]] == [task_id]
            assert client.get("/api/v3/agents/subtasks", headers=_auth("bob")).json()["tasks"] == []

            foreign = client.post(f"/api/v3/agents/subtasks/{task_id}/cancel", headers=_auth("bob"))
            assert foreign.status_code == 404
            assert client.get(f"/api/v3/agents/subtasks/{task_id}", headers=_auth("bob")).status_code == 404

            mine = client.post(f"/api/v3/agents/subtasks/{task_id}/cancel", headers=_auth("alice"))
            assert mine.status_code == 200 and mine.json()["status"] == "cancelled"

    def test_without_background_delegation_the_routes_say_so(self) -> None:
        base = load_settings(refresh=True, validate=False)
        with _client(Container(base)) as client:
            off = client.get("/api/v3/agents/subtasks", headers=_auth("alice"))
            assert off.status_code == 404 and "not enabled" in json.dumps(off.json())
