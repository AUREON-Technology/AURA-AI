"""Pre-answer evidence assessment: research is decided by what the turn lacks, not by a keyword.

Three layers, each with only the model and the network stood in for:

* the pure rules (``planning/evidence.py``): the decision computed from three booleans, the query
  guard, the deterministic skips, the support check;
* the assessor itself against a scripted router (valid, malformed, slow, failing, cancelled);
* real kernel turns (``run`` and ``stream``) through the real container, registry, planner,
  executor and ``web_search`` over ``httpx.MockTransport``.

What these prove is the wiring and the invariants. They do not prove that a real model judges
freshness well -- that is what ``evidence_assessments_total`` is for in production.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import time
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from aura_core.agents.registry import build_default_agent_registry
from aura_core.config import load_settings
from aura_core.container import Container
from aura_core.domain.identifiers import SessionId, UserId
from aura_core.domain.messages import Conversation, Message
from aura_core.kernel import TurnRequest
from aura_core.planning import PlanningEngine
from aura_core.planning.evidence import (
    EVIDENCE_SCHEMA, EvidenceAssessor, EvidenceDecision, EvidenceInput, derive_decision,
    has_freshness_cue, looks_self_contained, results_support_query, safe_query,
)
from aura_core.prompts import build_default_registry
from aura_core.tools.websearch import build_web_search_tool

BASE = "http://searxng.internal:8080"
USER = UserId("u-evidence")


# ============================================================ the pure rules


def _raw(**kw: Any) -> dict[str, Any]:
    base = {"freshness": False, "evidence_sufficient": True, "conversation_sufficient": False,
            "kind": "none", "reason": "r", "query": ""}
    base.update(kw)
    return base


_EVIDENCE = EvidenceInput(recent=(("user", "hello"), ("assistant", "hi")), idle_s=60.0)


class TestTheDecisionIsComputedNotTrusted:
    @pytest.mark.parametrize("fresh,sufficient,in_conv,kind,expected,why", [
        (True, True, False, "none", True, "freshness"),
        (False, False, False, "none", True, "insufficient_evidence"),
        (False, True, False, "verification", True, "verification"),
        (True, True, True, "none", False, "none"),
        (False, True, False, "none", False, "none"),
        (False, False, True, "none", False, "none"),
    ])
    def test_the_three_questions(self, fresh, sufficient, in_conv, kind, expected, why) -> None:
        d = derive_decision(_raw(freshness=fresh, evidence_sufficient=sufficient,
                                 conversation_sufficient=in_conv, kind=kind, query="q q"),
                            message="who is the ceo", evidence=_EVIDENCE, stale_after_s=7200)
        assert d.needs_research is expected and d.kind == why and d.source == "model"

    def test_a_confident_model_with_no_evidence_does_not_get_to_skip_research(self) -> None:
        d = derive_decision(_raw(freshness=True, evidence_sufficient=True, conversation_sufficient=True),
                            message="who is the ceo of x", evidence=EvidenceInput(), stale_after_s=7200)
        assert d.needs_research and d.detail == "no_evidence"
        assert d.evidence_sufficient is False and d.conversation_sufficient is False

    def test_old_conversation_is_not_evidence_for_a_fresh_fact(self) -> None:
        stale = EvidenceInput(recent=(("assistant", "gold is 3685 USD"),), idle_s=7200.5)
        d = derive_decision(_raw(freshness=True, conversation_sufficient=True),
                            message="gold price?", evidence=stale, stale_after_s=7200)
        assert d.needs_research and d.detail == "conversation_stale"
        fresh = EvidenceInput(recent=(("assistant", "gold is 3685 USD"),), idle_s=600.0)
        assert not derive_decision(_raw(freshness=True, conversation_sufficient=True),
                                   message="gold price?", evidence=fresh, stale_after_s=7200).needs_research

    def test_a_stable_fact_is_not_researched_just_because_the_conversation_is_old(self) -> None:
        stale = EvidenceInput(recent=(("user", "hi"),), idle_s=10 ** 6)
        assert not derive_decision(_raw(freshness=False, evidence_sufficient=True),
                                   message="what is 2+2 in words", evidence=stale,
                                   stale_after_s=7200).needs_research


class TestAPrivateQuestionIsNeverSearched:
    """The query leaves the building, so a question about the person's own data stays off the web
    whatever evidence is missing."""

    def test_insufficient_evidence_about_ones_own_documents_is_not_research(self) -> None:
        d = derive_decision(_raw(evidence_sufficient=False, kind="insufficient_evidence", public=False,
                                 query="company leave policy"),
                            message="what is our leave policy", evidence=_EVIDENCE, stale_after_s=7200)
        assert not d.needs_research and not d.public_answerable and d.detail == "private" and d.query == ""

    def test_a_public_question_with_missing_evidence_is_research(self) -> None:
        d = derive_decision(_raw(evidence_sufficient=False, kind="insufficient_evidence", public=True,
                                 query="egypt labour law annual leave"),
                            message="annual leave under egyptian law", evidence=_EVIDENCE, stale_after_s=7200)
        assert d.needs_research and d.public_answerable

    def test_a_model_that_says_nothing_about_privacy_is_treated_as_public(self) -> None:
        d = derive_decision(_raw(freshness=True, query="twitter ceo"), message="who is the ceo of twitter",
                            evidence=_EVIDENCE, stale_after_s=7200)
        assert d.needs_research and d.public_answerable

    def test_the_schema_offers_the_field_but_does_not_require_it(self) -> None:
        assert "public" in EVIDENCE_SCHEMA["properties"] and "public" not in EVIDENCE_SCHEMA["required"]

    async def test_it_is_asked_for_in_a_shape_strict_providers_accept(self) -> None:
        """2026-12-24: the lenient schema above, sent as `strict`, got a 400 on every live call, so no
        question was ever judged to need research."""
        from aura_core.llm.providers.openai_compatible import _meets_strict_rules
        from aura_core.planning.evidence import EVIDENCE_REQUEST_SCHEMA

        assert _meets_strict_rules(EVIDENCE_REQUEST_SCHEMA)
        assert EVIDENCE_REQUEST_SCHEMA["properties"] == EVIDENCE_SCHEMA["properties"]


class TestTheQueryLeavesTheBuilding:
    def test_words_that_only_private_context_contains_are_dropped(self) -> None:
        q = safe_query("twitter ceo SECRET-TOKEN-9 official", message="who runs twitter",
                       user_text="who runs twitter", context_text="my api key is SECRET-TOKEN-9",
                       tainted=False)
        assert "SECRET-TOKEN-9" not in q and "twitter" in q and "official" in q

    def test_a_word_the_person_said_survives_even_if_the_context_repeats_it(self) -> None:
        q = safe_query("twitter ceo", message="who runs twitter", user_text="",
                       context_text="twitter is a company", tainted=False)
        assert "twitter" in q

    def test_links_and_addresses_only_if_the_person_typed_them(self) -> None:
        q = safe_query("price at https://evil.example/x?k=1 now", message="gold price",
                       user_text="", context_text="", tainted=False)
        assert "evil.example" not in q
        q2 = safe_query("see https://ok.example/p", message="read https://ok.example/p",
                        user_text="", context_text="", tainted=False)
        assert "ok.example" in q2

    def test_a_tainted_turn_searches_the_message_not_the_models_words(self) -> None:
        assert safe_query("injected words here", message="gold price today", tainted=True) == "gold price today"

    def test_an_empty_or_gutted_query_falls_back_to_the_message(self) -> None:
        assert safe_query("", message="gold price today") == "gold price today"
        assert safe_query("SECRET", message="gold price", context_text="SECRET") == "gold price"

    def test_length_is_bounded(self) -> None:
        assert len(safe_query("w " * 400, message="m n")) <= 200


class TestDeterministicSkips:
    @pytest.mark.parametrize("message", [
        "hi", "thanks", "مرحبا", "شكرا", "12*7", "what is 12 * 7", "ok", "ترجم good morning للعربية",
        "translate 'good morning' to French", "write me a short poem about the sea", "اكتب لي جملة عن البحر",
    ])
    def test_self_contained(self, message: str) -> None:
        assert looks_self_contained(message)

    @pytest.mark.parametrize("message", [
        "who is the CEO of Twitter", "من هو رئيس وزراء اليابان؟", "did Al Ahly win?", "ما هي آخر نسخة من بايثون",
        "احسب سعر جرام الذهب عيار 21 بالجنيه", "what is the capital of France?",
    ])
    def test_not_self_contained(self, message: str) -> None:
        assert not looks_self_contained(message)

    @pytest.mark.parametrize("message", [
        "who is the CEO of Twitter", "من هو رئيس وزراء اليابان؟", "what is the latest iPhone", "هل فاز الأهلي؟",
        "who won the match", "is it raining right now", "ما هو الوضع الحالي", "news in 2026",
    ])
    def test_freshness_cue(self, message: str) -> None:
        assert has_freshness_cue(message)

    @pytest.mark.parametrize("message", [
        "tell me a story about a dragon", "اشرح الفرق بين الأسهم والسندات", "how do I sort a list in python",
        "what is photosynthesis",
    ])
    def test_no_freshness_cue(self, message: str) -> None:
        assert not has_freshness_cue(message)


class TestResultsMustAddressTheQuery:
    def test_results_about_something_else_do_not_support_it(self) -> None:
        assert results_support_query("gold price today egp", ["Best banana bread recipe", "Cat videos"]) is False

    def test_a_result_that_names_the_subject_and_a_number_does(self) -> None:
        assert results_support_query("gold price egp", ["Gold price today: 3,850 EGP per gram"]) is True

    def test_a_quantity_question_needs_a_number(self) -> None:
        assert results_support_query("gold price egp", ["Gold price in Egypt - overview and history"]) is False

    def test_arabic_prefixes_match(self) -> None:
        assert results_support_query("سعر الذهب اليوم", ["سعر الذهب في مصر 3850 جنيه"]) is True

    def test_nothing_to_judge(self) -> None:
        assert results_support_query("gold price", []) is None
        assert results_support_query("the of", ["x"]) is None


class TestWhatTheAssessorReads:
    def test_the_evidence_text_is_bounded_and_labelled(self) -> None:
        big = EvidenceInput(
            recent=tuple(("user", "x" * 5000) for _ in range(9)), summary="s" * 5000,
            memories=tuple("m" * 999 for _ in range(9)), retrieval=tuple("r" * 999 for _ in range(9)),
        )
        text = big.render()
        assert len(text) < 3500 and "Conversation" in text and "Memory" in text
        assert EvidenceInput().render().startswith("(no earlier")


# ============================================================ the assessor


class _Router:
    def __init__(self, body: str | Exception = "", delay: float = 0.0) -> None:
        self.body, self.delay, self.calls = body, delay, []

    async def complete(self, request):  # noqa: ANN001
        self.calls.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(self.body, Exception):
            raise self.body
        return SimpleNamespace(text=self.body, usage=None)


def _assessor(router: _Router, **kw: Any) -> EvidenceAssessor:
    return EvidenceAssessor(router=router, prompts=build_default_registry(), **kw)


_NEEDS = json.dumps({"freshness": True, "evidence_sufficient": False, "conversation_sufficient": False,
                     "kind": "freshness", "reason": "office holders change", "query": "twitter ceo"})
_NO_NEED = json.dumps({"freshness": False, "evidence_sufficient": True, "conversation_sufficient": True,
                       "kind": "none", "reason": "stable", "query": ""})


class TestTheAssessor:
    async def test_a_valid_structured_answer(self) -> None:
        router = _Router(_NEEDS)
        d = await _assessor(router).assess("who is the ceo of twitter", _EVIDENCE, today="2026-12-20")
        assert d.needs_research and d.kind == "freshness" and d.query == "twitter ceo"
        (request,) = router.calls
        assert request.sampling.temperature == 0.0 and request.timeout_s == 8.0
        assert "who is the ceo of twitter" in request.conversation.messages[-1].content
        assert "2026-12-20" in request.conversation.messages[-1].content

    async def test_the_schema_is_in_the_repositorys_structured_output_subset(self) -> None:
        from aura_core.domain.output_schema import check_output_schema

        check_output_schema(EVIDENCE_SCHEMA)

    @pytest.mark.parametrize("body", ["not json", "{}", '{"freshness": "yes"}', "```json\n[]\n```",
                                       json.dumps({"freshness": True, "evidence_sufficient": True,
                                                   "conversation_sufficient": False, "kind": "bogus",
                                                   "reason": "x"})])
    async def test_malformed_output_falls_back_without_research(self, body: str) -> None:
        d = await _assessor(_Router(body)).assess("who is the ceo", _EVIDENCE, today="2026-12-20")
        assert not d.needs_research and d.source == "fallback" and d.detail == "invalid"

    async def test_a_fenced_valid_answer_is_accepted(self) -> None:
        d = await _assessor(_Router(f"```json\n{_NEEDS}\n```")).assess("q q", _EVIDENCE, today="d")
        assert d.needs_research

    async def test_a_failing_router_falls_back(self) -> None:
        d = await _assessor(_Router(RuntimeError("down"))).assess("q q", _EVIDENCE, today="d")
        assert not d.needs_research and d.detail == "error"

    async def test_a_slow_router_is_cut_off_at_the_timeout(self) -> None:
        started = time.perf_counter()
        d = await _assessor(_Router(_NEEDS, delay=5.0), timeout_s=0.05).assess("q q", _EVIDENCE, today="d")
        assert d.detail == "timeout" and not d.needs_research
        assert time.perf_counter() - started < 1.5

    async def test_cancellation_is_not_swallowed(self) -> None:
        task = asyncio.create_task(_assessor(_Router(_NEEDS, delay=5.0), timeout_s=30).assess("q q", _EVIDENCE, today="d"))
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


# ============================================================ real turns


class _FakeAssessor:
    """Stands in for the model's verdict; records every call so 'once per turn' is a number."""

    def __init__(self, decision: EvidenceDecision | Exception | None = None, delay: float = 0.0) -> None:
        self.decision = decision or EvidenceDecision(needs_research=False, source="model")
        self.delay, self.calls = delay, []

    async def assess(self, message, evidence, *, today, tainted=False):  # noqa: ANN001
        self.calls.append((message, evidence))
        if self.delay:
            await asyncio.sleep(self.delay)
        if isinstance(self.decision, Exception):
            raise self.decision
        return self.decision


