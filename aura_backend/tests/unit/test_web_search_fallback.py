"""A web request the planner left without a tool still searches (2026-12-20).

Live chat, Arabic: "what is the official gold price today" was answered by search; "price of a
21-carat gram", "search for its price in EGP" and "search for the price" were each answered "I
have no current data" with ``web_search`` offered. The planner saw only the bare message, so
"its" had no referent, and when it answered directly the turn ran no tool at all.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from aura_core.domain.planning import StepKind
from aura_core.planning.engine import PlanningEngine, follow_up_goal

_TOOLS = [
    {"name": "web_search", "description": "Search the web.", "parameters": {}},
    {"name": "search_knowledge", "description": "Search notes.", "parameters": {}},
]


class _Prompts:
    def render(self, name, variables):
        return SimpleNamespace(text=f"{name}: {variables.get('goal', '')}")


class _Router:
    def __init__(self, text: str = "", fail: bool = False) -> None:
        self._text, self._fail = text, fail

    async def complete(self, request):
        if self._fail:
            raise TimeoutError("planner timed out")
        return SimpleNamespace(text=self._text, usage=None)


_RESPOND_ONLY = json.dumps(
    {"steps": [{"id": "s1", "kind": "respond", "description": "answer", "depends_on": []}]}
)


def _engine(router) -> PlanningEngine:
    return PlanningEngine(router=router, prompts=_Prompts())


class TestTheReferentReachesThePlanner:
    def test_a_short_web_request_carries_the_question_before_it(self) -> None:
        goal = follow_up_goal("ابحث عن سعره بالجنية المصري", "٣٬٦٨٥ دولار", "كم سعر جرام الذهب عيار 21")
        assert goal.startswith("ابحث عن سعره بالجنية المصري")
        assert "كم سعر جرام الذهب عيار 21" in goal

    def test_a_message_that_is_not_a_web_request_is_unchanged(self) -> None:
        assert follow_up_goal("الاونصة كم جرام", "x", "y") == "الاونصة كم جرام"

    def test_a_long_web_request_states_its_own_subject(self) -> None:
        message = "ابحث عن " + "سعر الذهب في مصر اليوم " * 8
        assert follow_up_goal(message, "x", "y") == message

    def test_without_an_earlier_question_nothing_is_added(self) -> None:
        assert follow_up_goal("ابحث عن السعر", None, None) == "ابحث عن السعر"


class TestAWebRequestAlwaysSearches:
    async def test_a_respond_only_plan_becomes_a_search(self) -> None:
        goal = _engine(_Router(_RESPOND_ONLY)).goal_from_message(
            follow_up_goal("ابحث عن سعره بالجنية المصري", "x", "كم سعر جرام الذهب عيار 21")
        )
        plan = await _engine(_Router(_RESPOND_ONLY)).plan(goal, available_tools=_TOOLS)

        tool_steps = [s for s in plan.steps if s.kind is StepKind.TOOL]
        assert [s.tool for s in tool_steps] == ["web_search"]
        query = tool_steps[0].arguments["query"]
        assert "الذهب" in query and "الجنية" in query
        assert plan.steps[-1].kind is StepKind.RESPOND
        assert plan.steps[-1].depends_on == (tool_steps[0].id,)
        assert plan.fallback_reason is None

    async def test_a_planner_that_times_out_still_searches(self) -> None:
        goal = _engine(_Router(fail=True)).goal_from_message("كم سعر الدولار اليوم")
        plan = await _engine(_Router(fail=True)).plan(goal, available_tools=_TOOLS)

        assert [s.tool for s in plan.steps if s.kind is StepKind.TOOL] == ["web_search"]
        assert plan.fallback_reason is None

    async def test_a_plan_that_already_has_a_tool_is_left_alone(self) -> None:
        own = json.dumps({"steps": [
            {"id": "s1", "kind": "tool", "tool": "search_knowledge",
             "arguments": {"query": "x"}, "description": "look in notes"},
        ]})
        goal = _engine(_Router(own)).goal_from_message("ابحث عن سعر الدولار")
        plan = await _engine(_Router(own)).plan(goal, available_tools=_TOOLS)
        assert [s.tool for s in plan.steps] == ["search_knowledge"]

    @pytest.mark.parametrize("message", ["الاونصة كم جرام", "write a poem about the sea"])
    async def test_an_ordinary_question_is_not_turned_into_a_search(self, message: str) -> None:
        goal = _engine(_Router(_RESPOND_ONLY)).goal_from_message(message)
        plan = await _engine(_Router(_RESPOND_ONLY)).plan(goal, available_tools=_TOOLS)
        assert not [s for s in plan.steps if s.kind is StepKind.TOOL]

    async def test_without_web_search_offered_nothing_changes(self) -> None:
        goal = _engine(_Router(_RESPOND_ONLY)).goal_from_message("كم سعر الدولار اليوم")
        plan = await _engine(_Router(_RESPOND_ONLY)).plan(goal, available_tools=_TOOLS[1:])
        assert not [s for s in plan.steps if s.kind is StepKind.TOOL]


class TestOnlyAStrongRequestForcesASearch:
    """The planning gate is wide on purpose; forcing a search over the planner's own answer is not."""

    @pytest.mark.parametrize("message", [
        "اشرح الفرق بين الحرارة ودرجة الحرارة",
        "اكتب لي رسالة اليوم",
        "ايه اللي حصل في مكان اخر",
        "موقع الرياض على الخريطة",
        "what time is it now",
    ])
    async def test_a_message_that_only_looks_web_shaped_keeps_the_planners_answer(self, message: str) -> None:
        goal = _engine(_Router(_RESPOND_ONLY)).goal_from_message(message)
        plan = await _engine(_Router(_RESPOND_ONLY)).plan(goal, available_tools=_TOOLS)
        assert not [s for s in plan.steps if s.kind is StepKind.TOOL]

    @pytest.mark.parametrize("message", [
        "درجة الحرارة في القاهرة", "كم سعر الدولار اليوم", "ابحث عن السعر", "latest AI news",
        "search for flights to Rome",
    ])
    async def test_an_explicit_or_daily_changing_request_does_search(self, message: str) -> None:
        goal = _engine(_Router(_RESPOND_ONLY)).goal_from_message(message)
        plan = await _engine(_Router(_RESPOND_ONLY)).plan(goal, available_tools=_TOOLS)
        assert [s.tool for s in plan.steps if s.kind is StepKind.TOOL] == ["web_search"]
