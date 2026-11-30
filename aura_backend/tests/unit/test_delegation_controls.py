"""Delegation cannot be used to step around metering, deadlines or consent (agent audit, Phase 4).

``test_delegation.py`` already pins the grant intersection, the depth cap, the risk ceiling and taint
inheritance. These cover what it does not: a delegated sub-turn is charged to the turn that started
it, the deadline comes from settings, and a sub-turn aimed at the Engineer still needs the person's
consent because it runs the kernel again as that persona.
"""

from __future__ import annotations

from aura_core.domain.identifiers import UserId
from aura_core.kernel import TurnRequest
from aura_core.llm.router import TurnBudget, turn_budget_scope

ENGINEER_CAPS = ("engineer_agent",)


def _child(agent: str, caps=()) -> TurnRequest:
    """The shape ``delegate_to_agent`` builds: stateless, one level down."""
    return TurnRequest(message="summarise this", user_id=UserId("delegator"), agent=agent,
                       capabilities=caps, delegation_depth=1, session_id=None)


class TestMetering:
    async def test_a_sub_turn_is_charged_to_the_turn_that_started_it(self, container) -> None:
        await container.startup()
        parent = TurnBudget(max_generations=8)
        with turn_budget_scope(parent):
            result = await container.kernel.run(_child("finance_advisor"))
        assert result.text
        assert parent.usage.total_tokens > 0, "the parent turn paid nothing for its sub-turn"

    async def test_a_sub_turn_cannot_outspend_the_cost_ceiling_its_parent_has_left(self, container) -> None:
        """The cost ceiling is checked up the chain, so a delegated turn cannot reset it."""
        await container.startup()
        parent = TurnBudget(max_generations=8, max_cost_usd=0.01)
        parent.cost_used_usd = 0.01  # already at the parent's ceiling
        with turn_budget_scope(parent):
            result = await container.kernel.run(_child("finance_advisor"))
        assert result.telemetry.error_kind is not None, "a spent parent budget must stop the child"


class TestDeadline:
    async def test_the_tool_and_the_orchestrators_context_use_the_settings_deadline(self, container) -> None:
        await container.startup()
        configured = container.settings.reasoning.delegation_deadline_s
        assert container.tools.spec("delegate_to_agent").timeout_s == configured
        orchestrator = TurnRequest(message="x", user_id=UserId("u"), agent="orchestrator")
        assert container.kernel._tool_context(orchestrator, False).deadline_s == configured

    async def test_a_persona_that_cannot_delegate_gets_the_short_default(self, container) -> None:
        await container.startup()
        finance = TurnRequest(message="x", user_id=UserId("u"), agent="finance_advisor")
        assert container.kernel._tool_context(finance, False).deadline_s == 60.0


class TestConsentSurvivesTheHop:
    async def test_a_sub_turn_aimed_at_the_engineer_needs_consent(self, container) -> None:
        await container.startup()
        result = await container.kernel.run(_child("engineer", ENGINEER_CAPS))
        assert result.telemetry.error_kind == "consent_required"

    async def test_without_the_capability_the_sub_turn_is_just_the_orchestrator(self, container) -> None:
        await container.startup()
        result = await container.kernel.run(_child("engineer"))
        assert (result.telemetry.agent, result.telemetry.requested_agent) == (
            "orchestrator", "engineer")
