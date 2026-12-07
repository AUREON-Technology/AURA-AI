"""The per-user tool share on the paths ``test_per_user_tool_concurrency.py`` does not reach (ADR-061).

Background delegation (whose user owns the child turn), cancellation while a call holds a slot,
timeouts, retried failures, and what a second worker process does to the aggregate limit.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json

import pytest

from aura_core.config import load_settings
from aura_core.container import Container
from aura_core.domain import ToolCall, ToolCallId
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.identifiers import UserId
from aura_core.domain.tools import ToolCategory, ToolSensitivity
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import tool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry
from tests.unit.test_autonomy_profile import ScriptedPlanner
from tests.unit.test_per_user_tool_concurrency import ALICE, BOB, _Probe, _call, _registry

pytestmark = pytest.mark.asyncio


def _bg_container(*, share: int) -> Container:
    base = load_settings(refresh=True, validate=False)
    settings = dataclasses.replace(
        base,
        reasoning=dataclasses.replace(base.reasoning, background_delegation_enabled=True),
        tools=dataclasses.replace(base.tools, user_max_parallel=min(share, base.tools.max_parallel)),
    )
    return Container(settings)


def _parent(user: UserId, n: int) -> ToolContext:
    return ToolContext(user_id=user, correlation_id=f"p-{user}-{n}", deadline_s=30.0, agent_id="orchestrator",
                       capabilities=(), delegation_depth=0, session_id=f"s-{user}-{n}", allowed_tools=None)


class TestBackgroundDelegationOwnership:
    async def _start(self, container, user: UserId, n: int) -> str:
        result, _ = await container.tools.execute(
            ToolCall(id=ToolCallId(f"d-{user}-{n}"), name="delegate_to_agent", arguments={
                "target_agent_id": "research_agent", "subtask": "look it up", "background": True}),
            _parent(user, n))
        assert result.ok, result.content
        return json.loads(result.content)["agent_task_id"]

    async def test_background_children_spend_their_owners_share_and_nobody_elses(self) -> None:
        container = _bg_container(share=1)
        await container.startup()
        probe = _Probe(hold_s=0.15)

        @tool("current_datetime", "Stands in for a tool the research agent is granted.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, timeout_s=5.0)
        async def probe_read(context: ToolContext) -> str:
            await probe.hold(str(context.user_id))
            return "ok"

        container.tools.register(probe_read, overwrite=True)
        container.kernel._deps.planner = ScriptedPlanner("current_datetime")
        assert container.tools._user_limit == 1

        started = {u: [await self._start(container, u, i) for i in range(3)] for u in (ALICE, BOB)}
        await container.agent_tasks.drain()

        # Each child ran as its owner: the probe records `context.user_id` of the *tool call*.
        assert set(probe.peak) == {"alice", "bob"}
        assert probe.peak == {"alice": 1, "bob": 1}, "three background children per user ran past a share of one"
        assert probe.total_peak == 2, "two users each holding their own share should run side by side"
        for user, ids in started.items():
            for task_id in ids:
                task = await container.agent_tasks.get(user.value, task_id)
                assert task.status == "succeeded", (user, task_id, task.status)
        # and a task id is not a capability: the other user cannot see it
        foreign = await container.agent_tasks.get(BOB.value, started[ALICE][0])
        assert foreign is None
        assert container.tools._user_slots == {}

    async def test_a_cancelled_background_child_gives_its_share_back(self) -> None:
        container = _bg_container(share=1)
        await container.startup()
        probe = _Probe(hold_s=5.0)  # long enough to be cancelled mid-tool

        @tool("current_datetime", "Stands in for a tool the research agent is granted.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, timeout_s=30.0)
        async def probe_read(context: ToolContext) -> str:
            await probe.hold(str(context.user_id))
            return "ok"

        container.tools.register(probe_read, overwrite=True)
        container.kernel._deps.planner = ScriptedPlanner("current_datetime")
        task_id = await self._start(container, ALICE, 0)
        for _ in range(100):
            if probe.now.get("alice"):
                break
            await asyncio.sleep(0.02)
        assert probe.now.get("alice") == 1 and container.tools.user_tools_in_flight(ALICE) == 1

        cancelled, _ = await container.tools.execute(
            ToolCall(id=ToolCallId("c"), name="cancel_agent_task", arguments={"agent_task_id": task_id}),
            _parent(ALICE, 0))
        assert cancelled.ok, cancelled.content
        await container.agent_tasks.drain()
        assert probe.now.get("alice") == 0
        assert container.tools.user_tools_in_flight(ALICE) == 0 and container.tools._user_slots == {}


class TestCancellationTimeoutAndRetries:
    async def test_cancelling_a_call_that_holds_its_slot_frees_the_share_and_the_pool(self) -> None:
        probe = _Probe(hold_s=5.0)
        registry = _registry(probe, pool=2, share=1)
        running = asyncio.create_task(_call(registry, ALICE, 0))
        await asyncio.sleep(0.05)
        assert probe.now["alice"] == 1
        running.cancel()
        with pytest.raises(asyncio.CancelledError):
            await running
        assert registry.user_tools_in_flight(ALICE) == 0 and registry._user_slots == {}
        # the shared slot is free too: both a new alice call and a bob call run at once
        probe.hold_s = 0.01
        results = await asyncio.wait_for(asyncio.gather(_call(registry, ALICE, 1), _call(registry, BOB, 0)), 2.0)
        assert all(r.ok for r, _ in results)

    async def test_a_call_that_times_out_frees_its_share(self) -> None:
        registry = ToolRegistry(policy=ToolPolicy(), max_parallel=2, user_max_parallel=1)

        @tool("sluggish", "Takes longer than its timeout.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, timeout_s=0.05)
        async def sluggish(context: ToolContext) -> str:
            await asyncio.sleep(1.0)
            return "late"

        registry.register(sluggish)
        ctx = ToolContext(user_id=ALICE, correlation_id="c", deadline_s=5.0)
        for i in range(3):  # a leaked share would make the second call wait forever
            result, _ = await asyncio.wait_for(
                registry.execute(ToolCall(id=ToolCallId(str(i)), name="sluggish", arguments={}), ctx), 2.0)
            assert not result.ok and result.error_kind == "tool_timeout"
        assert registry._user_slots == {}

    async def test_retried_failures_never_exceed_the_share_and_leave_nothing_behind(self) -> None:
        """The execution engine's retry of a failed read-only step calls ``execute`` again, so a
        retry is a new acquisition. Eight callers each retry a flaky tool three times."""
        peak = {"now": 0, "max": 0}
        attempts: dict[str, int] = {}
        registry = ToolRegistry(policy=ToolPolicy(), max_parallel=4, user_max_parallel=2)

        @tool("flaky", "Fails twice per caller, then succeeds.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, timeout_s=5.0)
        async def flaky(context: ToolContext) -> str:
            peak["now"] += 1
            peak["max"] = max(peak["max"], peak["now"])
            try:
                await asyncio.sleep(0.01)
                key = str(context.correlation_id)
                attempts[key] = attempts.get(key, 0) + 1
                if attempts[key] < 3:
                    raise ToolExecutionError("transient", tool="flaky")
                return "ok"
            finally:
                peak["now"] -= 1

        registry.register(flaky)

        async def caller(i: int) -> bool:
            ctx = ToolContext(user_id=ALICE, correlation_id=f"r{i}", deadline_s=5.0)
            for attempt in range(3):
                result, _ = await registry.execute(
                    ToolCall(id=ToolCallId(f"{i}-{attempt}"), name="flaky", arguments={}), ctx)
                if result.ok:
                    return True
            return False

        assert all(await asyncio.gather(*(caller(i) for i in range(8))))
        assert peak["max"] == 2
        assert registry._user_slots == {}


class TestMoreThanOneWorker:
    async def test_each_worker_process_enforces_its_own_share_so_the_aggregate_is_share_times_workers(self) -> None:
        """Documented, not hidden (ADR-061): two registries stand in for two worker processes."""
        probe = _Probe(hold_s=0.1)
        worker_a, worker_b = _registry(probe, pool=4, share=2), _registry(probe, pool=4, share=2)
        await asyncio.gather(*(_call(w, ALICE, i) for i in range(6) for w in (worker_a, worker_b)))
        assert probe.peak["alice"] == 4, "2 workers x a share of 2"
