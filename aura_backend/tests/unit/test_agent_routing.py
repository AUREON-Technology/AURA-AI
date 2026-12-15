"""Automatic agent routing and team turns (ADR-079): the router, the candidates, a helper's
sub-turn, and an ``agent="auto"`` turn over HTTP."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from aura_core.agents.registry import build_default_agent_registry
from aura_core.agents.routing import (
    AgentRouter,
    RouteCandidate,
    RouteHelper,
    parse_answer,
    route_candidates,
)
from aura_core.api import Principal, build_app
from aura_core.domain.custom_agents import CustomAgent, custom_spec_id, new_custom_agent_id
from aura_core.domain.errors import AuthenticationError
from aura_core.domain.identifiers import CorrelationId, UserId
from aura_core.kernel.kernel import TurnRequest
from aura_core.kernel.team import helper_entry, helper_request

ALICE = UserId("alice")
NOW = datetime(2026, 12, 14, tzinfo=timezone.utc)
REGISTRY = build_default_agent_registry()


def _custom(name: str, description: str, base: str = "finance_advisor", owner: UserId = ALICE) -> CustomAgent:
    return CustomAgent(id=new_custom_agent_id(), owner_id=owner, name=name, base_agent_id=base,
                       created_at=NOW, updated_at=NOW, description=description)


class _Router:
    """Answers each completion with the next scripted text (or raises / sleeps)."""

    def __init__(self, *answers: object, delay: float = 0.0) -> None:
        self.answers = list(answers)
        self.delay = delay
        self.requests: list = []

    async def complete(self, request):
        self.requests.append(request)
        if self.delay:
            await asyncio.sleep(self.delay)
        answer = self.answers.pop(0) if self.answers else "1"
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(text=answer)


CANDIDATES = route_candidates(REGISTRY)
IDS = [c.id for c in CANDIDATES]


def _n(agent_id: str) -> int:
    return IDS.index(agent_id) + 1


# --------------------------------------------------------------------------------------- candidates


class TestCandidates:
    def test_engineer_and_analyst_are_never_routed_to(self) -> None:
        assert set(IDS) == {
            "orchestrator", "task_planner", "finance_advisor", "health_companion",
            "research_agent", "coding_agent", "decision_agent",
        }
        with_engineer = route_candidates(REGISTRY, capabilities=("engineer_agent",))
        assert "engineer" not in {c.id for c in with_engineer}
        assert all(c.hint for c in CANDIDATES)

    def test_the_callers_custom_agents_join_on_a_routable_base_only(self) -> None:
        budget = _custom("Budget buddy", "Tracks my monthly budget")
        studied = _custom("Deep reader", "Reads repositories", base="analyst")
        listed = route_candidates(REGISTRY, custom_agents=[budget, studied])
        customs = [c for c in listed if c.custom_agent is not None]
        assert [c.id for c in customs] == [custom_spec_id(budget.id)]
        assert customs[0].base_id == "finance_advisor" and customs[0].hint == "Tracks my monthly budget"


# ------------------------------------------------------------------------------------------- router


class TestRouter:
    def test_the_model_names_a_lead_and_a_helper_with_its_sub_task(self) -> None:
        answer = json.dumps({"lead": _n("finance_advisor"),
                             "helpers": [{"agent": _n("health_companion"), "task": "Plan cheap healthy meals"}]})
        router = AgentRouter(_Router(answer))
        decision = asyncio.run(router.choose("a food budget with healthy meals", CANDIDATES))
        assert decision.method == "model" and decision.lead.id == "finance_advisor"
        assert [(h.agent.id, h.subtask) for h in decision.helpers] == [("health_companion", "Plan cheap healthy meals")]
        body = decision.as_dict()
        assert body["lead"] == "finance_advisor" and [a["role"] for a in body["agents"]] == ["lead", "helper"]

    def test_the_prompt_holds_the_message_and_the_candidates_only(self) -> None:
        backend = _Router("1")
        asyncio.run(AgentRouter(backend).choose("what is the capital of Peru?", CANDIDATES))
        shown = "\n".join(m.content for m in backend.requests[0].conversation)
        assert "capital of Peru" in shown and "Finance Advisor" in shown and "Engineer" not in shown
        assert backend.requests[0].sampling.temperature == 0.0

    def test_helpers_are_capped_by_max_agents(self) -> None:
        answer = json.dumps({"lead": 1, "helpers": [{"agent": 2, "task": "a"}, {"agent": 3, "task": "b"}]})
        decision = asyncio.run(AgentRouter(_Router(answer), max_agents=2).choose("x y z", CANDIDATES))
        assert len(decision.helpers) == 1
        solo = asyncio.run(AgentRouter(_Router(answer), max_agents=1).choose("x y z", CANDIDATES))
        assert solo.helpers == ()

    @pytest.mark.parametrize("answer", ["I think the planner", "{\"lead\": 99}", "{\"lead\": true}", ""])
    def test_an_unusable_answer_falls_back_to_the_word_score(self, answer: str) -> None:
        decision = asyncio.run(AgentRouter(_Router(answer)).choose("fix this python bug", CANDIDATES))
        assert decision.method == "words_fallback" and decision.lead.id == "coding_agent"

    def test_a_failure_or_a_timeout_falls_back_too(self) -> None:
        failed = asyncio.run(AgentRouter(_Router(RuntimeError("down"))).choose("my budget", CANDIDATES))
        assert failed.method == "words_fallback" and failed.lead.id == "finance_advisor"
        slow = AgentRouter(_Router("1", delay=5.0), timeout_s=0.01)
        timed_out = asyncio.run(slow.choose("remind me to call mum tomorrow", CANDIDATES))
        assert timed_out.method == "words_fallback" and timed_out.lead.id == "task_planner"

    def test_words_mode_scores_keywords_in_english_and_arabic(self) -> None:
        router = AgentRouter(None, mode="words")
        assert asyncio.run(router.choose("how much should I save from my salary", CANDIDATES)).lead.id == "finance_advisor"
        assert asyncio.run(router.choose("ذكرني بموعد الطبيب", CANDIDATES)).lead.id in {"task_planner", "health_companion"}
        assert asyncio.run(router.choose("ابحث عن آخر الأخبار", CANDIDATES)).lead.id == "research_agent"
        hello = asyncio.run(router.choose("good morning!", CANDIDATES))
        assert hello.lead.id == "orchestrator" and hello.method == "words" and hello.helpers == ()

    def test_a_short_follow_up_stays_with_the_previous_agent(self) -> None:
        backend = _Router("1")
        router = AgentRouter(backend)
        decision = asyncio.run(router.choose("and next week?", CANDIDATES, previous="task_planner"))
        assert decision.method == "sticky" and decision.lead.id == "task_planner"
        assert backend.requests == [], "no model call for a sticky follow-up"

    def test_a_short_message_that_clearly_belongs_elsewhere_is_routed_again(self) -> None:
        router = AgentRouter(_Router(str(_n("coding_agent"))))
        decision = asyncio.run(router.choose("fix this python bug", CANDIDATES, previous="health_companion"))
        assert decision.method == "model" and decision.lead.id == "coding_agent"

    def test_an_unknown_previous_agent_is_ignored(self) -> None:
        router = AgentRouter(_Router(str(_n("decision_agent"))))
        decision = asyncio.run(router.choose("and then?", CANDIDATES, previous="engineer"))
        assert decision.method == "model" and decision.lead.id == "decision_agent"

    def test_off_answers_with_the_orchestrator(self) -> None:
        decision = asyncio.run(AgentRouter(_Router("3"), mode="off").choose("my budget", CANDIDATES))
        assert decision.lead.id == "orchestrator" and decision.method == "off"

    def test_an_unknown_mode_is_refused(self) -> None:
        with pytest.raises(ValueError):
            AgentRouter(None, mode="guess")


class TestParse:
    def test_a_bare_number_is_a_lead_alone(self) -> None:
        lead, helpers = parse_answer("3", CANDIDATES, max_helpers=2)
        assert lead.id == IDS[2] and helpers == ()

    def test_repeated_empty_and_unknown_helpers_are_dropped(self) -> None:
        answer = json.dumps({"lead": 1, "helpers": [
            {"agent": 1, "task": "same as the lead"},
            {"agent": 2, "task": "   "},
            {"agent": 42, "task": "nobody"},
            {"agent": 3, "task": "  real   work  "},
            {"agent": 3, "task": "twice"},
        ]})
        lead, helpers = parse_answer(f"Here you go: {answer}", CANDIDATES, max_helpers=2)
        assert lead.id == IDS[0] and [(h.agent.id, h.subtask) for h in helpers] == [(IDS[2], "real work")]


# ------------------------------------------------------------------------------------------ helpers


class TestHelperTurn:
    def test_a_helper_runs_stateless_read_only_and_one_hop_down(self) -> None:
        parent = TurnRequest(
            message="plan my budget and meals", user_id=ALICE, session_id=None,
            agent="finance_advisor", correlation_id=CorrelationId("corr-1"), timezone="Africa/Cairo",
            approval_ids=("a1",), max_output_tokens=4000,
        )
        helper = RouteHelper(agent=next(c for c in CANDIDATES if c.id == "health_companion"),
                             subtask="Suggest five cheap healthy dinners")
        child = helper_request(parent, helper, read_only_tools=frozenset({"recall_memory", "delegate_to_agent"}))
        assert child.message == "Suggest five cheap healthy dinners" and child.agent == "health_companion"
        assert child.session_id is None and child.delegation_depth == 1 and child.approval_ids == ()
        assert child.delegated_tool_grant == frozenset({"recall_memory"}) and child.delegated_tool_prefixes == frozenset()
        assert child.timezone == "Africa/Cairo" and child.max_output_tokens <= 600
        assert child.correlation_id.value.startswith("corr-1:")

    def test_a_service_grant_still_narrows_a_helper(self) -> None:
        parent = TurnRequest(message="m", user_id=ALICE, delegated_tool_grant=frozenset())
        helper = RouteHelper(agent=CANDIDATES[0], subtask="t")
        assert helper_request(parent, helper, read_only_tools=frozenset({"recall_memory"})).delegated_tool_grant == frozenset()

    def test_an_answer_becomes_one_bounded_entry(self) -> None:
        helper = RouteHelper(agent=CANDIDATES[1], subtask="Find the facts")
        entry = helper_entry(helper, 0, "x" * 5000)
        assert entry is not None and len(entry.text.raw()) <= 2000 and entry.id == "agent.helper.0"
        assert helper_entry(helper, 1, "   ") is None


# --------------------------------------------------------------------------------- a turn, over HTTP


def _app(container):
    async def authenticator(request):
        name = request.headers.get("authorization", "").removeprefix("Bearer ")
        if name not in ("alice", "bob"):
            raise AuthenticationError("unknown principal")
        return Principal(user_id=UserId(name), email=f"{name}@example.com", email_verified=True)

    return build_app(container, authenticator=authenticator)


AS_ALICE = {"Authorization": "Bearer alice"}
AS_BOB = {"Authorization": "Bearer bob"}


@pytest.fixture
def route_container(monkeypatch):
    from aura_core.config import load_settings
    from aura_core.container import Container

    monkeypatch.setenv("AURA_AGENT_ROUTING", "words")
    monkeypatch.setenv("AURA_LLM_MAX_PROMPT_TOKENS", "4096")
    return Container(load_settings(refresh=True, validate=False))


@pytest.fixture
def route_client(route_container):
    with TestClient(_app(route_container)) as client:
        yield client


def _frames(body: str) -> list[dict]:
    frames = []
    for block in body.split("\n\n"):
        data = [line[5:].strip() for line in block.splitlines() if line.startswith("data:")]
        if data:
            try:
                frames.append(json.loads("".join(data)))
            except ValueError:
                continue
    return frames


def _stream(client, body: dict, who=AS_ALICE) -> list[dict]:
    with client.stream("POST", "/api/v3/chat/stream", headers=who, json=body) as response:
        assert response.status_code == 200
        return _frames("".join(response.iter_text()))


def _shown(request) -> str:
    return "\n".join(m.content for m in request.conversation)


class TestAutoTurns:
    def test_an_auto_turn_is_routed_with_a_live_step(self, route_client) -> None:
        frames = _stream(route_client, {"message": "help me set a monthly budget", "agent": "auto"})
        steps = [f for f in frames if f.get("type") == "step" and f.get("step_id") == "route"]
        assert [s["status"] for s in steps] == ["running", "succeeded"]
        assert steps[1]["description"] == "Finance Advisor answers"
        done = next(f for f in frames if f.get("type") == "done")
        assert done["resolved_agent"] == "finance_advisor"
        assert done["route"]["lead"] == "finance_advisor" and done["route"]["method"] == "words"

    def test_a_named_agent_is_not_routed(self, route_client) -> None:
        frames = _stream(route_client, {"message": "help me set a monthly budget"})
        assert not [f for f in frames if f.get("step_id") == "route"]
        done = next(f for f in frames if f.get("type") == "done")
        assert done["resolved_agent"] == "orchestrator" and done["route"] is None

    def test_the_plain_chat_route_reports_the_route(self, route_client) -> None:
        reply = route_client.post("/api/v3/chat", headers=AS_ALICE,
                                  json={"message": "debug this python function", "agent": "auto"})
        assert reply.status_code == 200
        body = reply.json()
        assert body["route"]["lead"] == "coding_agent" and body["resolved_agent"] == "coding_agent"
        plain = route_client.post("/api/v3/chat", headers=AS_ALICE, json={"message": "hello"})
        assert "route" not in plain.json()

    def test_previous_agent_keeps_a_follow_up_with_it(self, route_client) -> None:
        frames = _stream(route_client, {"message": "and on Friday?", "agent": "auto",
                                        "previous_agent": "task_planner"})
        done = next(f for f in frames if f.get("type") == "done")
        assert done["route"]["method"] == "sticky" and done["resolved_agent"] == "task_planner"

    def test_the_callers_own_custom_agent_can_lead_and_nobody_elses(self, route_client, route_container) -> None:
        mine = _custom("Travel savings", "Saves for my travel fund every month")
        asyncio.run(route_container.custom_agents.create(mine, limit=20))
        frames = _stream(route_client, {"message": "move money into my travel fund", "agent": "auto"})
        done = next(f for f in frames if f.get("type") == "done")
        assert done["route"]["lead"] == custom_spec_id(mine.id) and done["resolved_agent"] == custom_spec_id(mine.id)
        bob = _stream(route_client, {"message": "move money into my travel fund", "agent": "auto"}, who=AS_BOB)
        assert next(f for f in bob if f.get("type") == "done")["route"]["lead"] == "finance_advisor"

    def test_a_team_turn_runs_its_helper_first_and_hands_its_answer_to_the_lead(
        self, route_client, route_container
    ) -> None:
        answer = json.dumps({"lead": _n("finance_advisor"),
                             "helpers": [{"agent": _n("health_companion"), "task": "HELPER-SUBTASK list cheap meals"}]})
        route_container.kernel._deps.agent_router = AgentRouter(_Router(answer))
        frames = _stream(route_client, {"message": "a food budget with healthy meals", "agent": "auto"})
        helper_steps = [f for f in frames if f.get("type") == "step" and f.get("kind") == "agent"]
        assert [s["status"] for s in helper_steps] == ["running", "succeeded"]
        assert helper_steps[0]["agent"]["id"] == "health_companion"
        route_step = [f for f in frames if f.get("step_id") == "route"][-1]
        assert route_step["description"] == "Finance Advisor answers, with help from Health Companion"
        done = next(f for f in frames if f.get("type") == "done")
        assert done["resolved_agent"] == "finance_advisor" and done["tainted"] is True
        assert [(a["id"], a["status"]) for a in done["route"]["agents"]] == [
            ("finance_advisor", "done"), ("health_companion", "done")]
        calls = route_container.router.get("echo").calls
        helper_call = next(c for c in calls if "HELPER-SUBTASK" in c.conversation.messages[-1].content)
        assert "food budget" not in _shown(helper_call), "a helper sees its sub-task, not the chat"
        lead = _shown(calls[-1])
        fence = lead.index("<<<AURA-DATA")
        assert lead.index("Health Companion was asked") > fence, "the helper's answer is fenced DATA"

    def test_a_helper_that_runs_out_of_time_is_left_out(self, route_client, route_container) -> None:
        answer = json.dumps({"lead": _n("finance_advisor"),
                             "helpers": [{"agent": _n("research_agent"), "task": "look up prices"}]})
        route_container.kernel._deps.agent_router = AgentRouter(_Router(answer), helper_deadline_s=0.000001)
        frames = _stream(route_client, {"message": "a budget for groceries", "agent": "auto"})
        helper_steps = [f for f in frames if f.get("kind") == "agent"]
        assert helper_steps[-1]["status"] == "failed" and helper_steps[-1]["detail"]["status"] == "timeout"
        done = next(f for f in frames if f.get("type") == "done")
        assert done["resolved_agent"] == "finance_advisor"
        assert done["route"]["agents"][1]["status"] == "timeout"

    def test_routing_off_runs_the_orchestrator(self, route_client, route_container) -> None:
        route_container.kernel._deps.agent_router = None
        frames = _stream(route_client, {"message": "help me set a monthly budget", "agent": "auto"})
        assert not [f for f in frames if f.get("step_id") == "route"]
        assert next(f for f in frames if f.get("type") == "done")["resolved_agent"] == "orchestrator"


class TestRoutingModeInEffect:
    def test_only_echo_enabled_means_words(self, monkeypatch) -> None:
        from aura_core.config import load_settings
        from aura_core.container import Container

        monkeypatch.setenv("AURA_AGENT_ROUTING", "model")
        monkeypatch.delenv("AURA_LLM_PROVIDERS", raising=False)
        container = Container(load_settings(refresh=True, validate=False))
        assert container.kernel._deps.agent_router.mode == "words"

    def test_off_wires_nothing(self, monkeypatch) -> None:
        from aura_core.config import load_settings
        from aura_core.container import Container

        monkeypatch.setenv("AURA_AGENT_ROUTING", "off")
        container = Container(load_settings(refresh=True, validate=False))
        assert container.kernel._deps.agent_router is None


def test_route_candidate_is_plain_data() -> None:
    candidate = RouteCandidate("x", "X", "hint", "orchestrator")
    assert candidate.custom_agent is None
