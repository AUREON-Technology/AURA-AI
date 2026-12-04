"""One user cannot fill the shared tool pool (audit problem 8, ADR-061).

``ToolRegistry`` has one semaphore per worker (``AURA_TOOLS_MAX_PARALLEL``, 4). Before this, a user
with a burst of slow calls held every slot and everyone else waited. ``AURA_TOOLS_USER_MAX_PARALLEL``
gives each user a share of the pool: calls past the share wait *without* holding a pool slot.

Every path runs its tools through ``ToolRegistry.execute``, so the share is tested there and then
once more through the kernel's ``run`` and ``stream`` and through delegation.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace

import pytest

from aura_core.config.settings import ToolSettings
from aura_core.domain.identifiers import ToolCallId, UserId
from aura_core.domain.messages import ToolCall
from aura_core.domain.tools import NESTED_DISPATCH_TAG, ToolCategory, ToolSensitivity
from aura_core.kernel import TurnRequest
from aura_core.ports.runtime import ToolContext
from aura_core.tools.base import tool
from aura_core.tools.policy import ToolPolicy
from aura_core.tools.registry import ToolRegistry
from tests.unit.test_autonomy_profile import ScriptedPlanner

ALICE, BOB = UserId("alice"), UserId("bob")


class _Probe:
    """Counts how many calls are inside the tool at once, per user and overall."""

    def __init__(self, hold_s: float = 0.05) -> None:
        self.hold_s = hold_s
        self.now: dict[str, int] = {}
        self.peak: dict[str, int] = {}
        self.total_now = 0
        self.total_peak = 0

    async def hold(self, user: str) -> None:
        self.now[user] = self.now.get(user, 0) + 1
        self.total_now += 1
        self.peak[user] = max(self.peak.get(user, 0), self.now[user])
        self.total_peak = max(self.total_peak, self.total_now)
        try:
            await asyncio.sleep(self.hold_s)
        finally:
            self.now[user] -= 1
            self.total_now -= 1


def _registry(probe: _Probe, *, pool: int = 4, share: int = 0, hold: bool = True) -> ToolRegistry:
    registry = ToolRegistry(policy=ToolPolicy(), max_parallel=pool, user_max_parallel=share)

    @tool("probe_read", "Holds a slot for a moment.", category=ToolCategory.UTILITY,
          sensitivity=ToolSensitivity.PUBLIC, timeout_s=5.0)
    async def probe_read(context: ToolContext) -> str:
        await probe.hold(str(context.user_id))
        return "ok"

    registry.register(probe_read)
    return registry


def _call(registry: ToolRegistry, user: UserId, n: int = 0):
    ctx = ToolContext(user_id=user, correlation_id=f"c-{user}-{n}", deadline_s=10.0)
    return registry.execute(ToolCall(id=ToolCallId(f"{user}-{n}"), name="probe_read", arguments={}), ctx)


class TestTheShare:
    async def test_without_a_share_one_user_can_take_the_whole_pool(self) -> None:
        """The behaviour before this change, and still the default (0 = off)."""
        probe = _Probe()
        registry = _registry(probe, pool=4, share=0)
        results = await asyncio.gather(*(_call(registry, ALICE, i) for i in range(8)))
        assert all(r.ok for r, _ in results)
        assert probe.peak["alice"] == 4

    async def test_a_user_never_runs_more_calls_at_once_than_their_share(self) -> None:
        probe = _Probe()
        registry = _registry(probe, pool=4, share=2)
        results = await asyncio.gather(*(_call(registry, ALICE, i) for i in range(10)))
        assert all(r.ok for r, _ in results), "calls over the share must wait, not fail"
        assert probe.peak["alice"] == 2

    async def test_a_burst_from_one_user_leaves_the_rest_of_the_pool_to_others(self) -> None:
        probe = _Probe(hold_s=0.3)
        registry = _registry(probe, pool=4, share=2)
        flood = [asyncio.create_task(_call(registry, ALICE, i)) for i in range(8)]
        await asyncio.sleep(0.05)  # alice is now running 2 and holding 6 waiters
        started = asyncio.get_running_loop().time()
        result, _ = await _call(registry, BOB)
        waited = asyncio.get_running_loop().time() - started
        assert result.ok
        assert waited < 0.45, f"bob queued behind alice's burst ({waited:.2f}s)"
        await asyncio.gather(*flood)

    async def test_the_same_burst_starves_others_without_a_share(self) -> None:
        """The control for the test above: without a share, bob waits for alice's calls."""
        probe = _Probe(hold_s=0.3)
        registry = _registry(probe, pool=2, share=0)
        flood = [asyncio.create_task(_call(registry, ALICE, i)) for i in range(6)]
        await asyncio.sleep(0.05)
        started = asyncio.get_running_loop().time()
        await _call(registry, BOB)
        assert asyncio.get_running_loop().time() - started >= 0.55
        await asyncio.gather(*flood)

    async def test_each_user_gets_their_own_share(self) -> None:
        probe = _Probe()
        registry = _registry(probe, pool=4, share=2)
        await asyncio.gather(*(_call(registry, u, i) for i in range(6) for u in (ALICE, BOB)))
        assert probe.peak == {"alice": 2, "bob": 2}
        assert probe.total_peak == 4, "two users sharing a pool of four should fill it"

    async def test_a_share_larger_than_the_pool_is_capped_to_the_pool(self) -> None:
        probe = _Probe()
        registry = _registry(probe, pool=2, share=9)
        await asyncio.gather(*(_call(registry, ALICE, i) for i in range(6)))
        assert probe.peak["alice"] == 2


