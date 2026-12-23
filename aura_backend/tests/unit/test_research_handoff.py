"""A tool that found nothing is handed to the Research Agent -- once, and only for a public question.

The pre-answer assessment judges the evidence a turn starts with. A tool the planner then runs can
still come back empty; only the Research Agent searches the open web, so the question goes to it.
Real kernel turns, the real planner/executor/registry/``web_search`` over a mocked network; the
planner's model call and the assessor's verdict are scripted.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from aura_core.agents.registry import build_default_agent_registry
from aura_core.domain.identifiers import UserId
from aura_core.domain.planning import StepKind
from aura_core.kernel import TurnRequest
from aura_core.kernel.research_handoff import lacking_steps, result_is_empty
from aura_core.planning import PlanningEngine
from aura_core.planning.evidence import EvidenceDecision
from aura_core.tools import param, tool
from aura_core.tools.websearch import build_web_search_tool

BASE = "http://searxng.internal:8080"
USER = UserId("u-handoff")


# ============================================================ what "found nothing" means


class TestResultIsEmpty:
    @pytest.mark.parametrize("text", [
        "", "   ", "[]", "{}", '{"count": 0, "results": []}', '{"results": []}', '{"items": [], "rows": []}',
        "No results found.", "not found", "لا توجد نتائج", "0 results",
    ])
    def test_empty(self, text: str) -> None:
        assert result_is_empty(text) == (text.strip() != "{}"), text

    @pytest.mark.parametrize("text", [
        '{"results": [{"title": "a"}]}', '{"ok": true}', "Found 3 documents about leave.",
        "[1, 2]", "x" * 400, '{"count": 2}',
    ])
    def test_not_empty(self, text: str) -> None:
        assert not result_is_empty(text)

    def test_a_long_text_that_mentions_not_found_is_an_answer_not_an_absence(self) -> None:
        assert not result_is_empty("The page was not found on the old site, but the policy says " + "x" * 250)


class TestLackingSteps:
    @staticmethod
    def _outcome(*steps: Any, results: dict[str, str] | None = None) -> Any:
        return SimpleNamespace(plan=SimpleNamespace(steps=steps), results=results or {})

    @staticmethod
    def _step(sid: str, tool: str, status: str, error_kind: str | None = None, kind: str = "TOOL") -> Any:
        from aura_core.domain.planning import StepStatus

        return SimpleNamespace(
            id=SimpleNamespace(value=sid), kind=getattr(StepKind, kind), tool=tool, description=f"run {tool}",
            status=getattr(StepStatus, status), error_kind=error_kind,
        )

    def test_an_empty_read_is_listed(self) -> None:
        out = self._outcome(self._step("s1", "search_knowledge", "SUCCEEDED"), results={"s1": "[]"})
        assert lacking_steps(out, lambda t: False) == ["search_knowledge: run search_knowledge"]

    def test_not_found_is_listed_but_a_broken_tool_is_not(self) -> None:
        out = self._outcome(self._step("s1", "lookup", "FAILED", "not_found"), self._step("s2", "other", "FAILED", "timeout"))
        assert [s.split(":")[0] for s in lacking_steps(out, lambda t: False)] == ["lookup"]

    def test_a_write_a_web_step_and_a_non_tool_step_never_count(self) -> None:
        out = self._outcome(
            self._step("s1", "save_note", "SUCCEEDED"), self._step("s2", "web_search", "SUCCEEDED"),
            self._step("s3", "x", "SUCCEEDED", kind="RESPOND"),
            results={"s1": "", "s2": "[]", "s3": ""},
        )
        assert lacking_steps(out, lambda t: t == "save_note") == []

    def test_a_step_with_a_result_does_not_count(self) -> None:
        out = self._outcome(self._step("s1", "search_knowledge", "SUCCEEDED"), results={"s1": "three chunks"})
        assert lacking_steps(out, lambda t: False) == []


# ============================================================ real turns

_PLAN_WITH_LOOKUP = json.dumps({"steps": [
    {"id": "s1", "kind": "tool", "tool": "lookup_notes", "arguments": {"topic": "gold"}, "description": "look in the notes"},
    {"id": "s2", "kind": "respond", "description": "answer", "depends_on": ["s1"]},
]})
_RESPOND_ONLY = '{"steps": [{"id": "s1", "kind": "respond", "description": "answer"}]}'


class _PlannerModel:
    """Plans the lookup for the person's turn, and just responds for the research helper's own."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(self, request):  # noqa: ANN001
        self.calls += 1
        prompt = request.conversation.messages[-1].content
        body = _RESPOND_ONLY if "Search the web and report" in prompt else _PLAN_WITH_LOOKUP
        return SimpleNamespace(text=body, usage=None)


