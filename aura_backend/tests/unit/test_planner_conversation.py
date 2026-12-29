"""The Engineer's planner sees the session so far (docs/plans/code-sessions-one-screen_plan.md).

"Now do the same for /orders" reached the planner alone, with nothing saying what "the same" was.
"""

from __future__ import annotations

from types import SimpleNamespace

from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.messages import Message
from aura_core.domain.planning import Goal
from aura_core.execution.confirmations import _plan_from_dict, _plan_to_dict
from aura_core.kernel.kernel import TurnRequest
from aura_core.planning.engine import planner_conversation

HISTORY = [Message.user("Add pagination to /items"), Message.assistant("GET /items takes a cursor now.")]


class Router:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def complete(self, request):
        self.prompts.append(request.conversation.messages[-1].content)
        return SimpleNamespace(
            text='{"steps":[{"id":"s1","kind":"tool","tool":"edit_file","description":"d","arguments":{}},'
                 '{"id":"s2","kind":"respond","description":"say","depends_on":["s1"]}]}',
            usage=SimpleNamespace(total_tokens=10))


def _planner(container, router):
    from aura_core.planning.engine import PlanningEngine

    return PlanningEngine(router=router, prompts=container.prompts)


TOOLS = [{"name": n, "description": "x" * 90, "parameters": {"properties": {"path": {"type": "string"}}}}
         for n in ("edit_file", *(f"tool_{i}" for i in range(80)))]


class TestText:
    def test_newest_kept_oldest_first_and_bounded(self) -> None:
        text = planner_conversation(HISTORY, "They work on inventory-api.")
        assert text.splitlines() == [
            "Earlier: They work on inventory-api.", "Person: Add pagination to /items",
            "Assistant: GET /items takes a cursor now."]
        long = planner_conversation([m for i in range(50) for m in (
            Message.user(f"ask {i} " + "a" * 900), Message.assistant(f"did {i} " + "b" * 900))])
        assert len(long) <= 2400 and "did 49" in long and "ask 0 " not in long
        assert planner_conversation([], "") == "" and planner_conversation(None) == ""


class TestPrompt:
    async def test_the_goal_stays_first_and_the_tools_keep_their_room(self, container) -> None:
        router = Router()
        planner = _planner(container, router)
        said = planner_conversation(HISTORY)
        plain = await planner.plan(Goal(description="Now do the same for /orders"), available_tools=TOOLS, agentic=True)
        await planner.plan(Goal(description="Now do the same for /orders", conversation=said),
                           available_tools=TOOLS, agentic=True)
        without, with_it = router.prompts
        assert "/items" not in without and "takes a cursor now" in with_it
        assert with_it.index("do the same for /orders") < with_it.index("Background: this session")
        assert abs(with_it.count("tool_") - without.count("tool_")) <= 1  # its room, not the tools'
        assert plain.goal.conversation == ""

    async def test_a_new_plan_and_a_resumed_one_keep_it(self, container) -> None:
        router = Router()
        planner = _planner(container, router)
        plan = await planner.plan(Goal(description="Same for /orders", conversation="Person: add a cursor"),
                                  available_tools=TOOLS, agentic=True)
        revised = await planner.replan(plan, reason="user_redirect", available_tools=TOOLS, limit=5, feedback=["x"])
        assert "add a cursor" in router.prompts[-1] and revised.goal.conversation == "Person: add a cursor"
        assert _plan_from_dict(_plan_to_dict(plan)).goal.conversation == "Person: add a cursor"
        old = _plan_to_dict(plan)
        del old["goal"]["conversation"]  # a plan held before this change
        assert _plan_from_dict(old).goal.conversation == ""


class TestWho:
    def _request(self, agent: str) -> TurnRequest:
        return TurnRequest(message="Now do the same for /orders", user_id=UserId("u"), session_id=SessionId("s"),
                           agent=agent, capabilities=frozenset({"write:code", "execute:code"}))

    def test_the_engineer_gets_it_and_an_ordinary_chat_does_not(self, container, monkeypatch) -> None:
        kernel = container.kernel
        monkeypatch.setattr(kernel, "_resolve_agent", lambda request: SimpleNamespace(
            max_plan_iterations=8 if request.agent == "engineer" else 1))
        got = kernel._with_planner_background(self._request("engineer"), HISTORY, "", None)
        assert "Add pagination to /items" in got.planner_background
        assert kernel._with_planner_background(self._request("orchestrator"), HISTORY, "", None).planner_background == ""
        assert kernel._with_planner_background(self._request("engineer"), HISTORY, "", object()).planner_background == ""

    async def test_it_reaches_the_planner_through_the_kernel(self, container, monkeypatch) -> None:
        kernel = container.kernel
        seen: list[Goal] = []

        async def plan(goal, **kwargs):
            seen.append(goal)
            return SimpleNamespace(fallback_reason=None, steps=())

        monkeypatch.setattr(kernel._deps.planner, "plan", plan)
        from dataclasses import replace

        request = replace(self._request("orchestrator"), planner_background="Person: Add pagination to /items")
        await kernel._compose_plan(request, request.message, ())
        assert seen[0].conversation == "Person: Add pagination to /items"
        assert seen[0].description == "Now do the same for /orders"