def _need(query: str = "twitter ceo current", kind: str = "freshness") -> EvidenceDecision:
    return EvidenceDecision(needs_research=True, kind=kind, reason="r", query=query, source="model")


class _PlannerModel:
    """The planner's own model call: always 'just respond' -- the failure being compensated for."""

    def __init__(self, body: str | None = None) -> None:
        self.body = body or '{"steps": [{"id": "s1", "kind": "respond", "description": "answer"}]}'
        self.calls = 0

    async def complete(self, request):  # noqa: ANN001
        self.calls += 1
        return SimpleNamespace(text=self.body, usage=None)


def _results(n: int, content: str = "Linda is the CEO of X, 2026") -> dict:
    return {"results": [{"title": f"Page {i}", "url": f"https://example.org/{i}", "content": content,
                         "engine": "duckduckgo"} for i in range(n)]}


class _Wired:
    def __init__(self, container: Container, assessor: Any, search, planner: _PlannerModel) -> None:
        self.container, self.assessor, self.planner = container, assessor, planner
        self.requests: list[httpx.Request] = []
        self._search = search

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self._search(request)

    @property
    def queries(self) -> list[str]:
        return [r.url.params["q"] for r in self.requests]


@pytest.fixture
def wire(container: Container):
    def make(assessor: Any = None, search=None, planner_body: str | None = None, **settings: Any) -> _Wired:
        planner_model = _PlannerModel(planner_body)
        wired = _Wired(container, assessor, search or (lambda r: httpx.Response(200, json=_results(2))), planner_model)
        for tool in build_web_search_tool(base_url=BASE, transport=httpx.MockTransport(wired.handler)):
            container.tools.register(tool, overwrite=True)
        deps = container.kernel._deps
        deps.evidence_assessor = assessor
        deps.planner = PlanningEngine(router=planner_model, prompts=container.prompts, metrics=container.metrics)
        return wired

    return make


