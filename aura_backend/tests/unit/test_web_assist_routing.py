"""A web request is never left with a lead that cannot search and no helper that can (2026-12-20).

Live chat: "price of a 21-carat gram" and "USD rate in EGP today" were each six words, so the router
kept the previous agent -- then the Finance Advisor, which held no web tool (it does now, 2026-12-21; the
helper path below is exercised with the Health Companion, which still has none) -- without asking the model,
and the answer was "I have no current data". Message one of the same chat had been routed with a
research helper and was answered from the web.
"""

from __future__ import annotations

import pytest

from aura_core.agents.registry import build_default_agent_registry
from aura_core.agents.routing import (
    WEB_HELPER_AGENT, AgentRouter, route_candidates,
)

_CANDIDATES = route_candidates(build_default_agent_registry())
_ROUTER = AgentRouter(None, mode="words")


def _helpers(decision) -> list[str]:
    return [h.agent.id for h in decision.helpers]


class TestTheGrantsAreReadFromThePersonas:
    def test_only_the_research_agent_and_orchestrator_can_search(self) -> None:
        web = {c.id for c in _CANDIDATES if c.web}
        assert "research_agent" in web and "orchestrator" in web
        assert "finance_advisor" in web, "prices and rates are the Finance Advisor's own questions"
        assert "health_companion" not in web and "task_planner" not in web


class TestAShortWebFollowUpGetsAResearchHelper:
    @pytest.mark.parametrize("message", [
        "كم سعر جرام الذهب عيار 21",
        "كم سعر الدولار اليوم بالجنية المصري",
    ])
    async def test_the_sticky_finance_follow_up_gains_a_helper(self, message: str) -> None:
        decision = await _ROUTER.choose(
            message, _CANDIDATES, previous="health_companion", web_available=True,
            previous_user="ما سعر الذهب الرسمي اليوم",
        )
        assert decision.lead.id == "health_companion"
        assert _helpers(decision) == [WEB_HELPER_AGENT]
        assert decision.web_assist and decision.as_dict()["web_assist"] is True
        helper = decision.helpers[0]
        assert "ما سعر الذهب الرسمي اليوم" in helper.subtask
        assert helper.deadline_s is not None

    async def test_the_helper_task_keeps_the_message_first_for_the_search_query(self) -> None:
        decision = await _ROUTER.choose(
            "كم سعر جرام الذهب عيار 21", _CANDIDATES, previous="health_companion",
            web_available=True, previous_user="ما سعر الذهب الرسمي اليوم",
        )
        assert decision.helpers[0].subtask.startswith("كم سعر جرام الذهب عيار 21")


class TestAPersonaThatCanSearchNeedsNoHelper:
    async def test_the_finance_advisor_searches_for_itself(self) -> None:
        decision = await _ROUTER.choose(
            "كم سعر جرام الذهب عيار 21", _CANDIDATES, previous="finance_advisor", web_available=True,
            previous_user="ما سعر الذهب الرسمي اليوم",
        )
        assert decision.lead.id == "finance_advisor" and decision.lead.web
        assert not decision.helpers and not decision.web_assist


class TestNothingChangesWhenItShouldNot:
    async def test_without_a_web_tool_registered(self) -> None:
        decision = await _ROUTER.choose(
            "كم سعر الدولار اليوم", _CANDIDATES, previous="health_companion", web_available=False,
        )
        assert not decision.helpers and not decision.web_assist

    async def test_a_message_that_needs_no_web(self) -> None:
        decision = await _ROUTER.choose(
            "الاونصة كم جرام", _CANDIDATES, previous="health_companion", web_available=True,
        )
        assert not decision.helpers

    async def test_a_lead_that_can_already_search_gets_no_helper(self) -> None:
        decision = await _ROUTER.choose(
            "ابحث عن سعره بالجنية المصري", _CANDIDATES, previous="health_companion",
            web_available=True,
        )
        assert decision.lead.id == "research_agent"
        assert not decision.helpers

    async def test_routing_off_is_left_alone(self) -> None:
        off = AgentRouter(None, mode="off")
        decision = await off.choose(
            "كم سعر الدولار اليوم", _CANDIDATES, previous="health_companion", web_available=True,
        )
        assert not decision.helpers

    async def test_no_second_helper_when_the_team_is_full(self) -> None:
        small = AgentRouter(None, mode="words", max_agents=1)
        decision = await small.choose(
            "كم سعر الدولار اليوم", _CANDIDATES, previous="health_companion", web_available=True,
        )
        assert not decision.helpers
