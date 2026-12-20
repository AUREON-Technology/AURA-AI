"""The original gold-price chat, replayed against the real routing, planning, search, memory and
context code with only the network, the planner's model call and the summariser stood in for
(2026-12-20).

The live chat: today's gold ounce price, then a 21-carat gram price, then "search for its price in
EGP", then a unit question, the USD/EGP rate, unrelated chat, and finally "calculate the 21-carat
gram price in EGP". It failed three ways: short follow-ups stayed with a persona that cannot search,
"its" had no referent for the planner, and by the end the model had forgotten the ounce price and
invented one. Each is asserted away here. No real model runs, so this proves the wiring and the
invariants; it does not prove how a real model words an answer.
"""

from __future__ import annotations

import json
import re
from types import SimpleNamespace

import httpx
import pytest

from aura_core.agents.registry import build_default_agent_registry
from aura_core.agents.routing import AgentRouter, route_candidates
from aura_core.context import ContextEngine, ContextRequest
from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.planning import StepKind
from aura_core.domain.web_intent import has_web_intent
from aura_core.execution import ExecutionEngine
from aura_core.llm import InMemoryCache
from aura_core.memory.session import EpisodicMemory
from aura_core.planning import PlanningEngine
from aura_core.planning.engine import follow_up_goal
from aura_core.ports.runtime import ToolContext
from aura_core.prompts import build_default_registry
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry
from aura_core.tools.websearch import build_web_search_tool

SID, UID = SessionId("gold"), UserId("u")
OUNCE_USD, USD_EGP = "3,685.10", "54.10"

TURNS = [
    "ما سعر الذهب الرسمي اليوم",
    "كم سعر جرام الذهب عيار 21",
    "ابحث عن سعره بالجنية المصري",
    "الاونصة كم جرام",
    "كم سعر الدولار اليوم بالجنية المصري",
    "اكتب لي جملة عن البحر",
    "ما عاصمة فرنسا",
    "ترجم good morning للعربية",
    "اعطني نصيحة للنوم",
    "اشرح الفرق بين الحرارة ودرجة الحرارة",
    "الأحسن احسب سعر جرام الذهب عيار 21 مقابل الجنية المصري",
]


def _searx(request: httpx.Request) -> httpx.Response:
    query = request.url.params["q"]
    if "الدولار" in query:
        content = f"البنك المركزي: الدولار = {USD_EGP} جنيه"
    elif "الذهب" in query:
        content = f"الذهب سبوت {OUNCE_USD} دولار للأونصة، وعيار 21 يقارب 3,850 جنيه"
    else:
        content = "no relevant result"
    return httpx.Response(200, json={"results": [
        {"title": "Prices", "url": "https://prices.example/live", "content": content, "engine": "duckduckgo"}
    ]})


@pytest.fixture
def searches() -> list[str]:
    return []


@pytest.fixture
def registry(metrics, events, audit, searches):
    def handler(request: httpx.Request) -> httpx.Response:
        searches.append(request.url.params["q"])
        return _searx(request)

    reg = ToolRegistry(policy=ToolPolicy(), metrics=metrics, event_bus=events, audit=audit)
    reg.register_all(build_web_search_tool(base_url="http://searxng.internal:8080",
                                           transport=httpx.MockTransport(handler)))
    return reg


class _PlannerModel:
    """The planner's model call: always answers 'just respond', the failure that started this."""

    async def complete(self, request):  # noqa: ANN001
        return SimpleNamespace(text='{"steps": [{"id": "s1", "kind": "respond", "description": "answer"}]}',
                               usage=None)


async def _summariser_that_drops_figures(transcript: str, previous: str) -> str:
    # A bad summariser on purpose: prose without any figure, and every other call returns nothing.
    _summariser_that_drops_figures.calls += 1
    return "" if _summariser_that_drops_figures.calls % 2 == 0 else "The user chatted about prices and general topics."


_summariser_that_drops_figures.calls = 0


def _assistant_text(message: str, evidence: str | None) -> str:
    if evidence:
        figure = re.search(r"\d[\d,]*\.\d+", evidence)
        return f"{evidence}【source=prices.example】" if figure else evidence
    if "الاونصة كم جرام" in message:
        return "الأونصة تساوي تقريبا 31.1035 جرام"
    return f"رد عام على: {message}"


