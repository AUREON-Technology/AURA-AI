"""A custom agent is subject to the policy rules scoped to its base persona (ADR-041; audit AG-007).

An operator's ``AURA_TOOL_POLICY_FILE`` can scope a rule to personas ("no deletes for
task_planner"). A custom agent is a built-in persona plus what its owner adds -- and it runs under
the id ``custom:<id>``, so the exact-match on ``personas`` never saw it: any person could turn an
operator's deny or confirm rule into a pass just by creating a custom agent on that base. The rule
engine's own contract is that a rule "can only make a call stricter", and nothing may make one
easier, so a rule for a persona applies to every agent built on it.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain import UserId
from aura_core.domain.custom_agents import CustomAgent, custom_spec_id
from aura_core.domain.identifiers import ToolCallId
from aura_core.domain.messages import ToolCall
from aura_core.kernel import TurnRequest
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import FunctionTool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.policy_rules import PolicyRuleSet, parse_policy_rules
from aura_core.tools.registry import ToolRegistry
from aura_core.domain.tools import ToolCategory, ToolSensitivity, ToolSpec

ALICE = UserId("alice")
NOW = datetime(2026, 11, 30, tzinfo=timezone.utc)
CUSTOM = custom_spec_id("c0ffee")  # "custom:c0ffee"


def _ctx(agent_id: str | None, base: str | None = None) -> ToolContext:
    metadata = {"base_agent_id": base} if base is not None else {}
    return ToolContext(user_id=ALICE, correlation_id="c", deadline_s=30.0, agent_id=agent_id,
                       metadata=metadata)


def _rules(*entries) -> PolicyRuleSet:
    return parse_policy_rules(list(entries))


NO_DELETES = {"id": "no-deletes", "tool": "delete_*", "action": "deny", "personas": ["task_planner"]}


class TestTheRuleEngineMatchesAnyOfTheTurnsPersonaIds:
    def _verdict(self, rules, persona):
        return rules.evaluate("delete_task", {}, persona=persona, sensitivity="PERSONAL",
                              host_routed=False)

    def test_a_single_id_still_works_exactly_as_before(self) -> None:
        rules = _rules(NO_DELETES)
        assert self._verdict(rules, "task_planner").action == "deny"
        assert self._verdict(rules, "orchestrator") is None
        assert self._verdict(rules, None) is None

    def test_a_rule_for_the_base_persona_applies_to_the_custom_agent_built_on_it(self) -> None:
        verdict = self._verdict(_rules(NO_DELETES), (CUSTOM, "task_planner"))
        assert verdict is not None and verdict.rule_id == "no-deletes"

    def test_a_rule_naming_the_custom_agent_itself_applies_too(self) -> None:
        rules = _rules({**NO_DELETES, "personas": [CUSTOM]})
        assert self._verdict(rules, (CUSTOM, "task_planner")).action == "deny"

    def test_a_custom_agent_on_another_base_is_untouched(self) -> None:
        assert self._verdict(_rules(NO_DELETES), (CUSTOM, "orchestrator")) is None

    def test_an_empty_set_matches_only_unscoped_rules(self) -> None:
        assert self._verdict(_rules(NO_DELETES), ()) is None
        unscoped = _rules({"id": "all", "tool": "delete_*", "action": "deny"})
        assert self._verdict(unscoped, ()).action == "deny"


class TestToolContextNamesBothIds:
    def test_a_builtin_turn_has_one_id(self) -> None:
        assert _ctx("task_planner").persona_ids == ("task_planner",)

    def test_a_custom_turn_has_the_custom_id_and_its_base(self) -> None:
        assert _ctx(CUSTOM, base="task_planner").persona_ids == (CUSTOM, "task_planner")

    def test_a_turn_with_no_persona_has_none(self) -> None:
        assert _ctx(None).persona_ids == ()

    def test_the_base_is_not_repeated_when_it_is_the_agent(self) -> None:
        assert _ctx("task_planner", base="task_planner").persona_ids == ("task_planner",)


class TestTheKernelRecordsTheBaseOfACustomTurn:
    def _custom(self, base: str = "task_planner") -> CustomAgent:
        return CustomAgent(id="c0ffee", owner_id=ALICE, name="Mine", base_agent_id=base,
                           created_at=NOW, updated_at=NOW)

    def test_a_custom_turn_carries_its_base_persona(self, container) -> None:
        request = TurnRequest(message="hi", user_id=ALICE, agent="task_planner",
                              custom_agent=self._custom())
        context = container.kernel._tool_context(request, tainted=False)
        assert context.agent_id == CUSTOM
        assert context.persona_ids == (CUSTOM, "task_planner")

    def test_a_builtin_turn_carries_just_itself(self, container) -> None:
        context = container.kernel._tool_context(
            TurnRequest(message="hi", user_id=ALICE, agent="task_planner"), tainted=False)
        assert context.agent_id == "task_planner" and context.persona_ids == ("task_planner",)


def _delete_tool() -> FunctionTool:
    async def handler(context) -> str:
        return "deleted"

    spec = ToolSpec(name="delete_widget", description="d", parameters=(),
                    category=ToolCategory.UTILITY, sensitivity=ToolSensitivity.PERSONAL,
                    side_effecting=True)
    return FunctionTool(spec, handler)


@pytest.fixture
def registry() -> ToolRegistry:
    registry = ToolRegistry(
        policy=ToolPolicy(rules=_rules({**NO_DELETES, "tool": "delete_widget"}),
                          require_confirmation_for_side_effects=False))
    registry.register_all([_delete_tool()])
    return registry


class TestTheRuntimeScenarioFromTheAudit:
    async def _run(self, registry, context):
        return await registry.execute(
            ToolCall(id=ToolCallId.new(), name="delete_widget", arguments={}), context)

    async def test_the_builtin_persona_is_denied(self, registry) -> None:
        result, report = await self._run(registry, _ctx("task_planner", base="task_planner"))
        assert not result.ok and report.policy_reason.startswith("policy_rule_deny")

    async def test_a_custom_agent_on_that_persona_is_denied_too(self, registry) -> None:
        result, report = await self._run(registry, _ctx(CUSTOM, base="task_planner"))
        assert not result.ok and report.policy_reason.startswith("policy_rule_deny")

    async def test_another_persona_is_not_affected(self, registry) -> None:
        result, _ = await self._run(registry, _ctx("orchestrator", base="orchestrator"))
        assert result.ok

    async def test_a_custom_agent_on_another_persona_is_not_affected(self, registry) -> None:
        result, _ = await self._run(registry, _ctx(CUSTOM, base="orchestrator"))
        assert result.ok
