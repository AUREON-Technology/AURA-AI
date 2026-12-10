"""A background child is read-only (WP-03, G-02, BR-001; the synchronous path is unchanged, BR-002).

``delegate_to_agent`` told the planner a write that needs confirmation is refused, but the record tools
(``create_*`` / ``update_*`` / ``delete_*``) are side-effecting at PERSONAL sensitivity and never ask for
confirmation, so a delegated child -- and, worse, one running in the background with nobody watching --
could create and delete the user's records unprompted. The fix is in the grant, not in a prompt nobody
would answer: a background child is handed only the tools that do not change anything, so a write is not
refused halfway, it is simply not on offer. Everything here runs through the real container, registry,
policy and a recursive ``AIKernel.run``; only the planning model is scripted.
"""

from __future__ import annotations


from aura_core.domain.tools import ToolSensitivity  # noqa: F401  (documents the level the leak was at)
from tests.unit.test_autonomy_profile import ScriptedPlanner
from tests.unit.test_background_delegation import _call, _container, _context

PERSONAS = ("task_planner", "finance_advisor", "health_companion")


def _spy_requests(container) -> list:
    seen: list = []
    real = container.kernel.run

    async def run(request):
        seen.append(request)
        return await real(request)

    container.kernel.run = run
    return seen


async def _delegate(container, target: str, *, background: bool, subtask="note it down"):
    arguments = {"target_agent_id": target, "subtask": subtask}
    if background:
        arguments["background"] = True
    return await _call(container, "delegate_to_agent", arguments, _context(allowed_tools=None))


async def _count_tasks(container) -> int:
    listed, _ = await _call(container, "list_tasks", {}, _context(allowed_tools=None, agent_id="task_planner"))
    return sum(1 for line in str(listed.content).splitlines() if line.startswith("- ["))


class TestTheGrantHasNoWrites:
    async def test_a_background_child_is_offered_no_side_effecting_tool_for_any_record_persona(self) -> None:
        container = _container()
        await container.startup()
        seen = _spy_requests(container)
        for persona in PERSONAS:
            container.providers[0].queue()  # nothing scripted: the echo provider answers
            result, _ = await _delegate(container, persona, background=True)
            assert result.ok, (persona, result.content)
        await container.agent_tasks.drain()

        assert len(seen) == len(PERSONAS)
        for persona, request in zip(PERSONAS, seen):
            grant = request.delegated_tool_grant
            assert grant is not None and grant, f"{persona}: a background child gets an explicit grant"
            writers = sorted(n for n in grant if container.tools.spec(n).side_effecting)
            assert writers == [], f"{persona} could still write: {writers}"
            assert request.delegated_tool_prefixes == frozenset(), "prefix grants (MCP tools) are not provably read-only"
            assert any(n.startswith("list_") for n in grant), f"{persona} keeps its read tools"

    async def test_a_synchronous_child_keeps_its_writes(self) -> None:
        """BR-002: the person is watching, so the interactive path is exactly what it was."""
        container = _container()
        await container.startup()
        seen = _spy_requests(container)
        result, _ = await _delegate(container, "task_planner", background=False)
        assert result.ok, result.content
        grant = seen[0].delegated_tool_grant
        assert grant is not None and {"create_task", "update_task", "delete_task"} <= grant


class TestNothingIsWritten:
    async def test_a_planned_create_in_the_background_writes_no_record(self) -> None:
        container = _container()
        await container.startup()
        container.kernel._deps.planner = ScriptedPlanner("create_task", {"title": "buy milk"})
        before = await _count_tasks(container)

        result, _ = await _delegate(container, "task_planner", background=True, subtask="add a task: buy milk")
        assert result.ok, result.content
        await container.agent_tasks.drain()
        assert await _count_tasks(container) == before, "a background child wrote a record"

    async def test_the_same_plan_run_synchronously_does_write_so_the_test_can_fail(self) -> None:
        """The control: without it, the test above would pass for a child that never reaches the tool."""
        container = _container()
        await container.startup()
        container.kernel._deps.planner = ScriptedPlanner("create_task", {"title": "buy milk"})
        before = await _count_tasks(container)

        result, _ = await _delegate(container, "task_planner", background=False, subtask="add a task: buy milk")
        assert result.ok, result.content
        assert await _count_tasks(container) == before + 1


class TestTheDescriptionSaysSo:
    async def test_the_planner_is_told_a_background_child_cannot_write(self) -> None:
        container = _container()
        await container.startup()
        spec = container.tools.spec("delegate_to_agent")
        text = spec.description.lower()
        assert "background" in text and "read-only" in text
        assert "cannot create, change or delete" in text or "cannot create, change, or delete" in text