async def test_the_gold_conversation_end_to_end(registry, searches, tool_context_factory=None) -> None:
    _summariser_that_drops_figures.calls = 0
    candidates = route_candidates(build_default_agent_registry())
    router = AgentRouter(None, mode="words")
    planner = PlanningEngine(router=_PlannerModel(), prompts=build_default_registry())
    executor = ExecutionEngine(tools=registry)
    context = ToolContext(user_id=UID, correlation_id="gold", deadline_s=30.0)
    memory = EpisodicMemory(InMemoryCache(), window=4, summarise_after=8,
                            summariser=_summariser_that_drops_figures)

    previous_agent = previous_user = previous_reply = None
    searched_turns: list[int] = []
    for index, message in enumerate(TURNS[:-1]):
        decision = await router.choose(
            message, candidates, previous=previous_agent, web_available=True,
            previous_user=previous_user if has_web_intent(message) else None,
        )
        can_search = decision.lead.web or any(h.agent.web for h in decision.helpers)
        if has_web_intent(message):
            assert can_search, f"turn {index}: {message!r} went to {decision.lead.id} with no way to search"

        evidence = None
        if can_search and has_web_intent(message):
            # Whoever searches (the lead, or the research helper handed the same referent) plans like this.
            task = decision.helpers[0].subtask if decision.helpers else message
            goal = planner.goal_from_message(follow_up_goal(task, previous_reply, previous_user))
            plan = await planner.plan(goal, available_tools=[{"name": "web_search", "description": "Search the web."}])
            outcome = await executor.execute(plan, context=context)
            results = outcome.summary_for_context()
            assert results, f"turn {index}: the search did not return"
            evidence = json.loads(results[0][1])["results"][0]["snippet"]
            searched_turns.append(index)

        reply = _assistant_text(message, evidence)
        await memory.append(SID, UID, user_message=message, assistant_message=reply)
        previous_agent, previous_user, previous_reply = decision.lead.id, message, reply

    assert searched_turns == [0, 1, 2, 4], "gold, 21k gram, 'search for its price', and the dollar rate each searched"
    assert any("الذهب" in q for q in searches[2:3]), "'search for its price' searched for the gold, not for 'its'"

    # The final turn: what the model would read.
    final = TURNS[-1]
    snapshot = await memory.history_snapshot(SID, UID)
    for cap in (0, 1200):
        assembled = ContextEngine(history_turns=8).assemble(ContextRequest(
            system_prompt="You are AURA.", user_message=final, history=snapshot.conversation,
            history_summary=snapshot.summary, context_window=8192, max_output_tokens=512,
            max_prompt_tokens=cap,
        ))
        prompt = "\n".join(m.content for m in assembled.conversation)
        assert OUNCE_USD in prompt, f"cap={cap}: the ounce price from turn 0 is gone"
        assert USD_EGP in prompt, f"cap={cap}: the dollar rate is gone"
        assert TURNS[0] in prompt, f"cap={cap}: the first message is gone"
        assert "prices.example" in prompt, f"cap={cap}: the source is gone"

    # A 400-token cap (the CPU-era default) cannot hold a prompt's fixed parts and this much memory
    # at once. What is asserted there is the contract, not the facts: the cap is respected, and the
    # prompt says that history was left out rather than silently pretending it was whole.
    tight = ContextEngine(history_turns=8).assemble(ContextRequest(
        system_prompt="You are AURA.", user_message=final, history=snapshot.conversation,
        history_summary=snapshot.summary, context_window=8192, max_output_tokens=512,
        max_prompt_tokens=400,
    ))
    assert tight.prompt_tokens <= 400
    tight_prompt = "\n".join(m.content for m in tight.conversation)
    assert TURNS[0] in tight_prompt, "the pinned first message leads the anchors, so it is the last to be cut"
    if OUNCE_USD not in tight_prompt:
        assert tight.omitted_messages or tight.snapshot["parts"]["summary"], "a cut summary is visible, not silent"

    # And the arithmetic the answer should reach, from the retrieved values, is the documented one.
    ounce, rate = float(OUNCE_USD.replace(",", "")), float(USD_EGP)
    gram_24k = ounce * rate / 31.1035
    assert round(gram_24k * 21 / 24) == 5_608  # 3685.10 USD/oz x 54.10 EGP/USD / 31.1035 g x 21/24
