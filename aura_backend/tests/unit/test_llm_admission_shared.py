"""Shared LLM admission (evaluation R6, ADR-075 exit criterion 1).

Two ``AdmissionController`` instances over one cache stand in for two gateway processes (or
replicas). Each holds slot leases in the cache; the sum they hold never exceeds the group's cap; an
idle process gives its slots back instead of stranding them; a crashed holder's leases lapse; a
cache outage falls back to the old per-process split. Every timing runs on a ``FrozenClock`` that the
cache also reads, and the pump is driven by hand with ``sync_shared`` except where the test is about
the background pump itself.
"""

from __future__ import annotations

import asyncio

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import LLMSettings
from aura_core.llm.admission import AdmissionController, PoolLimits, SharedSlots
from aura_core.llm.cache import InMemoryCache
from aura_core.llm.registry import admission_limits_from_settings


async def _settle(rounds: int = 10) -> None:
    for _ in range(rounds):
        await asyncio.sleep(0)


def _cache(clock: FrozenClock) -> InMemoryCache:
    return InMemoryCache(time_source=lambda: clock.now().timestamp())


def _process(cache, clock: FrozenClock, owner: str, *, cap: int = 2, divisor: int = 1,
             pump: bool = False) -> AdmissionController:
    return AdmissionController(
        {"g": PoolLimits(max_concurrent=cap)},
        clock=clock.monotonic,
        shared=SharedSlots(cache, owner=owner, wall=lambda: clock.now().timestamp(), lease_ttl_s=60),
        fallback_divisor=divisor,
        start_pump=pump,
    )