class TestNoLeaks:
    async def test_idle_users_leave_nothing_behind(self) -> None:
        probe = _Probe()
        registry = _registry(probe, pool=4, share=2)
        await asyncio.gather(*(_call(registry, UserId(f"u{i}"), 0) for i in range(20)))
        assert registry._user_slots == {}

    async def test_a_cancelled_waiter_gives_back_its_place(self) -> None:
        probe = _Probe(hold_s=0.2)
        registry = _registry(probe, pool=4, share=1)
        running = asyncio.create_task(_call(registry, ALICE, 0))
        await asyncio.sleep(0.02)
        waiter = asyncio.create_task(_call(registry, ALICE, 1))
        await asyncio.sleep(0.02)
        assert registry.user_tools_in_flight(ALICE) == 2
        waiter.cancel()
        with pytest.raises(asyncio.CancelledError):
            await waiter
        assert registry.user_tools_in_flight(ALICE) == 1
        await running
        assert registry.user_tools_in_flight(ALICE) == 0 and registry._user_slots == {}
        # and the share still works for the next call
        result, _ = await _call(registry, ALICE, 2)
        assert result.ok

    async def test_a_failing_tool_releases_the_share(self) -> None:
        registry = ToolRegistry(policy=ToolPolicy(), max_parallel=2, user_max_parallel=1)

        @tool("boom", "Always fails.", category=ToolCategory.UTILITY, sensitivity=ToolSensitivity.PUBLIC)
        async def boom(context: ToolContext) -> str:
            raise RuntimeError("nope")

        registry.register(boom)
        ctx = ToolContext(user_id=ALICE, correlation_id="c", deadline_s=5.0)
        for i in range(3):  # a leaked slot would hang the second call
            result, _ = await asyncio.wait_for(
                registry.execute(ToolCall(id=ToolCallId(str(i)), name="boom", arguments={}), ctx), 2.0)
            assert not result.ok
        assert registry._user_slots == {}


