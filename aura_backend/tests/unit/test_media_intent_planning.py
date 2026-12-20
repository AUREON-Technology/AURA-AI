"""A request for a picture, chart, video or file reaches the planner (ADR-084, 2026-12-20).

First live picture test, Orchestrator, Automatic: "generate an image describe the Agentic AI
workflow at all." was answered "I'm unable to create images directly" with create_image offered.
``needs_plan`` skipped planning (no multi-step marker), and planning is the only path that runs a
tool.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from aura_core.domain.planning import StepKind
from aura_core.planning.engine import PlanningEngine, select_tool_lines
from aura_core.tools.media_intent import matching_media_tool, media_intent

_MEDIA = ("search_knowledge", "remember_fact", "create_image", "make_chart", "make_file", "make_video")

_ASKS = [
    ("generate an image describe the Agentic AI workflow at all.", "create_image"),
    ("draw me a cat on a skateboard", "create_image"),
    ("an image of a sunset over Cairo", "create_image"),
    ("ارسم صورة لقطة على شاطئ", "create_image"),
    ("عايز صوره لشعار الشركه", "create_image"),
    ("make a bar chart of monthly sales", "make_chart"),
    ("اعمل لي رسم بياني للمبيعات", "make_chart"),
    ("export this as a PDF", "make_file"),
    ("create an excel spreadsheet with the budget", "make_file"),
    ("اعمل ملف pdf بالتقرير", "make_file"),
    ("make a short video about our product", "make_video"),
]

_DOES_NOT = [
    "hello",
    "what is in this image?",
    "tell me about pictures from mars",
    "summarize this document",
    "هل الصورة دي واضحة؟",
    "كيف حالك؟",
]


@pytest.mark.parametrize(("message", "tool"), _ASKS)
def test_requests_to_make_something_reach_their_tool(message: str, tool: str) -> None:
    assert matching_media_tool(message, _MEDIA) == tool


@pytest.mark.parametrize("message", _DOES_NOT)
def test_ordinary_messages_are_not(message: str) -> None:
    assert media_intent(message) is None


def test_nothing_fires_without_the_tool_offered() -> None:
    assert matching_media_tool("generate an image of a cat", ("make_file", "search_knowledge")) is None


def _engine(router=None) -> PlanningEngine:
    return PlanningEngine(router=router or object(), prompts=_Prompts())


def test_the_live_picture_request_is_planned() -> None:
    message = "generate an image describe the Agentic AI workflow at all."
    assert _engine().needs_plan(message, available_tools=_MEDIA)
    assert not _engine().needs_plan(message, available_tools=("search_knowledge",))


def test_the_picture_tool_leads_a_full_tool_block() -> None:
    tools = [{"name": f"tool_{i}", "description": "Does something unrelated with records."} for i in range(40)]
    tools.append({"name": "create_image", "description": "Make a picture from a description."})
    lines = select_tool_lines("ارسم صورة لقطة على شاطئ", tools, 300)
    assert lines and "create_image" in lines[0]


class _Prompts:
    def render(self, name, variables):
        return SimpleNamespace(text=f"{name}: {variables.get('goal', '')}")


class _Router:
    def __init__(self, text: str) -> None:
        self._text = text

    async def complete(self, request):
        return SimpleNamespace(text=self._text, usage=None)


_RESPOND_ONLY = json.dumps({"steps": [{"id": "s1", "kind": "respond", "description": "answer", "depends_on": []}]})
_TOOLS = [
    {"name": "create_image", "description": "Make a picture.", "parameters": {}},
    {"name": "search_knowledge", "description": "Search notes.", "parameters": {}},
]


async def test_a_respond_only_plan_for_a_picture_draws_it() -> None:
    engine = _engine(_Router(_RESPOND_ONLY))
    message = "generate an image describe the Agentic AI workflow at all."
    plan = await engine.plan(engine.goal_from_message(message), available_tools=_TOOLS)
    tool_steps = [s for s in plan.steps if s.kind is StepKind.TOOL]
    assert [s.tool for s in tool_steps] == ["create_image"]
    assert tool_steps[0].arguments["prompt"] == message
    assert plan.steps[-1].kind is StepKind.RESPOND and plan.fallback_reason is None


async def test_a_respond_only_plan_for_anything_else_stays_an_answer() -> None:
    engine = _engine(_Router(_RESPOND_ONLY))
    plan = await engine.plan(engine.goal_from_message("tell me about pictures from mars"), available_tools=_TOOLS)
    assert all(s.kind is not StepKind.TOOL for s in plan.steps)
