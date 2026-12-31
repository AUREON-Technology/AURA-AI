"""``ToolSpec.warm_up``: the place a tool works in gets ready before the tool's own time starts (Dec 31).

The first step after an OK waited for a sleeping workspace inside its own 15 seconds and timed out."""

from __future__ import annotations

import asyncio

import pytest

from aura_core.adapters.coding_fakes import InMemorySandboxRunner
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import tool
from aura_core.tools.coding import _SessionAdapter, build_sandbox_tools
from aura_core.tools.registry import ToolRegistry


def _context(**metadata) -> ToolContext:
    return ToolContext(user_id=UserId("u1"), correlation_id="turn-1", deadline_s=30.0, metadata=metadata)


async def _call(registry: ToolRegistry, name: str):
    result, _ = await registry.execute(
        ToolCall(id=ToolCallId("c1"), name=name, arguments={}), _context(), capabilities=())
    return result


@tool("quick", "Answers at once.", timeout_s=0.2)
async def quick() -> str:
    return "here"


class TestTheRegistry:
    async def test_the_wait_is_not_taken_from_the_tools_time(self) -> None:
        async def slow(_context) -> None:
            await asyncio.sleep(0.5)

        registry = ToolRegistry()
        registry.register(quick.warmed_by(slow))
        assert (await _call(registry, "quick")).content == "here"

    async def test_the_tool_runs_and_speaks_for_itself_when_it_fails(self) -> None:
        async def broken(_context) -> None:
            raise RuntimeError("no")

        registry = ToolRegistry()
        registry.register(quick.warmed_by(broken))
        assert (await _call(registry, "quick")).ok


class _Sleeper(InMemorySandboxRunner):
    def __init__(self) -> None:
        super().__init__()
        self.woken: list[str] = []

    async def wake_workspace(self, handle) -> None:
        self.woken.append(handle.task_id)


class _Resolver:
    async def handle(self, context, repo=None):
        class Handle:
            task_id = "w1"

        return Handle()


class TestTheWorkspace:
    async def test_a_turn_wakes_it_once_in_a_while(self) -> None:
        runner, sessions = _Sleeper(), _SessionAdapter(resolver=_Resolver())
        for _ in range(3):
            await sessions.wake(_context(), runner)
        assert runner.woken == ["w1"]

    async def test_a_runner_that_never_sleeps_is_not_asked(self) -> None:
        await _SessionAdapter(resolver=_Resolver()).wake(_context(), InMemorySandboxRunner())

    def test_every_tool_that_works_in_it_waits_for_it(self) -> None:
        specs = {t.spec.name: t.spec for t in build_sandbox_tools(
            InMemorySandboxRunner(), workspace_manager=object(), host_git=object(), part_reading=True)}
        for name in ("write_file", "edit_file", "run_command", "git_diff", "git_commit", "read_code", "search_code"):
            assert specs[name].warm_up is not None, name
        for name in ("open_workspace", "list_workspaces", "destroy_workspace"):
            assert specs[name].warm_up is None, name