class TestSharedCap:
    async def test_two_processes_together_never_exceed_the_cap(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        a, b = _process(cache, clock, "a"), _process(cache, clock, "b")

        first = [asyncio.create_task(a.acquire("g")) for _ in range(2)]
        await _settle()
        assert a.queued("g") == 2  # no slot is held yet: the first acquire waits for the pump
        await a.sync_shared()
        await _settle()
        held_by_a = [t.result() for t in first]
        assert a.inflight("g") == 2

        late = asyncio.create_task(b.acquire("g"))
        await _settle()
        await b.sync_shared()
        await _settle()
        assert not late.done() and b.queued("g") == 1  # both slots are a's

        a.release(held_by_a[0])
        await a.sync_shared()  # a gives back the slot it no longer needs
        await b.sync_shared()
        await _settle()
        assert late.done()
        assert a.inflight("g") + b.inflight("g") == 2
        a.release(held_by_a[1])
        b.release(late.result())

    async def test_a_process_with_spare_slots_admits_without_waiting(self) -> None:
        clock = FrozenClock()
        a = _process(_cache(clock), clock, "a")
        first = asyncio.create_task(a.acquire("g"))
        await _settle()
        await a.sync_shared()
        await _settle()
        a.release(first.result())
        # Released but not yet given back: the next request takes the held slot at once.
        again = await asyncio.wait_for(a.acquire("g"), timeout=1)
        a.release(again)

    async def test_an_idle_process_gives_its_slots_back(self) -> None:
        # The stranding the static per-worker split causes: an idle worker keeping capacity a busy
        # one is queueing for.
        clock = FrozenClock()
        cache = _cache(clock)
        a = _process(cache, clock, "a")
        tasks = [asyncio.create_task(a.acquire("g")) for _ in range(2)]
        await _settle()
        await a.sync_shared()
        await _settle()
        for t in tasks:
            a.release(t.result())
        await a.sync_shared()
        assert a.shared_held("g") == 0
        assert await cache.get_many([f"llm:admission:g:slot:{i}" for i in range(2)]) == {}


class TestLeases:
    async def test_a_crashed_holders_slots_lapse(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        a, b = _process(cache, clock, "a"), _process(cache, clock, "b")
        stuck = [asyncio.create_task(a.acquire("g")) for _ in range(2)]
        await _settle()
        await a.sync_shared()  # a takes both, then "crashes": it never refreshes again
        await _settle()
        assert all(t.done() for t in stuck)

        clock.advance(61)
        waiting = asyncio.create_task(b.acquire("g"))
        await _settle()
        await b.sync_shared()
        await _settle()
        assert waiting.done()
        b.release(waiting.result())

    async def test_refreshing_keeps_the_slots(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        a, b = _process(cache, clock, "a", cap=1), _process(cache, clock, "b", cap=1)
        held = asyncio.create_task(a.acquire("g"))
        await _settle()
        await a.sync_shared()
        for _ in range(4):  # 120 s, twice the TTL, refreshed every 30 s
            clock.advance(30)
            await a.sync_shared()
        waiting = asyncio.create_task(b.acquire("g"))
        await _settle()
        await b.sync_shared()
        await _settle()
        assert not waiting.done()
        waiting.cancel()
        await _settle()
        a.release(held.result())

    async def test_a_lost_lease_shrinks_local_capacity(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        a, b = _process(cache, clock, "a", cap=1), _process(cache, clock, "b", cap=1)
        first = asyncio.create_task(a.acquire("g"))
        await _settle()
        await a.sync_shared()
        await _settle()
        a.release(first.result())  # the slot stays held until a's next sync; a stalls before it

        clock.advance(61)
        taken = asyncio.create_task(b.acquire("g"))
        await _settle()
        await b.sync_shared()
        await _settle()
        assert taken.done()

        await a.sync_shared()  # a's refresh finds the slot gone
        assert a.shared_held("g") == 0
        blocked = asyncio.create_task(a.acquire("g"))
        await _settle()
        await a.sync_shared()
        await _settle()
        assert not blocked.done()
        blocked.cancel()
        await _settle()
        b.release(taken.result())


class TestFailOpen:
    async def test_a_cache_outage_falls_back_to_the_divided_share(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        a = _process(cache, clock, "a", cap=4, divisor=2)

        async def down(*_args, **_kwargs):
            raise ConnectionError("redis down")

        cache.compare_and_set = down  # type: ignore[method-assign]
        tasks = [asyncio.create_task(a.acquire("g")) for _ in range(3)]
        await _settle()
        await a.sync_shared()
        await _settle()
        assert a.shared_degraded("g") is True
        assert sum(t.done() for t in tasks) == 2  # 4 // 2: the pre-R6 per-process share
        assert a.snapshot()["g"]["shared_degraded"] is True

        del cache.compare_and_set  # Redis is back
        for t in [t for t in tasks if t.done()]:
            a.release(t.result())
        await a.sync_shared()
        await _settle()
        assert a.shared_degraded("g") is False
        assert all(t.done() for t in tasks)
        a.release(tasks[2].result())


class TestPump:
    async def test_the_background_pump_admits_without_a_manual_sync(self) -> None:
        clock = FrozenClock()
        a = _process(_cache(clock), clock, "a", pump=True)
        try:
            ticket = await asyncio.wait_for(a.acquire("g"), timeout=2)
            a.release(ticket)
        finally:
            await a.close()

    async def test_close_gives_every_slot_back(self) -> None:
        clock = FrozenClock()
        cache = _cache(clock)
        a = _process(cache, clock, "a", pump=True)
        ticket = await asyncio.wait_for(a.acquire("g"), timeout=2)
        a.release(ticket)
        await a.close()
        assert await cache.get_many([f"llm:admission:g:slot:{i}" for i in range(2)]) == {}


class TestUnchangedWhenOff:
    async def test_without_shared_slots_the_cap_is_local(self, clock) -> None:
        ctl = AdmissionController({"g": PoolLimits(max_concurrent=2)}, clock=clock.monotonic)
        one = await asyncio.wait_for(ctl.acquire("g"), timeout=1)
        two = await asyncio.wait_for(ctl.acquire("g"), timeout=1)
        assert ctl.inflight("g") == 2
        assert "shared_held" not in ctl.snapshot()["g"]
        ctl.release(one)
        ctl.release(two)


class TestSettings:
    def test_shared_admission_is_off_by_default(self, monkeypatch) -> None:
        monkeypatch.delenv("AURA_LLM_ADMISSION_SHARED", raising=False)
        assert LLMSettings.from_env().admission_shared is False
        monkeypatch.setenv("AURA_LLM_ADMISSION_SHARED", "true")
        assert LLMSettings.from_env().admission_shared is True

    def test_a_shared_cap_is_not_divided_across_workers(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_LLM_PROVIDERS", "p")
        monkeypatch.setenv("AURA_PROVIDER_P_KIND", "echo")
        monkeypatch.setenv("AURA_PROVIDER_P_MAX_CONCURRENCY", "8")
        monkeypatch.setenv("AURA_LLM_ADMISSION_PROCESSES", "4")
        settings = LLMSettings.from_env()
        assert admission_limits_from_settings(settings, shared=False)["p"].max_concurrent == 2
        assert admission_limits_from_settings(settings, shared=True)["p"].max_concurrent == 8


class _SharedMemoryCache(InMemoryCache):
    """Stands in for Redis: one cache the "processes" in a test share."""

    shared_across_processes = True


def _with_shared_setting(container, on: bool):
    from dataclasses import replace

    container.settings = replace(
        container.settings, llm=replace(container.settings.llm, admission_shared=on),
    )


class TestWiring:
    def test_off_by_default_builds_no_shared_slots(self, container) -> None:
        assert container._build_shared_admission() is None
        assert container.router.admission.shared_held("anything") == 0

    def test_on_over_a_per_process_cache_stays_per_process(self, container, caplog) -> None:
        _with_shared_setting(container, True)
        assert container._build_shared_admission() is None  # an in-memory cache is one process's
        assert "not shared across processes" in caplog.text

    def test_on_over_a_shared_cache_builds_slots_named_for_replica_and_process(self, container) -> None:
        import os

        _with_shared_setting(container, True)
        container.cache_backend = _SharedMemoryCache()
        slots = container._build_shared_admission()
        assert isinstance(slots, SharedSlots)
        assert slots._owner == f"{container.settings.release.replica_id}:{os.getpid()}"

    def test_the_router_hands_the_slots_to_its_controller(self) -> None:
        from aura_core.llm.providers.echo import EchoProvider
        from aura_core.llm.router import ProviderRouter

        slots = SharedSlots(_SharedMemoryCache(), owner="x")
        router = ProviderRouter([EchoProvider()], admission_shared=slots, admission_fallback_divisor=4)
        assert router.admission._shared is slots
        assert router.admission._fallback_divisor == 4

    async def test_shutdown_gives_the_slots_back(self, container) -> None:
        cache = _SharedMemoryCache()
        slots = SharedSlots(cache, owner="x")
        await slots.take("g", capacity=2, want=2)
        container.router.admission._shared = slots
        await container.shutdown()
        assert slots.held("g") == 0
        assert await cache.get_many([f"llm:admission:g:slot:{i}" for i in range(2)]) == {}
