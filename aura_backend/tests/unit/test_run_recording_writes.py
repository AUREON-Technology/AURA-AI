"""A pass costs a fixed, small number of awaited store writes, however many tools it ran
(ticket problem 7). Before: about k + 5 per pass for k tool calls."""

from __future__ import annotations

import pytest

from aura_core.adapters.memory_stores import InMemoryEngineerRunStore
from aura_core.adapters.runtime import (
    DurableEventBus, InMemoryAuditSink, InMemoryEventBus, InMemoryEventOutbox,
)
from aura_core.domain.agent_runs import AgentBudget
from aura_core.domain.identifiers import PlanId, StepId, UserId
from aura_core.domain.planning import Goal, Plan, PlanStep, StepKind
from aura_core.execution import ExecutionEngine
from aura_core.execution.agentic_loop import AgenticExecutor, AgentRunContext
from aura_core.ports.runtime import ToolContext
from aura_core.tools.registry import ToolRegistry
from aura_core.triggers import DEFAULT_TRIGGER_SPECS, DURABLE_EVENT_TYPES, TriggerContext, TriggerEngine
from aura_core.triggers import decode_durable_event


class _CountingStore(InMemoryEngineerRunStore):
    """The real in-memory store, counting every awaited write."""

    def __init__(self) -> None:
        super().__init__()
        self.writes = 0

    #: Called at the start of every flush (``RunRecorder.flush`` always saves the run first).
    on_flush = None

    async def save_run(self, run):
        self.writes += 1
        if self.on_flush is not None:
            self.on_flush()
        return await super().save_run(run)

    async def append_step(self, step):
        self.writes += 1
        return await super().append_step(step)

    async def append_steps(self, steps):
        self.writes += 1
        return await super().append_steps(steps)


def _plan(k: int) -> Plan:
    steps = tuple(
        PlanStep(
            id=StepId(f"s{i}"), kind=StepKind.TOOL, tool="calculator",
            description=f"add {i}", arguments={"expression": f"{i}+{i}"},
        )
        for i in range(1, k + 1)
    )
    return Plan(id=PlanId.new(), goal=Goal(description="g"), steps=steps)


async def _run(tools, user, k: int) -> tuple[_CountingStore, object]:
    store = _CountingStore()
    loop = AgenticExecutor(
        planner=None, executor=ExecutionEngine(tools=tools, max_parallel=4), runs=store
    )
    context = ToolContext(user_id=user, correlation_id="c", deadline_s=30.0)
    outcome = await loop.run(
        _plan(k), context=context, max_iterations=0, deadline_s=30.0,
        budget=AgentBudget(max_iterations=0),
        run_context=AgentRunContext(
            user_id=user, agent_id="orchestrator", turn_id="t", correlation_id="c", goal="g",
        ),
    )
    return store, outcome


class TestWriteCount:
    async def test_a_single_pass_costs_the_same_writes_for_one_tool_or_eight(
        self, tools, user
    ) -> None:
        store_1, out_1 = await _run(tools, user, 1)
        store_8, out_8 = await _run(tools, user, 8)
        assert out_1 is not None and out_1.succeeded and out_8 is not None and out_8.succeeded
        assert store_1.writes == store_8.writes

    async def test_at_most_three_awaited_writes_per_pass(self, tools, user) -> None:
        store, _ = await _run(tools, user, 6)
        # start (run + step) + one pass (run + batch of steps) + finish (run + batch): the pass
        # itself is two writes however many tools it ran, so the whole one-pass run is six.
        assert store.writes <= 6

    async def test_every_step_is_still_recorded_in_order(self, tools, user) -> None:
        store, outcome = await _run(tools, user, 3)
        run_id = outcome.run_id
        assert run_id is not None
        from aura_core.domain.identifiers import AgentRunId

        steps = await store.list_steps(AgentRunId(run_id), user_id=user)
        seqs = [s.seq for s in steps]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
        assert sum(1 for s in steps if s.kind == "tool_call") == 3
        run = await store.get_run(AgentRunId(run_id), user_id=user)
        assert run is not None and run.tool_calls == 3


# -- KAN-14, problem 7: per-call audit rows and events go through the outbox, once per pass --------


class _CountingAudit(InMemoryAuditSink):
    def __init__(self) -> None:
        super().__init__()
        self.writes = 0

    async def record(self, event) -> None:
        self.writes += 1
        await super().record(event)


class _CountingOutbox(InMemoryEventOutbox):
    def __init__(self) -> None:
        super().__init__()
        self.writes = 0

    async def enqueue(self, event) -> str:
        self.writes += 1
        return await super().enqueue(event)


