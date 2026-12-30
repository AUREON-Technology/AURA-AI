"""A turn works where the person chose (simpler app, step 5; docs/plans/simpler-app-screens_plan.md).

A connected computer used to win over every choice: a build sent to the cloud, and a cloud session's
own turn, ran their commands on the person's machine whenever AURA was open there. Now the choice
(``github``, ``cloud`` or ``desktop``) travels with the turn, and the tools keep to it. Without one,
nothing changes: a connected computer first, then the sandbox.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.adapters.host_agent import (
    CompositeSandboxRunner,
    HostAgentRegistry,
    HostAgentSandboxRunner,
    HostAgentSession,
)
from aura_core.domain import UserId
from aura_core.domain.delivery import Delivery
from aura_core.domain.errors import ToolExecutionError
from aura_core.kernel import TurnRequest
from aura_core.adapters.docker_sandbox import SandboxError
from aura_core.tools.coding import _SandboxSessionCache, _SessionAdapter

_ME = UserId("u1")


async def _with_computer() -> HostAgentRegistry:
    registry = HostAgentRegistry()

    async def send(frame):
        session.resolve({"type": "result", "id": frame["id"], "result": {"task_id": "on-computer"}})

    session = HostAgentSession(_ME, send)
    await registry.register(session)
    return registry


def _composite(registry: HostAgentRegistry) -> CompositeSandboxRunner:
    return CompositeSandboxRunner(host_runner=HostAgentSandboxRunner(registry), fallback=InMemorySandboxRunner())


def _context(place: str | None, **metadata):
    return SimpleNamespace(user_id=_ME, correlation_id="c", metadata={"place": place, **metadata})


class TestTheRunnerKeepsToThePlace:
    @pytest.mark.parametrize(("place", "on_computer"), [(None, True), ("desktop", True), ("cloud", False)])
    async def test_with_a_computer_connected(self, place, on_computer) -> None:
        handle = await _composite(await _with_computer()).create_task(user_id=_ME, place=place)
        assert (handle.task_id == "on-computer") is on_computer

    async def test_the_sandbox_is_not_a_stand_in_for_the_computer(self) -> None:
        runner = _composite(HostAgentRegistry())
        with pytest.raises(SandboxError, match="not connected"):
            await runner.create_task(user_id=_ME, place="desktop")
        assert await runner.create_task(user_id=_ME)  # nobody chose: the sandbox, as before


class TestTheCodingToolsKeepToThePlace:
    async def _adapter(self, *, computer: bool, gate=None) -> _SessionAdapter:
        registry = await _with_computer() if computer else HostAgentRegistry()
        return _SessionAdapter(cache=_SandboxSessionCache(_composite(registry)), host_agent_registry=registry,
                               server_gate=gate)

    async def test_a_cloud_turn_never_reaches_a_connected_computer(self) -> None:
        adapter = await self._adapter(computer=True)
        assert await adapter._desktop_active(_context(None)) is True
        assert await adapter._desktop_active(_context("cloud")) is False
        assert (await adapter.handle(_context("cloud"))).task_id != "on-computer"

    async def test_a_cloud_turn_still_passes_the_cloud_rules(self) -> None:
        asked = []

        async def gate(context) -> None:
            asked.append(context.metadata["place"])
            raise ToolExecutionError("cloud is not open to you", tool="workspace")

        adapter = await self._adapter(computer=True, gate=gate)
        with pytest.raises(ToolExecutionError, match="not open"):
            await adapter.handle(_context("cloud"))
        assert asked == ["cloud"]

    async def test_work_sent_to_the_computer_is_refused_when_it_is_off(self) -> None:
        adapter = await self._adapter(computer=False)
        with pytest.raises((ToolExecutionError, SandboxError), match="not connected"):
            await adapter.handle(_context("desktop"))
        with pytest.raises(ToolExecutionError, match="not connected"):
            await adapter._desktop_active(_context("desktop"))

    async def test_nothing_is_run_for_work_sent_to_github(self) -> None:
        adapter = await self._adapter(computer=True)
        with pytest.raises(ToolExecutionError, match="nothing is run"):
            await adapter.handle(_context("github"))


class TestTheTurnSaysItsPlace:
    def _request(self, **kwargs) -> TurnRequest:
        return TurnRequest(message="hi", user_id=_ME, agent="engineer", capabilities=("engineer_agent",), **kwargs)

    @pytest.mark.parametrize(("kwargs", "place"), [
        ({}, None),
        ({"place": "github"}, "github"),
        ({"code_session": True}, "cloud"),
        ({"delivery": {"target": "desktop"}}, "desktop"),
        ({"delivery": {"target": "cloud"}}, "cloud"),
        ({"delivery": {"target": "elsewhere"}}, None),
    ])
    def test_from_the_choice_the_session_or_the_build(self, container, kwargs, place) -> None:
        request = self._request(**kwargs)
        assert container.kernel.place_of(request) == place
        assert container.kernel._tool_context(request, tainted=False).metadata["place"] == place

    async def test_what_the_model_is_offered(self, container) -> None:
        kernel = container.kernel
        hidden = await kernel.hidden_tool_names(_ME, "github")
        assert {"run_command", "clone_repository"} <= hidden
        assert not any(name.startswith("github_") for name in hidden)
        offered = {d["name"] for d in await kernel._tool_declarations(self._request(place="github"))}
        assert "analyze_python_ast" in offered, "what needs no checkout stays"
        assert not offered & {"run_command", "write_file", "git_push", "open_workspace"}

    async def test_policy_does_not_treat_a_cloud_turn_as_the_computer(self, container) -> None:
        container.host_agent_registry = await _with_computer()
        assert await container._host_routed(_context(None)) is True
        assert await container._host_routed(_context("cloud")) is False

    def test_an_approved_call_runs_where_it_was_proposed(self, container) -> None:
        resume = SimpleNamespace(message="m", agent="engineer", workspace_root=None, host_device_id=None,
                                 custom_agent=None, origin=None, place="cloud")
        assert container.kernel._resumed_request(self._request(place="desktop"), resume).place == "cloud"
        older = SimpleNamespace(**{**vars(resume), "place": None})
        assert container.kernel._resumed_request(self._request(place="desktop"), older).place == "desktop"


def test_a_build_on_github_needs_a_repository() -> None:
    assert Delivery("o/r", None, "github").mode == "pull_request"
    with pytest.raises(ValueError, match="repo"):
        Delivery(None, None, "github")


class TestTheRoutesTakeThePlace:
    @pytest.fixture
    def client(self, container):
        from fastapi.testclient import TestClient

        from aura_core.api import Principal, build_app

        async def authenticate(request) -> Principal:
            return Principal(user_id=_ME, email="dev@example.com", capabilities=("engineer_agent",))

        with TestClient(build_app(container, authenticator=authenticate)) as test_client:
            yield test_client

    @pytest.fixture
    def seen(self, container, monkeypatch) -> list[TurnRequest]:
        turns: list[TurnRequest] = []
        run = container.kernel.run

        async def recording(turn):
            turns.append(turn)
            return await run(replace(turn, use_tools=False))

        monkeypatch.setattr(container.kernel, "run", recording)
        return turns

    _TURN = {"message": "list the files", "plan": False, "use_tools": False, "use_memory": False, "use_knowledge": False}

    def test_a_chat_turn(self, client, seen) -> None:
        assert client.post("/api/v3/chat", json={**self._TURN, "place": "github"}).status_code == 200
        assert client.post("/api/v3/chat", json=self._TURN).status_code == 200
        assert [t.place for t in seen] == ["github", None]

    def test_the_cloud_is_a_session_not_a_word(self, client, seen) -> None:
        assert client.post("/api/v3/chat", json={**self._TURN, "place": "cloud"}).status_code == 422
        assert seen == []


class TestTheFolderOfATurnSentElsewhere:
    """A turn sent to GitHub or the cloud has no folder to look in first, even when one is named."""

    @pytest.mark.parametrize(("place", "folder"), [("desktop", "/work/app"), (None, "/work/app"), ("github", None)])
    def test_only_the_computer_has_the_folder(self, place: str | None, folder: str | None) -> None:
        from aura_core.kernel import AIKernel

        kernel = AIKernel.__new__(AIKernel)
        kernel._resolve_agent = lambda request: SimpleNamespace(id="engineer")  # type: ignore[method-assign]
        request = TurnRequest(message="look", user_id=UserId("u"), agent="engineer",
                              workspace_root="/work/app", place=place)
        assert kernel._folder_of(request) == folder