class _Assessor:
    def __init__(self, decision: EvidenceDecision) -> None:
        self.decision, self.calls = decision, []

    async def assess(self, message, evidence, *, today, tainted=False):  # noqa: ANN001
        self.calls.append(message)
        return self.decision


def _verdict(*, needs: bool = False, public: bool = True, query: str = "") -> EvidenceDecision:
    return EvidenceDecision(needs_research=needs, kind="freshness" if needs else "none", query=query,
                            public_answerable=public, source="model")


class _Rig:
    def __init__(self, container, lookup_result: str, search, assessor) -> None:
        self.requests: list[httpx.Request] = []
        self.lookups = 0
        self.container, self.assessor = container, assessor

        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return search(request)

        for t in build_web_search_tool(base_url=BASE, transport=httpx.MockTransport(handler)):
            container.tools.register(t, overwrite=True)
        rig = self

        @tool("lookup_notes", "Look up a topic in the notes.", param("topic", "string", "topic"))
        async def lookup_notes(topic: str) -> str:
            rig.lookups += 1
            return lookup_result

        container.tools.register(lookup_notes, overwrite=True)
        deps = container.kernel._deps
        deps.evidence_assessor = assessor
        self.planner = _PlannerModel()
        deps.planner = PlanningEngine(router=self.planner, prompts=container.prompts, metrics=container.metrics)


def _hits(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"results": [
        {"title": "Gold today", "url": "https://prices.example/1", "content": "Gold price today 3,850 EGP per gram",
         "engine": "duckduckgo"}]})


@pytest.fixture
def rig(container):
    def make(lookup_result: str = "[]", *, search=_hits, assessor: Any = None) -> _Rig:
        return _Rig(container, lookup_result, search, assessor or _Assessor(_verdict()))

    return make


async def _run(container, message: str, **kw: Any):
    await container.startup()
    kw.setdefault("agent", "orchestrator")
    kw.setdefault("plan_mode", "plan")  # this message would not reach the planner on its own
    return await container.kernel.run(TurnRequest(message=message, user_id=USER, **kw))


class TestAnEmptyToolIsHandedToResearch:
    async def test_the_research_agent_searches_once(self, container, rig) -> None:
        r = rig("[]")
        result = await _run(container, "tell me about gold mining in Egypt")
        assert r.lookups == 1, "the tool ran"
        assert len(r.requests) == 1, "and, finding nothing, the question went to research, which searched"
        assert "gold" in r.requests[0].url.params["q"].lower()
        assert len(r.assessor.calls) == 1, "no second assessment"
        assert result.text

    async def test_a_tool_that_found_something_hands_off_nothing(self, container, rig) -> None:
        r = rig('{"results": [{"title": "gold note"}]}')
        await _run(container, "tell me about gold mining in Egypt")
        assert r.lookups == 1 and r.requests == []

    async def test_a_private_question_never_reaches_the_web(self, container, rig) -> None:
        r = rig("[]", assessor=_Assessor(_verdict(public=False)))
        await _run(container, "tell me about gold mining in Egypt")
        assert r.lookups == 1 and r.requests == [], "the assessment judged it the person's own data"

    async def test_research_already_done_before_the_answer_is_not_repeated(self, container, rig) -> None:
        r = rig("[]", assessor=_Assessor(_verdict(needs=True, query="gold price egp")))
        await _run(container, "tell me about gold mining in Egypt")
        # The pre-answer research ran (one search); the empty tool does not add a second pass.
        assert len(r.requests) == 1

    async def test_a_turn_with_no_assessment_hands_off_nothing(self, container, rig) -> None:
        r = rig("[]")
        container.kernel._deps.evidence_assessor = None
        await _run(container, "tell me about gold mining in Egypt")
        assert r.lookups == 1 and r.requests == []

    async def test_a_failing_search_is_bounded_and_not_retried_by_another_handoff(self, container, rig) -> None:
        r = rig("[]", search=lambda req: httpx.Response(503))
        result = await _run(container, "tell me about gold mining in Egypt")
        assert 1 <= len(r.requests) <= 2 and result.text and len(r.assessor.calls) == 1

    async def test_the_metric_counts_the_handoff(self, container, rig) -> None:
        seen: list[str] = []

        class _Counter:
            def labels(self, **labels):
                seen.append(labels["status"])
                return SimpleNamespace(inc=lambda *a, **k: None)

        container.kernel._metrics.tool_research_handoffs_total = _Counter()
        rig("[]")
        await _run(container, "tell me about gold mining in Egypt")
        assert seen[0] == "started" and seen[-1] in {"done", "failed", "timeout"}