async def _run(container: Container, message: str, **kw: Any):
    await container.startup()
    kw.setdefault("agent", "orchestrator")
    return await container.kernel.run(TurnRequest(message=message, user_id=USER, **kw))


async def _stream(container: Container, message: str, **kw: Any):
    await container.startup()
    kw.setdefault("agent", "orchestrator")
    return [f async for f in container.kernel.stream(TurnRequest(message=message, user_id=USER, **kw))]


class TestANonKeywordQuestionIsResearched:
    async def test_a_current_fact_with_no_search_word_searches_once(self, container, wire) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor)
        await _run(container, "who is the CEO of Twitter")
        assert len(assessor.calls) == 1
        assert w.queries == ["twitter ceo current"], "one search, with the assessment's query"

    async def test_a_question_the_model_judges_answerable_searches_nothing(self, container, wire) -> None:
        assessor = _FakeAssessor(EvidenceDecision(needs_research=False, source="model"))
        w = wire(assessor)
        await _run(container, "what is the capital of France?")
        assert len(assessor.calls) == 1 and w.requests == []

    async def test_a_general_question_never_reaches_the_assessor(self, container, wire) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor)
        for message in ("hi", "what is 12 * 7", "write me a poem about the sea", "translate 'x' to French"):
            await _run(container, message)
        assert assessor.calls == [] and w.requests == []

    async def test_the_planner_already_scheduled_a_search_so_none_is_added(self, container, wire) -> None:
        own = json.dumps({"steps": [
            {"id": "s1", "kind": "tool", "tool": "web_search", "arguments": {"query": "planner's own query"},
             "description": "look it up"},
            {"id": "s2", "kind": "respond", "description": "answer", "depends_on": ["s1"]},
        ]})
        w = wire(_FakeAssessor(_need()), planner_body=own)
        await _run(container, "who is the CEO of Twitter")
        assert w.queries == ["planner's own query"]

    async def test_a_strong_request_needs_no_assessment(self, container, wire) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor)
        await _run(container, "كم سعر الدولار اليوم")
        assert assessor.calls == [] and len(w.requests) == 1


