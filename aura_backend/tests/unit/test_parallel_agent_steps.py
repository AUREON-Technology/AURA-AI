"""Steps that are another agent's work, in the real execution engine (ADR-090)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest

from aura_core.config.settings import AuraSettings, ParallelAgentsSettings
from aura_core.domain.agent_runs import AgentBudget
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.parts import PartFailed
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind, StepStatus
from aura_core.domain.tools import ToolSpec
from aura_core.execution.agentic_loop import RunBudgetGate
from aura_core.execution.engine import ExecutionEngine, StepEvent
from aura_core.execution.recovery import RecoveryPolicy
from aura_core.kernel.active_turns import ActiveTurns
from aura_core.ports.runtime import ToolContext
from aura_core.tools.policy import ToolPolicy

#: Any kind without a tool stands in for the agent step; the handler is what makes it one.
AGENT = StepKind.VERIFY


def _plan(*steps: PlanStep) -> Plan:
    return Plan(id=PlanId.new(), goal=Goal(description="divide it"), steps=tuple(steps))


def _step(n: int, *after: int, kind: StepKind = AGENT, tool: str | None = None) -> PlanStep:
    return PlanStep(id=StepId(f"s{n}"), kind=kind, description=f"part {n}", tool=tool,
                    depends_on=tuple(StepId(f"s{d}") for d in after))


def _context(**kw: Any) -> ToolContext:
    return ToolContext(user_id=UserId("u-1"), correlation_id="c-1", deadline_s=60, **kw)


class _Agents:
    """A handler that counts how many of it run together and answers as scripted."""

    agents_at_once = 3

    def __init__(self, fail: dict[str, Exception] | None = None) -> None:
        self.now = self.most = self.calls = 0
        self.fail = fail or {}

    async def __call__(self, step: PlanStep, plan: Plan, progress: Any) -> str:
        self.now += 1
        self.calls += 1
        self.most = max(self.most, self.now)
        await progress({"part": {"model": "small", "activity": "writing"}})
        await asyncio.sleep(0.01)
        self.now -= 1
        if step.id.value in self.fail:
            raise self.fail[step.id.value]
        return f"report {step.id.value}"


async def _run(plan: Plan, handler: Any, **kw: Any) -> tuple[Any, list[StepEvent]]:
    events: list[StepEvent] = []
    engine = ExecutionEngine(tools=None, max_parallel=8, recovery=RecoveryPolicy())
    outcome = await engine.execute(plan, context=kw.pop("context", _context()), handlers={AGENT: handler},
                                   on_event=events.append, **kw)
    return outcome, events


@pytest.mark.asyncio
async def test_three_at_once_and_the_fourth_waits_for_room() -> None:
    agents = _Agents()
    outcome, events = await _run(_plan(*(_step(n) for n in range(1, 6)), _step(6, 1, 2, 3, 4, 5)), agents)
    assert outcome.succeeded and agents.most == 3 and agents.calls == 6
    assert outcome.results["s4"] == "report s4"
    assert outcome.tool_reports == []


@pytest.mark.asyncio
async def test_progress_reaches_the_steps_own_frame_and_stays_on_the_last_one() -> None:
    _, events = await _run(_plan(_step(1)), _Agents())
    frames = [e.as_dict() for e in events]
    assert [f["status"] for f in frames] == ["running", "running", "succeeded"]
    assert "part" not in frames[0]
    assert frames[1]["part"]["activity"] == "writing" and frames[2]["part"]["model"] == "small"
    assert {f["step_id"] for f in frames} == {"s1"}


@pytest.mark.asyncio
async def test_one_failed_part_leaves_the_others_and_is_not_repeated() -> None:
    agents = _Agents({"s1": PartFailed("the model could not do it")})
    outcome, _ = await _run(_plan(_step(1), _step(2), _step(3, 1)), agents)
    by_id = {s.id.value: s for s in outcome.plan.steps}
    assert by_id["s1"].status is StepStatus.FAILED and by_id["s1"].error_kind == "part_failed"
    assert by_id["s2"].status is StepStatus.SUCCEEDED and by_id["s3"].status is StepStatus.BLOCKED
    assert agents.calls == 2
    assert outcome.failure_messages["s1"] == "the model could not do it"
    assert outcome.blocked_reason != "task_limit_reached"


@pytest.mark.asyncio
async def test_a_stopped_part_says_so() -> None:
    outcome, _ = await _run(_plan(_step(1)), _Agents({"s1": PartFailed("stopped", reason="part_stopped")}))
    assert outcome.plan.steps[0].error_kind == "part_stopped"


@pytest.mark.asyncio
async def test_at_the_task_limit_no_further_part_starts_and_the_run_says_why() -> None:
    spent = {"usd": 0.0}
    gate = RunBudgetGate(AgentBudget())
    gate.over_task_limit = lambda: spent["usd"] >= 1.0

    class Spends(_Agents):
        agents_at_once = 1

        async def __call__(self, step: PlanStep, plan: Plan, progress: Any) -> str:
            spent["usd"] += 0.6
            return await super().__call__(step, plan, progress)

    agents = Spends()
    outcome, _ = await _run(_plan(_step(1), _step(2), _step(3)), agents, gate=gate)
    assert agents.calls == 2 and outcome.blocked_reason == "task_limit_reached"
    assert set(outcome.results) == {"s1", "s2"}


@pytest.mark.asyncio
async def test_a_part_that_ends_on_the_task_limit_ends_the_run_there() -> None:
    gate = RunBudgetGate(AgentBudget())
    agents = _Agents({"s1": PartFailed("out of money")})
    over = {"now": False}
    gate.over_task_limit = lambda: over["now"]

    async def handler(step: PlanStep, plan: Plan, progress: Any) -> str:
        over["now"] = True
        return await agents(step, plan, progress)

    handler.agents_at_once = 3  # type: ignore[attr-defined]
    outcome, _ = await _run(_plan(_step(1)), handler, gate=gate)
    assert outcome.blocked_reason == "task_limit_reached"


@pytest.mark.asyncio
async def test_a_part_that_fails_does_not_hide_that_the_person_wrote() -> None:
    gate, asked = RunBudgetGate(AgentBudget()), {"n": 0}

    def hold() -> bool:
        asked["n"] += 1
        return asked["n"] > 1

    slow_failure = _Agents({"s2": PartFailed("no")})

    async def handler(step: PlanStep, plan: Plan, progress: Any) -> str:
        if step.id.value == "s2":
            await asyncio.sleep(0.05)
        return await slow_failure(step, plan, progress)

    handler.agents_at_once = 3  # type: ignore[attr-defined]
    outcome, _ = await _run(_plan(_step(1), _step(2), _step(3, 1)), handler, gate=gate, hold=hold)
    assert outcome.blocked_reason == "redirected"


def test_a_helpers_gate_stops_when_the_whole_task_is_at_its_limit() -> None:
    parent = RunBudgetGate(AgentBudget())
    child = RunBudgetGate(AgentBudget(), parent=parent)
    assert child.admit_generation(_step(1)) is None
    parent.over_task_limit = lambda: True
    assert child.admit_generation(_step(1)) == "task_limit_reached"
    assert child.admit(_step(1), None) == "task_limit_reached"


class TestAHelpersContext:
    def test_it_has_fewer_tools_its_own_files_and_its_own_taint(self) -> None:
        main = _context(allowed_tools=frozenset({"read_file", "write_file", "run_command"}),
                        metadata={"workspace_root": "/w"}, session_id="chat-1", unattended=True)
        child = main.for_part(tools=frozenset({"read_file", "write_file", "delete_file"}),
                              write_paths=frozenset({"a.py"}), deadline_s=60)
        assert child.allowed_tools == {"read_file", "write_file"}
        assert child.write_paths == {"a.py"} and main.write_paths is None
        assert child.delegation_depth == main.delegation_depth + 1
        assert child.unattended and child.metadata == main.metadata and child.session_id == "chat-1"
        child.tainted = True
        assert child.tainted and not main.tainted

    def test_the_policy_lets_it_change_its_own_files_and_nothing_else(self) -> None:
        policy = ToolPolicy()

        def spec(name: str, *, writes: bool = True) -> ToolSpec:
            return ToolSpec(name=name, description="a workspace tool", side_effecting=writes, workspace_local=writes)

        def rule(name: str, arguments: dict[str, Any], *, writes: bool = True, confirmed: bool = False) -> str:
            decision = policy.evaluate(
                spec(name, writes=writes), arguments=arguments, confirmed=confirmed,
                context=_context(write_paths=frozenset({"a.py"})))
            return decision.reason

        assert rule("write_file", {"path": "a.py"}) != "outside_part_files"
        assert rule("read_file", {"path": "b.py"}, writes=False) != "outside_part_files"
        assert rule("write_file", {"path": "b.py"}) == "outside_part_files"
        assert rule("write_file", {"path": "b.py"}, confirmed=True) == "outside_part_files"
        assert rule("run_command", {"command": "true"}) == "outside_part_files"


class TestStoppingOnePart:
    @pytest.mark.asyncio
    async def test_one_helper_stops_and_the_other_goes_on(self) -> None:
        turns = ActiveTurns()

        async def work() -> str:
            await asyncio.sleep(0.05)
            return "done"

        with turns.track("u-1", "t-1", kind="chat"):
            one, two = asyncio.ensure_future(work()), asyncio.ensure_future(work())
            with turns.part("u-1", "t-1", "s1", one), turns.part("u-1", "t-1", "s2", two):
                assert (await turns.signal("u-1", "stop_part", "s1"))["local"] == 1
                results = await asyncio.gather(one, two, return_exceptions=True)
            assert isinstance(results[0], asyncio.CancelledError) and results[1] == "done"
            assert turns.part_stopped("u-1", "t-1", "s1") and not turns.part_stopped("u-1", "t-1", "s2")
        assert turns.stop_part("u-1", "s1") == 0

    @pytest.mark.asyncio
    async def test_a_stop_before_the_part_starts_still_counts(self) -> None:
        turns = ActiveTurns()
        with turns.track("u-1", "t-1", kind="chat"):
            turns.stop_part("u-1", "s1")
            task = asyncio.ensure_future(asyncio.sleep(1))
            with turns.part("u-1", "t-1", "s1", task):
                with pytest.raises(asyncio.CancelledError):
                    await task

    @pytest.mark.asyncio
    async def test_somebody_elses_part_is_not_reached(self) -> None:
        turns = ActiveTurns()
        with turns.track("u-1", "t-1", kind="chat"):
            assert turns.stop_part("u-2", "s1") == 0
            assert not turns.part_stopped("u-1", "t-1", "s1")


class TestSettings:
    def test_off_unless_switched_on_or_named(self) -> None:
        assert not ParallelAgentsSettings().on_for("u-1")
        assert ParallelAgentsSettings(test_accounts=("u-1",)).on_for("u-1")
        assert not ParallelAgentsSettings(test_accounts=("u-1",)).on_for("u-2")

    def test_read_from_the_environment(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("AURA_PARALLEL_AGENTS_ENABLED", "true")
        monkeypatch.setenv("AURA_PARALLEL_AGENTS_SIMPLE", "small, open")
        monkeypatch.setenv("AURA_PARALLEL_AGENTS_MEDIUM", "mid")
        monkeypatch.setenv("AURA_PARALLEL_AGENTS_TASK_LIMIT_USD", "0.5")
        got = AuraSettings.from_env().parallel_agents
        assert got.enabled and got.simple == ("small", "open") and got.task_limit_usd == 0.5
        assert got.provider_names == ("small", "open", "mid")

    def test_what_can_never_work_is_said_at_startup(self) -> None:
        assert ParallelAgentsSettings().problems() == []
        assert len(ParallelAgentsSettings(enabled=True).problems()) == 1
        assert len(ParallelAgentsSettings(test_accounts=("a@b.c",), medium=("m",)).problems()) == 1