class TestTheStreamedPathDoesTheSame:
    async def test_helper_frames_appear_and_the_search_runs_once(self, container, rig) -> None:
        r = rig("[]")
        await container.startup()
        frames = [f async for f in container.kernel.stream(
            TurnRequest(message="tell me about gold mining in Egypt", user_id=USER, agent="orchestrator",
                        plan_mode="plan"))]
        helpers = [f for f in frames if f.get("type") == "step" and f.get("kind") == "agent"]
        assert [f["status"] for f in helpers] == ["running", "succeeded"]
        assert len(r.requests) == 1 and len(r.assessor.calls) == 1
        assert frames[-1]["type"] == "done"


class TestTheWebBelongsToTheResearchAgent:
    """The rule (owner, 2026-12-21): only the Research Agent searches the open web, with two named
    exceptions -- the Orchestrator (unrestricted) and the Engineer (its agent loop cannot delegate)."""

    WEB = {"web_search", "fetch_url", "research_topic"}
    EXEMPT = {"research_agent", "orchestrator", "engineer"}

    def test_no_other_persona_is_granted_a_web_tool(self) -> None:
        for spec in build_default_agent_registry():
            if spec.id in self.EXEMPT:
                continue
            assert spec.allowed_tools is not None, f"{spec.id} is unrestricted"
            assert not (set(spec.allowed_tools) & self.WEB), spec.id

    def test_the_exemptions_are_exactly_the_ones_named(self) -> None:
        holders = {
            spec.id for spec in build_default_agent_registry()
            if spec.allowed_tools is None or set(spec.allowed_tools) & self.WEB
        }
        assert holders == self.EXEMPT


class TestThePrivateQuestionStaysOffTheWebBeforeTheAnswerToo:
    async def test_insufficient_evidence_about_the_persons_own_data_is_not_searched(self, container, rig) -> None:
        from aura_core.planning.evidence import EvidenceAssessor

        class _Router:
            async def complete(self, request):  # noqa: ANN001
                return SimpleNamespace(text=json.dumps({
                    "freshness": False, "evidence_sufficient": False, "conversation_sufficient": False,
                    "public": False, "kind": "insufficient_evidence", "reason": "no such document",
                    "query": "company leave policy"}), usage=None)

        r = rig("[]", assessor=EvidenceAssessor(router=_Router(), prompts=container.prompts, timeout_s=5))
        await _run(container, "what is our company leave policy")
        assert r.requests == []


class TestTheResearchAgentKeepsLookingInFastMode:
    async def test_it_is_assessed_even_without_a_freshness_cue(self, container, rig) -> None:
        r = rig("[]", assessor=_Assessor(_verdict(needs=True, query="gold price egp")))
        await _run(container, "tell me about gold", agent="research_agent", plan_mode="fast")
        assert len(r.assessor.calls) == 1

    async def test_another_persona_in_fast_mode_without_a_cue_is_not(self, container, rig) -> None:
        r = rig("[]", assessor=_Assessor(_verdict(needs=True, query="gold price egp")))
        await _run(container, "tell me about gold", agent="orchestrator", plan_mode="fast")
        assert r.assessor.calls == []
