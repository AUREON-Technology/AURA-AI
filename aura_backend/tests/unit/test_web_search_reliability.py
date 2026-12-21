"""Planner -> executor -> web_search, end to end, with only the network stood in (2026-12-20).

The real ``PlanningEngine`` (its model call scripted), the real ``ExecutionEngine`` and
``ToolRegistry``, and the real ``web_search`` tool over ``httpx.MockTransport``. What is pinned:
a web request the planner mishandles still searches, exactly once; a failing search retries a
bounded number of times and is then reported as what it was; and nothing is invented either way.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import httpx
import pytest

from aura_core.domain.planning import StepKind, StepStatus
from aura_core.execution import ExecutionEngine
from aura_core.kernel.kernel import AIKernel
from aura_core.planning import PlanningEngine
from aura_core.planning.engine import follow_up_goal
from aura_core.prompts import build_default_registry
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry
from aura_core.tools.websearch import build_web_search_tool

BASE = "http://searxng.internal:8080"
@pytest.fixture
def tool_context(user):
    from aura_core.ports.runtime import ToolContext

    return ToolContext(user_id=user, correlation_id="test-correlation", deadline_s=30.0)


_RESPOND_ONLY = '{"steps": [{"id": "s1", "kind": "respond", "description": "answer"}]}'


class _Router:
    def __init__(self, body: str | Exception) -> None:
        self.body = body

    async def complete(self, request):  # noqa: ANN001
        if isinstance(self.body, Exception):
            raise self.body
        return SimpleNamespace(text=self.body, usage=None)


def _results(n: int, content: str | None = None) -> dict:
    return {"results": [
        {"title": f"Gold {i}", "url": f"https://prices.example/{i}",
         "content": content or f"21k: {3000 + i} EGP", "engine": "duckduckgo"} for i in range(n)
    ]}


class _Search:
    """A SearXNG stand-in that counts the requests it receives."""

    def __init__(self, behaviour) -> None:
        self.requests: list[httpx.Request] = []
        self.behaviour = behaviour

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.behaviour(request)


def _registry(search: _Search, metrics, events, audit) -> ToolRegistry:
    registry = ToolRegistry(policy=ToolPolicy(), metrics=metrics, event_bus=events, audit=audit)
    registry.register_all(build_web_search_tool(base_url=BASE, transport=httpx.MockTransport(search)))
    return registry


def _planner(body: str | Exception) -> PlanningEngine:
    return PlanningEngine(router=_Router(body), prompts=build_default_registry())


async def _run(planner_body, message, search, tool_context, metrics, events, audit, *, previous_user=None):
    registry = _registry(search, metrics, events, audit)
    planner = _planner(planner_body)
    goal = planner.goal_from_message(follow_up_goal(message, None, previous_user))
    plan = await planner.plan(goal, available_tools=[{"name": "web_search", "description": "Search the web."}])
    outcome = await ExecutionEngine(tools=registry).execute(plan, context=tool_context)
    return plan, outcome


@pytest.mark.parametrize("planner_body", [_RESPOND_ONLY, '{"steps": []}', "not json at all", TimeoutError("planner timed out")])
async def test_a_misbehaving_planner_still_searches_exactly_once(
    planner_body, tool_context, metrics, events, audit,
) -> None:
    search = _Search(lambda r: httpx.Response(200, json=_results(3)))
    plan, outcome = await _run(
        planner_body, "ابحث عن سعره بالجنية المصري", search, tool_context, metrics, events, audit,
        previous_user="كم سعر جرام الذهب عيار 21",
    )
    assert len(search.requests) == 1, "one search, not zero and not two"
    assert [s.tool for s in plan.steps if s.kind is StepKind.TOOL] == ["web_search"]
    assert "الذهب" in search.requests[0].url.params["q"], "the referent reached the search engine"
    assert outcome.summary_for_context()[0][0] == "web_search"


async def test_the_planners_own_search_is_not_doubled(tool_context, metrics, events, audit) -> None:
    own = json.dumps({"steps": [
        {"id": "s1", "kind": "tool", "tool": "web_search", "arguments": {"query": "usd egp today"},
         "description": "search"},
        {"id": "s2", "kind": "respond", "description": "answer", "depends_on": ["s1"]},
    ]})
    search = _Search(lambda r: httpx.Response(200, json=_results(2)))
    plan, _ = await _run(own, "كم سعر الدولار اليوم", search, tool_context, metrics, events, audit)
    assert len(search.requests) == 1
    assert search.requests[0].url.params["q"] == "usd egp today"


async def test_a_general_question_does_not_search(tool_context, metrics, events, audit) -> None:
    search = _Search(lambda r: httpx.Response(200, json=_results(1)))
    for message in ("الاونصة كم جرام", "what is 12 * 7", "اشرح لي الفرق بين الأسهم والسندات"):
        plan, _ = await _run(_RESPOND_ONLY, message, search, tool_context, metrics, events, audit)
        assert not [s for s in plan.steps if s.kind is StepKind.TOOL], message
    assert search.requests == []


class TestSearchFailures:
    @pytest.mark.parametrize("name,behaviour", [
        ("timeout", lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("slow", request=r))),
        ("unreachable", lambda r: (_ for _ in ()).throw(httpx.ConnectError("refused", request=r))),
        ("http 503", lambda r: httpx.Response(503)),
        ("not searxng", lambda r: httpx.Response(200, text="<html>nope</html>")),
    ])
    async def test_a_failing_search_retries_a_bounded_number_of_times_then_says_why(
        self, name, behaviour, tool_context, metrics, events, audit,
    ) -> None:
        search = _Search(behaviour)
        plan, outcome = await _run(
            _RESPOND_ONLY, "كم سعر الدولار اليوم", search, tool_context, metrics, events, audit,
        )
        step = next(s for s in outcome.plan.steps if s.tool == "web_search")
        assert step.status is StepStatus.FAILED
        assert 1 <= len(search.requests) <= step.max_attempts <= 2, "bounded: never a retry storm"
        assert outcome.summary_for_context() == [], "an error text is not evidence"
        (note,) = AIKernel._step_notes(outcome)
        assert "NOT seen" in note or "have NOT seen" in note
        assert "Say plainly" in note

    async def test_an_empty_search_is_reported_as_empty_not_as_failure(
        self, tool_context, metrics, events, audit,
    ) -> None:
        search = _Search(lambda r: httpx.Response(200, json={"results": []}))
        _, outcome = await _run(
            _RESPOND_ONLY, "كم سعر الدولار اليوم", search, tool_context, metrics, events, audit,
        )
        results = outcome.summary_for_context()
        assert len(search.requests) == 1 and results
        (note,) = AIKernel._web_grounding_notes(
            "كم سعر الدولار اليوم", {"web_search"}, results, (),
        )
        assert "returned no results" in note

    async def test_a_search_that_worked_makes_no_excuse(self, tool_context, metrics, events, audit) -> None:
        search = _Search(lambda r: httpx.Response(200, json=_results(3, "سعر الدولار اليوم 54.10 جنيه")))
        _, outcome = await _run(
            _RESPOND_ONLY, "كم سعر الدولار اليوم", search, tool_context, metrics, events, audit,
        )
        assert AIKernel._web_grounding_notes(
            "كم سعر الدولار اليوم", {"web_search"}, outcome.summary_for_context(), (),
        ) == []