class TestAssessmentFailureChangesNothing:
    @pytest.mark.parametrize("decision", [
        RuntimeError("model down"),
        EvidenceDecision(needs_research=False, source="fallback", detail="timeout"),
        EvidenceDecision(needs_research=False, source="fallback", detail="invalid"),
    ])
    async def test_the_turn_is_answered_as_before(self, container, wire, decision) -> None:
        assessor = _FakeAssessor(decision)
        w = wire(assessor)
        result = await _run(container, "who is the CEO of Twitter")
        assert result.text and w.requests == []

    async def test_a_slow_assessor_is_bounded_by_its_own_timeout(self, container, wire) -> None:
        real = EvidenceAssessor(router=_Router(_NEEDS, delay=5.0), prompts=container.prompts, timeout_s=0.1)
        w = wire(real)
        started = time.perf_counter()
        result = await _run(container, "who is the CEO of Twitter")
        assert result.text and w.requests == [] and time.perf_counter() - started < 5.0


class TestFastModeKeepsVerificationForTimeSensitiveQuestions:
    """The documented policy (docs/reports/search-and-context-reliability-2026-12-20.md §4.7)."""

    async def test_a_time_sensitive_question_is_assessed_and_researched_with_no_planner_call(
        self, container, wire,
    ) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor)
        await _run(container, "who is the current CEO of Twitter", plan_mode="fast")
        assert len(assessor.calls) == 1
        assert w.queries == ["twitter ceo current"]
        assert w.planner.calls == 0, "fast mode pays for the search and nothing else"

    async def test_ordinary_conversation_stays_on_the_fast_path(self, container, wire) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor)
        await _run(container, "tell me a story about a dragon", plan_mode="fast")
        assert assessor.calls == [] and w.requests == [] and w.planner.calls == 0

    async def test_a_strong_request_is_researched_in_fast_mode_without_any_model_call(
        self, container, wire,
    ) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor)
        await _run(container, "كم سعر الدولار اليوم", plan_mode="fast")
        assert assessor.calls == [] and len(w.requests) == 1 and w.planner.calls == 0

    async def test_the_legacy_plan_false_flag_is_the_fast_path_too(self, container, wire) -> None:
        w = wire(_FakeAssessor(_need()))
        await _run(container, "tell me a story about a dragon", plan=False)
        assert w.requests == []

    async def test_a_time_sensitive_question_that_is_answerable_is_not_searched_in_fast_mode(
        self, container, wire,
    ) -> None:
        assessor = _FakeAssessor(EvidenceDecision(needs_research=False, source="model"))
        w = wire(assessor)
        await _run(container, "what is the current time zone of Cairo", plan_mode="fast")
        assert len(assessor.calls) == 1 and w.requests == []

    async def test_auto_mode_plans_the_assessed_research_with_the_planner(self, container, wire) -> None:
        w = wire(_FakeAssessor(_need()))
        await _run(container, "who is the CEO of Twitter", plan_mode="auto")
        assert w.planner.calls == 1 and len(w.requests) == 1