class _CountingLive(InMemoryEventBus):
    def __init__(self) -> None:
        super().__init__()
        self.writes = 0

    async def publish(self, event) -> None:
        self.writes += 1
        await super().publish(event)


class _Rig:
    """Counting fakes for every write a pass can make: run store, audit sink, outbox, live bus."""

    def __init__(self, tools_fixture: ToolRegistry) -> None:
        self.store = _CountingStore()
        self.audit = _CountingAudit()
        self.outbox = _CountingOutbox()
        self.live = _CountingLive()
        self.marks: list[int] = []  # total writes at the start of each flush
        self.store.on_flush = lambda: self.marks.append(self.total - 1)  # -1: this save_run
        durable = DurableEventBus(
            inner=self.live, outbox=self.outbox, durable_event_types=DURABLE_EVENT_TYPES
        )
        self.registry = ToolRegistry(
            audit=self.audit, event_bus=durable, record_sink=durable.publish,
        )
        for name in tools_fixture.names():
            self.registry.register(tools_fixture.get(name))

    @property
    def total(self) -> int:
        return self.store.writes + self.audit.writes + self.outbox.writes + self.live.writes

    async def run(self, user, k: int):
        loop = AgenticExecutor(
            planner=None, executor=ExecutionEngine(tools=self.registry, max_parallel=4),
            runs=self.store,
        )
        context = ToolContext(user_id=user, correlation_id="c", deadline_s=30.0)
        outcome = await loop.run(
            _plan(k), context=context, max_iterations=0, deadline_s=30.0,
            budget=AgentBudget(max_iterations=0),
            run_context=AgentRunContext(
                user_id=user, agent_id="orchestrator", turn_id="t", correlation_id="c", goal="g",
            ),
        )
        return outcome, context

    def writes_per_flush(self) -> list[int]:
        """Awaited writes each execution pass (flush) cost, audit and events included."""
        ends = self.marks[1:] + [self.total]
        return [end - start for start, end in zip(self.marks, ends)]

    async def drain(self) -> None:
        """What the outbox drain does: decode each entry and hand it to the trigger engine."""
        engine = TriggerEngine(DEFAULT_TRIGGER_SPECS)
        context = TriggerContext(
            insight_sink=None, audit=self.audit, live_events=self.live,
        )
        for entry in await self.outbox.claim_batch(limit=50):
            await engine.handle(decode_durable_event(entry), context=context)
            await self.outbox.mark_processed(entry.id)


class TestToolCallRecordsGoThroughTheOutbox:
    async def test_a_pass_makes_at_most_three_awaited_writes_counting_audit_and_events(
        self, tools, user
    ) -> None:
        rig = _Rig(tools)
        outcome, _ = await rig.run(user, 6)
        assert outcome is not None and outcome.succeeded
        # Nothing reached the audit sink or the live bus on the turn's path.
        assert rig.audit.writes == 0 and rig.live.writes == 0
        # Every flush -- start, the pass, finish -- is run row + step batch + one outbox entry.
        per_flush = rig.writes_per_flush()
        assert len(per_flush) >= 3 and max(per_flush) <= 3, per_flush

    async def test_six_tool_calls_cost_what_one_does(self, tools, user) -> None:
        one, many = _Rig(tools), _Rig(tools)
        await one.run(user, 1)
        await many.run(user, 6)
        assert one.total == many.total
        assert many.outbox.writes == one.outbox.writes  # one entry per pass, however many calls

    async def test_every_call_is_audited_and_announced_once_the_outbox_drains(
        self, tools, user
    ) -> None:
        rig = _Rig(tools)
        _, context = await rig.run(user, 4)
        assert context.journal is None  # restored: the journal was the run's, not the caller's
        await rig.drain()
        rows = await rig.audit.query(actor=user.value, limit=100)
        assert len([r for r in rows if r.action == "tool.calculator"]) == 4
        assert rig.live.published_count == 4  # one ToolInvoked per call, replayed live

    async def test_without_a_record_sink_each_call_still_writes_directly(
        self, tools, user
    ) -> None:
        audit = _CountingAudit()
        registry = ToolRegistry(audit=audit)
        for name in tools.names():
            registry.register(tools.get(name))
        loop = AgenticExecutor(
            planner=None, executor=ExecutionEngine(tools=registry, max_parallel=4),
            runs=_CountingStore(),
        )
        context = ToolContext(user_id=user, correlation_id="c", deadline_s=30.0)
        await loop.run(
            _plan(3), context=context, max_iterations=0, deadline_s=30.0,
            budget=AgentBudget(max_iterations=0),
            run_context=AgentRunContext(
                user_id=user, agent_id="orchestrator", turn_id="t", correlation_id="c", goal="g",
            ),
        )
        assert audit.writes >= 3  # the legacy behaviour is unchanged where nothing opts in
