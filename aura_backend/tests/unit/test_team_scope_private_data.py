"""A team-workspace turn never reads the person's private data (ADR-034 §2 and §5; audit AG-004).

Memory, goals, session history and Personal-OS records stay on the person's own subject in every
workspace, and a team chat turn does not recall them "because teammates read the answer". That was
enforced for the automatic memory recall only, and only through ``TurnRequest.use_memory``. Three
other paths still reached the same data from a team turn:

* a delegated sub-turn is built without ``use_memory``, so it took the default (on) and recalled
  the person's memory into the child's prompt, and so into the answer the team reads;
* the person's active **goals** were loaded into every turn's context, team or not;
* ``recall_memory``, ``list_tasks``/``list_calendar_events``/``list_finance_records``/
  ``list_health_records``, ``recall_session_checkpoint`` (which takes *another* conversation's
  session id) and ``project_status`` read those stores on ``context.user_id`` whatever the scope.

The rule now lives where every path passes: the kernel's context gathering and tool offer, and
``ToolPolicy`` (which refuses a tool tagged ``personal_data`` in a team-scoped turn, whoever asked
for it). Writes are untouched -- they land on the person, as the ADR says, and echo only an id.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from aura_core.domain import UserId
from aura_core.domain.goals import GoalSnapshot
from aura_core.domain.memory import MemoryKind
from aura_core.domain.identifiers import ToolCallId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tools import PERSONAL_DATA_TAG
from aura_core.kernel import TurnRequest
from aura_core.ports.runtime import ToolContext
from aura_core.tools.policy import ToolPolicy

PERSON = UserId("tz-person")
TEAM = UserId("workspace:" + "a" * 32)

#: Every tool that reads the person's never-shared data. A new one belongs here -- and carries the
#: tag -- or a team turn can read it.
PRIVATE_READERS = {
    "recall_memory", "list_tasks", "list_calendar_events", "list_finance_records",
    "list_health_records", "recall_session_checkpoint", "project_status",
}


def _context(*, team: bool) -> ToolContext:
    return ToolContext(
        user_id=PERSON, correlation_id="c", deadline_s=30.0,
        knowledge_owner=TEAM if team else None,
    )


def _request(*, team: bool, **kwargs) -> TurnRequest:
    return TurnRequest(
        message="what is my private diagnosis?", user_id=PERSON,
        knowledge_owner=TEAM if team else None, **kwargs,
    )


class TestTeamScopeIsADerivedFact:
    def test_a_context_with_a_workspace_owner_is_team_scoped(self) -> None:
        assert _context(team=True).team_scoped is True

    def test_a_personal_context_is_not(self) -> None:
        assert _context(team=False).team_scoped is False

    def test_an_owner_equal_to_the_person_is_not_team_scoped(self) -> None:
        context = ToolContext(user_id=PERSON, correlation_id="c", deadline_s=1.0,
                              knowledge_owner=PERSON)
        assert context.team_scoped is False


class TestWhichToolsAreTagged:
    def test_exactly_the_private_readers_carry_the_tag(self, container) -> None:
        tagged = {
            name for name in (s["name"] for s in container.tools.declarations(
                capabilities=("engineer_agent",)))
            if PERSONAL_DATA_TAG in container.tools.spec(name).tags
        }
        assert tagged == PRIVATE_READERS

    def test_writes_are_not_tagged(self, container_with_every_record_kind) -> None:
        container = container_with_every_record_kind
        for name in ("create_task", "update_task", "delete_task", "create_health_record",
                     "remember_fact", "save_session_checkpoint"):
            assert PERSONAL_DATA_TAG not in container.tools.spec(name).tags, name

    def test_the_team_corpus_tools_are_not_tagged(self, container) -> None:
        for name in ("search_knowledge", "graph_find_entities"):
            assert PERSONAL_DATA_TAG not in container.tools.spec(name).tags, name


class TestPolicyRefusesPrivateReadersInATeamTurn:
    @pytest.mark.parametrize("name", sorted(PRIVATE_READERS))
    def test_a_private_reader_is_denied_in_a_team_turn(self, container, name) -> None:
        decision = ToolPolicy().evaluate(
            container.tools.spec(name), context=_context(team=True),
            capabilities=("engineer_agent",))
        assert decision.allowed is False
        assert decision.reason == "team_scope_private_data"

    @pytest.mark.parametrize("name", sorted(PRIVATE_READERS))
    def test_the_same_tool_is_allowed_in_the_persons_own_workspace(self, container, name) -> None:
        decision = ToolPolicy().evaluate(
            container.tools.spec(name), context=_context(team=False),
            capabilities=("engineer_agent",))
        assert decision.reason != "team_scope_private_data"

    def test_a_confirmation_cannot_lift_it(self, container) -> None:
        decision = ToolPolicy().evaluate(
            container.tools.spec("list_tasks"), context=_context(team=True), confirmed=True)
        assert decision.allowed is False

    @pytest.mark.parametrize("name", ["search_knowledge", "create_task", "calculator"])
    def test_everything_else_still_runs_in_a_team_turn(self, container, name) -> None:
        decision = ToolPolicy().evaluate(
            container.tools.spec(name), context=_context(team=True))
        assert decision.reason != "team_scope_private_data"

    async def test_through_the_registry_a_denied_call_runs_nothing_and_says_why(
        self, container
    ) -> None:
        result, report = await container.tools.execute(
            ToolCall(id=ToolCallId("1"), name="list_tasks", arguments={}),
            _context(team=True))
        assert result.ok is False
        assert report.policy_reason == "team_scope_private_data"


class TestThePlannerIsNotOfferedThem:
    async def test_a_team_turn_is_not_offered_a_private_reader(self, container) -> None:
        offered = {d["name"] for d in await container.kernel._tool_declarations(
            _request(team=True))}
        assert not (offered & PRIVATE_READERS)
        assert "search_knowledge" in offered and "create_task" in offered

    async def test_a_personal_turn_is_offered_all_of_them_it_can_use(self, container) -> None:
        offered = {d["name"] for d in await container.kernel._tool_declarations(
            _request(team=False))}
        assert {"recall_memory", "list_tasks", "recall_session_checkpoint"} <= offered

    async def test_a_delegated_child_of_a_team_turn_is_not_offered_them_either(
        self, container
    ) -> None:
        offered = {d["name"] for d in await container.kernel._tool_declarations(
            _request(team=True, delegation_depth=1))}
        assert not (offered & PRIVATE_READERS)


class _Goals:
    def __init__(self) -> None:
        self.asked: list[str] = []

    async def active_summaries(self, user_id):
        self.asked.append(str(user_id))
        return [GoalSnapshot(id="g1", category="health", status="active", priority="high",
                             target_date=datetime(2027, 1, 1, tzinfo=timezone.utc),
                             progress_pct=40)]


@pytest.fixture
async def seeded(container, monkeypatch):
    await container.memory.remember(
        owner_id=PERSON, content="the user's private diagnosis is a rare condition",
        kind=MemoryKind.SEMANTIC)
    goals = _Goals()
    monkeypatch.setattr(container.kernel._deps, "goals", goals)
    return goals


class TestTheTurnsContextHoldsNothingPrivate:
    async def test_a_personal_turn_does_recall_memory_and_goals(self, container, seeded) -> None:
        memories, _, _, _, goals, _, _ = await container.kernel._gather_context(
            _request(team=False), "private diagnosis")
        assert memories, "the sanity check: this turn really does have something to recall"
        assert goals

    async def test_a_team_turn_recalls_no_memory(self, container, seeded) -> None:
        memories, _, _, _, _, _, _ = await container.kernel._gather_context(
            _request(team=True), "private diagnosis")
        assert memories == []

    async def test_a_team_turn_loads_no_goals_and_never_asks_for_them(
        self, container, seeded
    ) -> None:
        _, _, _, _, goals, _, _ = await container.kernel._gather_context(
            _request(team=True), "private diagnosis")
        assert not goals
        assert seeded.asked == []

    async def test_a_delegated_child_of_a_team_turn_recalls_nothing(
        self, container, seeded
    ) -> None:
        # The delegation tool builds the child without `use_memory` (so it defaults on) but
        # carries the parent's `knowledge_owner`; the scope, not a copied flag, is what holds.
        child = _request(team=True, delegation_depth=1)
        assert child.use_memory is True
        memories, _, _, _, goals, _, _ = await container.kernel._gather_context(
            child, "private diagnosis")
        assert memories == [] and not goals

    async def test_the_scope_holds_even_when_the_caller_asks_for_memory(
        self, container, seeded
    ) -> None:
        memories, *_ = await container.kernel._gather_context(
            _request(team=True, use_memory=True), "private diagnosis")
        assert memories == []


class TestAWholeTurnNeverPutsPrivateDataInFrontOfTheModel:
    """End to end through ``AIKernel.run``: what the provider is actually sent."""

    _FACT = "rare condition"

    @pytest.fixture
    def echo(self, container):
        provider = container.router.get("echo")
        provider.reset()
        return provider

    async def _sent(self, container, echo, *, team: bool, **kwargs) -> str:
        await container.kernel.run(TurnRequest(
            message="what is my private diagnosis?", user_id=PERSON,
            knowledge_owner=TEAM if team else None, use_tools=False, **kwargs))
        return echo.last_system_prompt()

    async def test_the_persons_own_turn_is_told_the_memory_and_the_goal(
        self, container, seeded, echo
    ) -> None:
        prompt = await self._sent(container, echo, team=False)
        assert self._FACT in prompt, "sanity: a personal turn really is given its memory"
        assert "health" in prompt.lower()  # the goal's category

    async def test_a_team_turn_is_told_neither(self, container, seeded, echo) -> None:
        prompt = await self._sent(container, echo, team=True)
        assert self._FACT not in prompt
        assert seeded.asked == []

    async def test_a_delegated_child_in_a_team_is_told_neither(
        self, container, seeded, echo
    ) -> None:
        prompt = await self._sent(container, echo, team=True, delegation_depth=1)
        assert self._FACT not in prompt
        assert seeded.asked == []


class TestBackgroundAgentTasks:
    """``list_agent_tasks`` enumerates the person's background tasks with the text of each delegated
    subtask, which can carry what they said in a personal conversation. It is registered only when
    background delegation is on, so the default registry above never shows it."""

    @pytest.fixture
    def task_tools(self):
        from aura_core.tools.delegation import _build_task_tools

        return {t.spec.name: t for t in _build_task_tools(tasks=None, handoffs=None)}

    def test_the_listing_is_a_private_read(self, task_tools) -> None:
        assert PERSONAL_DATA_TAG in task_tools["list_agent_tasks"].spec.tags

    def test_reading_one_task_by_the_id_this_turn_was_given_is_not(self, task_tools) -> None:
        # So a team turn can still read the result of the task it started itself.
        assert PERSONAL_DATA_TAG not in task_tools["get_agent_task"].spec.tags
        assert PERSONAL_DATA_TAG not in task_tools["cancel_agent_task"].spec.tags

    def test_a_team_turn_may_not_list_them(self, task_tools) -> None:
        decision = ToolPolicy().evaluate(
            task_tools["list_agent_tasks"].spec, context=_context(team=True))
        assert decision.allowed is False and decision.reason == "team_scope_private_data"

    def test_a_personal_turn_may(self, task_tools) -> None:
        decision = ToolPolicy().evaluate(
            task_tools["list_agent_tasks"].spec, context=_context(team=False))
        assert decision.reason != "team_scope_private_data"


class TestHandoffs:
    """``list_handoffs`` enumerates every handoff the person made, with each one's goal -- the same
    exposure as ``list_agent_tasks`` (WP-07, G-15, SEC-006). Reading one by the id this turn was given
    is not private, so a team turn can still read the handoff of the task it started itself."""

    @pytest.fixture
    def handoff_tools(self):
        from aura_core.tools.delegation import _build_handoff_tools

        return {t.spec.name: t for t in _build_handoff_tools(handoffs=None)}

    def test_the_listing_is_a_private_read(self, handoff_tools) -> None:
        assert PERSONAL_DATA_TAG in handoff_tools["list_handoffs"].spec.tags

    def test_reading_one_by_the_id_this_turn_was_given_is_not(self, handoff_tools) -> None:
        assert PERSONAL_DATA_TAG not in handoff_tools["get_handoff"].spec.tags

    def test_a_team_turn_may_not_list_them(self, handoff_tools) -> None:
        decision = ToolPolicy().evaluate(
            handoff_tools["list_handoffs"].spec, context=_context(team=True))
        assert decision.allowed is False and decision.reason == "team_scope_private_data"

    def test_a_personal_turn_may(self, handoff_tools) -> None:
        decision = ToolPolicy().evaluate(
            handoff_tools["list_handoffs"].spec, context=_context(team=False))
        assert decision.reason != "team_scope_private_data"

    def test_a_team_turn_may_still_read_one_it_was_given(self, handoff_tools) -> None:
        decision = ToolPolicy().evaluate(
            handoff_tools["get_handoff"].spec, context=_context(team=True))
        assert decision.reason != "team_scope_private_data"