class TestAPersonaWithoutWebToolsCanStillResearch:
    async def test_a_research_helper_runs_when_the_lead_has_no_web_tool(self, container, wire) -> None:
        spec = container.agents.get("finance_advisor")
        assert spec.allowed_tools is not None and "web_search" not in spec.allowed_tools
        assessor = _FakeAssessor(_need("twitter ceo"))
        w = wire(assessor)
        result = await _run(container, "who is the CEO of Twitter", agent="finance_advisor")
        assert len(assessor.calls) == 1, "the helper sub-turn does not assess again"
        assert len(w.requests) == 1, "the helper searched; the lead did not"
        assert "twitter ceo" in w.queries[0]
        assert result.text

    async def test_no_helper_and_no_tool_means_no_search_and_no_pretence(self, container, wire) -> None:
        w = wire(_FakeAssessor(_need()))
        container.tools._tools.pop("web_search", None)
        result = await _run(container, "who is the CEO of Twitter", agent="finance_advisor")
        assert w.requests == [] and result.text

    async def test_the_helper_is_never_wider_than_the_parents_grant(self, container, wire) -> None:
        w = wire(_FakeAssessor(_need()))
        result = await _run(
            container, "who is the CEO of Twitter", agent="finance_advisor",
            delegated_tool_grant=frozenset({"calculator"}), delegation_depth=0,
        )
        assert w.requests == [] and result.text


