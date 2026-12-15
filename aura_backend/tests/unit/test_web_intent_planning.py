"""A short request that only the web can answer reaches the planner (2026-12-14).

Live test, Research Agent, Arabic: "what is the dollar rate in Egyptian pounds?" and "search the
Central Bank of Egypt's site" were answered by the model alone -- "I have no current data", "I
cannot access the internet" -- with ``web_search`` and ``fetch_url`` offered. Planning is the only
path that runs a tool, and ``needs_plan`` skipped it because both messages were short and named
no second step.
"""

from __future__ import annotations

import pytest

from aura_core.planning.engine import PlanningEngine, select_tool_lines
from aura_core.tools.web_intent import has_web_intent, matching_web_tool

_WEB = ("search_knowledge", "remember_fact", "web_search", "fetch_url")

_ASKS_THE_WEB = [
    "كم سعر الدولار بالجنيه المصري؟",
    "ابحث في موقع البنك المركزي المصري",
    "ابحث فى الإنترنت عن سعر الذهب",
    "ايه اخبار النهارده؟",
    "https://share.google/aBcD1234",
    "اقرأ هذا الرابط share.google/aBcD1234",
    "What's the USD to EGP rate today?",
    "search for flights to Rome",
    "latest news on the elections",
    "open www.cbe.org.eg",
    "weather in Cairo",
]

_DOES_NOT = [
    "hello",
    "كيف حالك؟",
    "write me a short poem about the sea",
    "انت مين؟",
    "translate 'good morning' to French",
    "النتيجة النهائية للحل؟",
    "What should I cook tonight?",
    "remind me to call mom tonight",
]


@pytest.mark.parametrize("message", _ASKS_THE_WEB)
def test_web_requests_are_recognised(message: str) -> None:
    assert has_web_intent(message)
    assert matching_web_tool(message, _WEB) == "web_search"


@pytest.mark.parametrize("message", _DOES_NOT)
def test_ordinary_messages_are_not(message: str) -> None:
    assert not has_web_intent(message)


def test_nothing_fires_without_a_web_tool_offered() -> None:
    assert matching_web_tool("كم سعر الدولار اليوم؟", ("search_knowledge",)) is None


def test_fetch_url_alone_is_reached_for_a_link() -> None:
    assert matching_web_tool("https://example.com/page", ("fetch_url",)) == "fetch_url"


def _engine() -> PlanningEngine:
    return PlanningEngine(router=object(), prompts=object())


def test_a_short_arabic_rate_question_is_planned_when_search_is_offered() -> None:
    message = "كم سعر الدولار بالجنيه المصري؟"
    assert len(message) < 40
    assert _engine().needs_plan(message, available_tools=_WEB)
    assert not _engine().needs_plan(message, available_tools=("search_knowledge",))


def test_a_pasted_link_is_planned() -> None:
    assert _engine().needs_plan("https://share.google/aBcD1234", available_tools=_WEB)


def test_small_talk_is_still_not_planned() -> None:
    assert not _engine().needs_plan("كيف حالك؟", available_tools=_WEB)


def test_the_web_tools_lead_the_planner_tool_block_for_an_arabic_goal() -> None:
    tools = [
        {"name": f"tool_{i}", "description": "Does something unrelated with records and files."}
        for i in range(40)
    ] + [
        {"name": "web_search", "description": "Search the web."},
        {"name": "fetch_url", "description": "Read a web page."},
    ]
    lines = select_tool_lines("ابحث في موقع البنك المركزي المصري عن سعر الدولار", tools, 400)
    assert lines and "web_search" in lines[0]
    assert any("fetch_url" in line for line in lines[:2])
