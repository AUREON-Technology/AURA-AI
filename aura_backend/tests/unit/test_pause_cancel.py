"""Cancelling a paused run, and the paused run not looking orphaned (AG-025)."""

from __future__ import annotations

import asyncio

from aura_core.api import agent_runs
from aura_core.execution.cancellation import RunCancellation
from aura_core.kernel import active_turns as at
from aura_core.kernel.active_turns import ActiveTurns


async def test_cancelling_a_run_by_id_wakes_its_paused_checkpoint() -> None:
    turns, cancellation = ActiveTurns(), RunCancellation()
    watch = cancellation.watch("u1", "run-1")
    woke: list[bool] = []

    async def turn() -> None:
        with turns.track("u1", "t1", kind="run"):
            turns.pause_user("u1")
            await turns.checkpoint("u1", "t1", wake=watch.wake)
            woke.append(True)

    task = asyncio.create_task(turn())
    await asyncio.sleep(0.05)
    assert not woke  # held by the pause
    await cancellation.request("u1", "run-1")
    await asyncio.wait_for(task, timeout=1.0)  # without the wake this sat for MAX_PAUSE_S
    assert woke == [True] and watch.cancelled
    await watch.close()


async def test_a_cancel_from_another_worker_wakes_it_too() -> None:
    from aura_core.llm.cache import InMemoryCache

    cache = InMemoryCache()
    here, there = RunCancellation(cache, poll_interval_s=0.02), RunCancellation(cache)
    watch = here.watch("u1", "run-1")
    await there.request("u1", "run-1")  # landed on a worker that does not run it
    await asyncio.wait_for(watch.wake.wait(), timeout=1.0)
    await watch.close()


def test_a_run_paused_for_the_longest_allowed_is_not_stale() -> None:
    """Nothing saves the run while it is held, so the limit is its usual silence plus the longest pause."""
    assert agent_runs.STALE_RUN_S >= 900 + at.MAX_PAUSE_S