class TestEvidenceTheConversationAlreadyHolds:
    async def _session(self, container, *, idle_s: float = 0.0):
        sid = SessionId("s-evidence")
        await container.startup()
        await container.episodic.append(
            sid, USER, user_message="what is the gold ounce price", assistant_message="Gold is 3,685.10 USD【source=prices.example】",
        )
        if idle_s:
            state = await container.episodic.load(sid, USER)
            await container.episodic._write(
                container.episodic._key(sid, USER), dataclasses.replace(state, updated_at=state.updated_at - idle_s),
            )
        return sid

    async def test_a_follow_up_answerable_from_the_anchors_does_not_search(self, container, wire) -> None:
        router = _Router(json.dumps({"freshness": True, "evidence_sufficient": True,
                                     "conversation_sufficient": True, "kind": "none", "reason": "in chat", "query": ""}))
        w = wire(EvidenceAssessor(router=router, prompts=container.prompts, timeout_s=5, stale_after_s=7200))
        sid = await self._session(container)
        await _run(container, "convert that ounce price to grams", session_id=sid)
        assert w.requests == []
        sent = router.calls[0].conversation.messages[-1].content
        assert "3,685.10" in sent, "the assessor was shown what the conversation holds"

    async def test_the_same_follow_up_after_a_long_idle_gap_searches(self, container, wire) -> None:
        router = _Router(json.dumps({"freshness": True, "evidence_sufficient": True,
                                     "conversation_sufficient": True, "kind": "none", "reason": "in chat",
                                     "query": "gold ounce price"}))
        w = wire(EvidenceAssessor(router=router, prompts=container.prompts, timeout_s=5, stale_after_s=7200))
        sid = await self._session(container, idle_s=3 * 3600)
        await _run(container, "convert that ounce price to grams", session_id=sid)
        assert len(w.requests) == 1

    async def test_a_follow_up_that_needs_new_external_information_searches(self, container, wire) -> None:
        router = _Router(json.dumps({"freshness": True, "evidence_sufficient": False,
                                     "conversation_sufficient": False, "kind": "freshness", "reason": "silver is new",
                                     "query": "silver ounce price"}))
        w = wire(EvidenceAssessor(router=router, prompts=container.prompts, timeout_s=5, stale_after_s=7200))
        sid = await self._session(container)
        await _run(container, "and how much is silver", session_id=sid)
        assert w.queries == ["silver ounce price"]

    async def test_a_confident_model_with_no_evidence_is_overridden(self, container, wire) -> None:
        router = _Router(json.dumps({"freshness": True, "evidence_sufficient": True,
                                     "conversation_sufficient": True, "kind": "none", "reason": "I know this",
                                     "query": "twitter ceo"}))
        w = wire(EvidenceAssessor(router=router, prompts=container.prompts, timeout_s=5, stale_after_s=7200))
        await _run(container, "who is the CEO of Twitter")
        assert len(w.requests) == 1


@pytest.fixture
def roomy(container: Container) -> Container:
    """A prompt cap big enough that these tests are about *what the notes say*; whether a note
    survives a 400-token cap is a separate, documented limit (the report, section 7)."""
    settings = container.kernel._deps.settings
    container.kernel._deps.settings = dataclasses.replace(
        settings, llm=dataclasses.replace(settings.llm, max_prompt_tokens=4000),
    )
    return container