class TestDelegation:
    async def test_a_delegating_tool_does_not_hold_a_share_while_its_children_run(self) -> None:
        """A delegation tool (``NESTED_DISPATCH_TAG``) dispatches more calls through this registry.
        If it held the user's only slot, its own child could never start."""
        probe = _Probe()
        registry = _registry(probe, pool=4, share=1)

        @tool("fan_out", "Runs two children through the same registry.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, tags=(NESTED_DISPATCH_TAG,), timeout_s=5.0)
        async def fan_out(context: ToolContext) -> str:
            outcomes = await asyncio.gather(_call(registry, context.user_id, 1), _call(registry, context.user_id, 2))
            return "ok" if all(r.ok for r, _ in outcomes) else "failed"

        registry.register(fan_out)
        ctx = ToolContext(user_id=ALICE, correlation_id="c", deadline_s=10.0)
        result, _ = await asyncio.wait_for(
            registry.execute(ToolCall(id=ToolCallId("p"), name="fan_out", arguments={}), ctx), 3.0)
        assert result.ok and result.content == "ok"

    async def test_children_of_a_delegation_count_against_the_same_user(self) -> None:
        probe = _Probe()
        registry = _registry(probe, pool=4, share=2)

        @tool("fan_out", "Runs six children through the same registry.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, tags=(NESTED_DISPATCH_TAG,), timeout_s=5.0)
        async def fan_out(context: ToolContext) -> str:
            await asyncio.gather(*(_call(registry, context.user_id, i) for i in range(6)))
            return "ok"

        registry.register(fan_out)
        ctx = ToolContext(user_id=ALICE, correlation_id="c", deadline_s=10.0)
        # two parents at once, twelve children: the user's share still caps them at two
        await asyncio.gather(*(registry.execute(
            ToolCall(id=ToolCallId(f"p{i}"), name="fan_out", arguments={}), ctx) for i in range(2)))
        assert probe.peak["alice"] == 2

    async def test_a_sub_turn_through_the_real_delegate_tool_is_counted_for_the_user(self, container) -> None:
        """The production ``delegate_to_agent`` runs the kernel again; its tools hit this registry
        with the parent's ``user_id``."""
        await container.startup()
        probe = _Probe()
        container.tools._user_limit = 1

        @tool("probe_read", "Holds a slot for a moment.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, timeout_s=5.0)
        async def probe_read(context: ToolContext) -> str:
            await probe.hold(str(context.user_id))
            return "ok"

        container.tools.register(probe_read, overwrite=True)
        container.kernel._deps.planner = ScriptedPlanner("probe_read")
        child = TurnRequest(message="look it up", user_id=ALICE, delegation_depth=1, session_id=None)
        await asyncio.gather(*(container.kernel.run(child) for _ in range(3)))
        assert probe.peak["alice"] == 1


class TestKernelPaths:
    """``/chat`` is ``kernel.run``, ``/chat/stream`` is ``kernel.stream``, a background task runs
    ``kernel.run`` too; all reach the registry with the caller's ``user_id``."""

    async def _rig(self, container, share: int) -> _Probe:
        await container.startup()
        probe = _Probe(hold_s=0.15)
        container.tools._user_limit = share

        @tool("probe_read", "Holds a slot for a moment.", category=ToolCategory.UTILITY,
              sensitivity=ToolSensitivity.PUBLIC, timeout_s=5.0)
        async def probe_read(context: ToolContext) -> str:
            await probe.hold(str(context.user_id))
            return "ok"

        container.tools.register(probe_read, overwrite=True)
        container.kernel._deps.planner = ScriptedPlanner("probe_read")
        return probe

    async def test_run_and_stream_share_one_limit(self, container) -> None:
        probe = await self._rig(container, share=2)

        async def streamed() -> None:
            async for _ in container.kernel.stream(TurnRequest(message="look it up", user_id=ALICE)):
                pass

        await asyncio.gather(
            *(container.kernel.run(TurnRequest(message="look it up", user_id=ALICE)) for _ in range(3)),
            *(streamed() for _ in range(3)),
        )
        assert probe.peak["alice"] == 2, "six turns, three of them streamed, must share one limit of two"

    async def test_two_users_through_the_kernel_are_limited_separately(self, container) -> None:
        probe = await self._rig(container, share=1)
        await asyncio.gather(*(
            container.kernel.run(TurnRequest(message="look it up", user_id=u)) for u in (ALICE, BOB) for _ in range(3)))
        assert probe.peak == {"alice": 1, "bob": 1}
        assert probe.total_peak == 2

    async def test_another_persona_does_not_open_a_second_allowance(self, container) -> None:
        """The share is keyed on the user, not on the persona that asked."""
        probe = await self._rig(container, share=1)
        await asyncio.gather(*(
            container.kernel.run(TurnRequest(message="look it up", user_id=ALICE, agent=agent))
            for agent in ("orchestrator", "research_agent", "finance_advisor", "task_manager")))
        assert probe.peak["alice"] == 1


class TestConfiguration:
    def test_off_by_default_and_read_from_the_environment(self, monkeypatch) -> None:
        assert ToolSettings().user_max_parallel == 0
        from aura_core.config.settings import load_settings

        monkeypatch.setenv("AURA_TOOLS_USER_MAX_PARALLEL", "2")
        try:
            assert load_settings(refresh=True).tools.user_max_parallel == 2
        finally:
            monkeypatch.undo()
            load_settings(refresh=True)

    def test_a_share_larger_than_the_pool_is_a_configuration_error(self, monkeypatch) -> None:
        from aura_core.config.settings import load_settings

        monkeypatch.setenv("AURA_TOOLS_MAX_PARALLEL", "2")
        monkeypatch.setenv("AURA_TOOLS_USER_MAX_PARALLEL", "3")
        try:
            with pytest.raises(Exception) as raised:
                load_settings(refresh=True)
            assert "USER_MAX_PARALLEL" in str(getattr(raised.value, "details", raised.value))
        finally:
            monkeypatch.undo()
            load_settings(refresh=True)  # do not leave this test's environment cached

    def test_the_container_hands_the_setting_to_the_registry(self, container) -> None:
        wired = replace(container.settings.tools, user_max_parallel=2)
        assert wired.user_max_parallel == 2
        assert container.tools._user_limit == container.settings.tools.user_max_parallel == 0