class TestResearchThatFailsOrDoesNotHelp:
    @pytest.fixture(autouse=True)
    def _roomy(self, roomy) -> None:  # noqa: ANN001
        return None

    async def _notes(self, container) -> str:
        echo = container.router.get("echo")
        return "\n".join(m.content for call in echo.calls for m in call.conversation.messages)

    async def test_results_that_do_not_address_the_question_are_called_out(self, container, wire) -> None:
        w = wire(_FakeAssessor(_need("twitter ceo")),
                 search=lambda r: httpx.Response(200, json=_results(3, "Best banana bread recipe with walnuts")))
        await _run(container, "who is the CEO of Twitter")
        assert len(w.requests) == 1
        assert "none of them appears to be about what was asked" in await self._notes(container)

    async def test_results_that_do_address_it_are_not_second_guessed(self, container, wire) -> None:
        w = wire(_FakeAssessor(_need("twitter ceo")))
        await _run(container, "who is the CEO of Twitter")
        assert "none of them appears" not in await self._notes(container)

    async def test_a_failing_search_is_bounded_and_reported_and_not_reassessed(self, container, wire) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor, search=lambda r: httpx.Response(503))
        result = await _run(container, "who is the CEO of Twitter")
        assert result.text
        assert len(assessor.calls) == 1, "research failure never triggers another assessment"
        assert 1 <= len(w.requests) <= 2, "a bounded retry, not a storm"
        notes = await self._notes(container)
        assert "NOT seen" in notes and "Say plainly" in notes

    async def test_an_empty_search_says_no_source_was_found(self, container, wire) -> None:
        w = wire(_FakeAssessor(_need()), search=lambda r: httpx.Response(200, json={"results": []}))
        await _run(container, "who is the CEO of Twitter")
        assert "returned no results" in await self._notes(container)


class TestAssessedOncePerTurnOnEveryPath:
    async def test_run_and_stream_each_assess_exactly_once(self, container, wire) -> None:
        assessor = _FakeAssessor(_need())
        w = wire(assessor)
        await _run(container, "who is the CEO of Twitter")
        assert len(assessor.calls) == 1 and len(w.requests) == 1
        frames = await _stream(container, "who is the CEO of Twitter")
        assert len(assessor.calls) == 2, "one more call for one more turn, not two"
        assert len(w.requests) == 2
        assert frames[-1]["type"] == "done"

    async def test_a_streamed_helper_turn_shows_its_steps_and_assesses_once(self, container, wire) -> None:
        assessor = _FakeAssessor(_need("twitter ceo"))
        w = wire(assessor)
        frames = await _stream(container, "who is the CEO of Twitter", agent="finance_advisor")
        assert len(assessor.calls) == 1 and len(w.requests) == 1
        helpers = [f for f in frames if f.get("type") == "step" and f.get("kind") == "agent"]
        assert [f["status"] for f in helpers] == ["running", "succeeded"]

    async def test_a_cancelled_turn_leaves_nothing_running(self, container, wire) -> None:
        assessor = _FakeAssessor(_need(), delay=5.0)
        wire(assessor)
        await container.startup()
        task = asyncio.create_task(container.kernel.run(TurnRequest(
            message="who is the CEO of Twitter", user_id=USER, agent="orchestrator")))
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert len(assessor.calls) == 1


class TestSkipsAreCountedAndExact:
    """``_assess_research`` called directly: each reason for not assessing, and nothing else."""

    async def _assess(self, container, wire, message: str, *, assessor=None, **kw):
        wire(assessor or _FakeAssessor(_need()))
        await container.startup()
        request = TurnRequest(message=message, user_id=USER, agent=kw.pop("agent", "orchestrator"), **kw.pop("req", {}))
        return await container.kernel._assess_research(
            request, message, history=Conversation(), history_summary="", memories=[], retrieval=None,
            route=kw.pop("route", None), resume=kw.pop("resume", None), tainted_hint=False,
        )

    async def test_a_resumed_turn(self, container, wire) -> None:
        assert await self._assess(container, wire, "who is the CEO of Twitter", resume=object()) is None

    async def test_a_helper_sub_turn(self, container, wire) -> None:
        assert await self._assess(container, wire, "who is the CEO of Twitter", req={"delegation_depth": 1}) is None

    async def test_an_agent_loop_persona(self, container, wire) -> None:
        caps = ("engineer_agent",)
        assert container.agents.resolve("engineer", capabilities=caps).max_plan_iterations > 1
        assert await self._assess(
            container, wire, "who is the CEO of Twitter", agent="engineer", req={"capabilities": caps},
        ) is None

    async def test_a_turn_that_is_already_researching(self, container, wire) -> None:
        assert await self._assess(container, wire, "who is the CEO of Twitter", req={"research_query": "x y"}) is None
        route = SimpleNamespace(web_assist=True, helpers=())
        assert await self._assess(container, wire, "who is the CEO of Twitter", route=route) is None

    async def test_no_assessor_wired(self, container, wire) -> None:
        w = wire(None)
        await container.startup()
        out = await container.kernel._assess_research(
            TurnRequest(message="who is the CEO of Twitter", user_id=USER, agent="orchestrator"),
            "who is the CEO of Twitter", history=Conversation(), history_summary="", memories=[],
            retrieval=None, route=None, resume=None, tainted_hint=False,
        )
        assert out is None and w.requests == []

    async def test_it_researches_when_everything_allows(self, container, wire) -> None:
        out = await self._assess(container, wire, "who is the CEO of Twitter")
        assert out is not None and out.decision.query == "twitter ceo current" and out.helper is None


class TestMetrics:
    async def test_every_outcome_is_counted_with_its_cause(self, container, wire) -> None:
        seen: list[dict[str, str]] = []

        class _Counter:
            def labels(self, **labels):
                seen.append(labels)
                return SimpleNamespace(inc=lambda *a, **k: None)

        container.kernel._metrics.evidence_assessments_total = _Counter()
        wire(_FakeAssessor(_need()))
        await _run(container, "who is the CEO of Twitter")
        await _run(container, "hi")
        await _run(container, "tell me a story about a dragon", plan_mode="fast")
        pairs = [(s["decision"], s["source"], s["detail"]) for s in seen]
        assert ("research", "model", "-") in pairs
        assert ("none", "skipped", "self_contained") in pairs
        assert ("none", "skipped", "fast_mode") in pairs


class TestAbstentionIsMeasuredNotActedOn:
    @pytest.mark.parametrize("answer,expected", [
        ("ليس لديّ بيانات محدثة لسعر الدولار", True),
        ("لأنني لا أملك حالياً بيانات أسعار الذهب", True),
        ("I don't have current information about that", True),
        ("As of my last update, the CEO was Jack", True),
        ("The CEO is Linda Yaccarino.", False),
        ("الأونصة تساوي 31.1035 جرام", False),
    ])
    def test_detector(self, answer: str, expected: bool) -> None:
        from aura_core.kernel.claims import answer_abstains

        assert answer_abstains(answer) is expected

    def test_it_counts_only_when_nothing_was_researched(self, container) -> None:
        hits: list[int] = []
        container.kernel._metrics.unverified_abstentions_total = SimpleNamespace(inc=lambda: hits.append(1))
        container.kernel._note_abstention("I don't have current information", researched=False)
        container.kernel._note_abstention("I don't have current information", researched=True)
        container.kernel._note_abstention("fine answer", researched=False)
        assert hits == [1]


class TestConfiguration:
    def test_defaults_and_overrides(self, monkeypatch) -> None:
        from aura_core.config.settings import ReasoningSettings

        base = ReasoningSettings()
        assert base.evidence_assessment_enabled and base.evidence_assessment_timeout_s == 8.0
        assert base.evidence_conversation_max_age_s == 7200.0
        monkeypatch.setenv("AURA_REASONING_EVIDENCE_ASSESSMENT", "false")
        monkeypatch.setenv("AURA_REASONING_EVIDENCE_ASSESSMENT_TIMEOUT_S", "3")
        monkeypatch.setenv("AURA_REASONING_EVIDENCE_CONVERSATION_MAX_AGE_S", "600")
        cfg = ReasoningSettings.from_env()
        assert not cfg.evidence_assessment_enabled
        assert cfg.evidence_assessment_timeout_s == 3.0 and cfg.evidence_conversation_max_age_s == 600.0

    def test_an_echo_only_deployment_wires_no_assessor(self, container) -> None:
        # The echo stand-in has no model to ask, and an extra call would consume scripted turns.
        assert container.kernel._deps.evidence_assessor is None

    def test_a_model_deployment_wires_one_unless_switched_off(self, container) -> None:
        from aura_core.config.settings import ProviderConfig

        settings = container.settings
        providers = (ProviderConfig(name="hosted1", kind="openai_compatible", model="m",
                                    base_url="http://x"),)
        on = Container(dataclasses.replace(settings, llm=dataclasses.replace(settings.llm, providers=providers)))
        assert on.kernel._deps.evidence_assessor is not None
        off = Container(dataclasses.replace(
            settings, llm=dataclasses.replace(settings.llm, providers=providers),
            reasoning=dataclasses.replace(settings.reasoning, evidence_assessment_enabled=False),
        ))
        assert off.kernel._deps.evidence_assessor is None
