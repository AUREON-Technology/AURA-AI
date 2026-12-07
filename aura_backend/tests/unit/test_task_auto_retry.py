"""The queue runs a task again on its own after a transient failure, and only then (KAN-192, opt-in).

Real queue over the real task store; the runner is the only stand-in. ``FrozenClock`` is the
queue's clock, so a backoff is waited out by advancing it, not by sleeping.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timezone
from typing import Callable

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.domain.side_effects import mark_side_effect
from aura_core.llm.cache import InMemoryCache
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _failure(kind: str, **details) -> TaskOutcome:
    return TaskOutcome(status=TaskStatus.FAILED, error={
        "kind": kind, "message": "x", "retryable": True, "details": details})


class Harness:
    def __init__(self, script: Callable[[int], object], *, auto: int = 2, **extra) -> None:
        self.clock = FrozenClock(T0)
        self.store = AgentTaskStore(InMemoryCache(max_entries=1000))
        self.runs = 0
        self.released: list[str] = []
        self.finished: list[str] = []
        self._script = script
        self.settings = AgentTaskSettings(
            max_concurrent=1, max_concurrent_per_user=1, heartbeat_s=0.2, stale_after_s=5.0,
            auto_retry_attempts=auto, auto_retry_base_s=10.0, auto_retry_max_s=100.0, **extra)

    async def _run(self, task: AgentTask, spec) -> TaskOutcome:
        self.runs += 1
        out = self._script(self.runs)
        if asyncio.iscoroutine(out):
            out = await out
        return out

    async def _release(self, r) -> None:
        self.released.append(r)

    async def _on_finished(self, task: AgentTask) -> None:
        self.finished.append(task.status)

    def queue(self) -> AgentTaskQueue:
        return AgentTaskQueue(store=self.store, runner=self._run, settings=self.settings,
                              clock=self.clock, on_finished=self._on_finished)

    async def submit(self, q: AgentTaskQueue) -> AgentTask:
        task = AgentTask(
            id=str(uuid.uuid4()), owner="u", goal="g", persona="orchestrator",
            status=TaskStatus.QUEUED, priority="normal", created_at=T0, updated_at=T0,
            heartbeat_at=T0, attempts=1)
        return await q.submit(task, {"message": "g"}, reservation="resv", release=self._release)

    async def get(self, task: AgentTask) -> AgentTask:
        return await self.store.get("u", task.id)

    async def settle(self, q: AgentTaskQueue, *, advance: float = 0.0, rounds: int = 10) -> None:
        if advance:
            self.clock.advance(advance)
        for _ in range(rounds):
            q.poke()
            await asyncio.sleep(0.02)


class TestAutoRetry:
    async def test_it_is_off_by_default(self) -> None:
        h = Harness(lambda n: _failure("all_providers_failed"), auto=0)
        q = h.queue(); await q.start()
        try:
            task = await h.submit(q)
            await h.settle(q)
            done = await h.get(task)
            assert done.status == TaskStatus.FAILED and h.runs == 1
        finally:
            await q.stop()

    async def test_a_transient_failure_is_run_again_after_a_backoff_and_can_succeed(self) -> None:
        h = Harness(lambda n: _failure("all_providers_failed") if n == 1
                    else TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"}))
        q = h.queue(); await q.start()
        try:
            task = await h.submit(q)
            await h.settle(q)
            waiting = await h.get(task)
            assert waiting.status == TaskStatus.QUEUED and h.runs == 1, "it waits, it does not spin"
            assert waiting.error is None and waiting.attempts == 2
            assert waiting.run_at is not None and waiting.run_at > T0
            assert h.released == [] and h.finished == [], "not finished, reservation still held"
            await h.settle(q, advance=200)
            done = await h.get(task)
            assert done.status == TaskStatus.SUCCEEDED and h.runs == 2
            assert h.finished == [TaskStatus.SUCCEEDED], "the finished hook fires once, at the end"
            assert h.released == [], "a success keeps its message used"
        finally:
            await q.stop()

    async def test_it_gives_up_after_its_bound_and_gives_the_reservation_back_once(self) -> None:
        h = Harness(lambda n: _failure("overloaded"), auto=2)
        q = h.queue(); await q.start()
        try:
            task = await h.submit(q)
            for _ in range(6):
                await h.settle(q, advance=200)
            done = await h.get(task)
            assert done.status == TaskStatus.FAILED and h.runs == 3  # 1 + 2 automatic
            assert done.error["kind"] == "overloaded"
            assert h.released == ["resv"] and h.finished == [TaskStatus.FAILED]
        finally:
            await q.stop()

    async def test_only_a_transient_kind_is_retried(self) -> None:
        for kind in ("timeout", "consent_required", "budget_exceeded", "internal_error"):
            h = Harness(lambda n, k=kind: _failure(k))
            q = h.queue(); await q.start()
            try:
                task = await h.submit(q)
                await h.settle(q, advance=200)
                assert (await h.get(task)).status == TaskStatus.FAILED and h.runs == 1, kind
            finally:
                await q.stop()

    async def test_a_task_that_changed_something_is_never_run_again(self) -> None:
        async def script(n: int) -> TaskOutcome:
            await mark_side_effect("git_push")
            return _failure("all_providers_failed")

        h = Harness(script)
        q = h.queue(); await q.start()
        try:
            task = await h.submit(q)
            await h.settle(q, advance=200)
            done = await h.get(task)
            assert done.status == TaskStatus.FAILED and h.runs == 1
            assert done.error["details"]["side_effects_ran"] is True
        finally:
            await q.stop()

    async def test_the_attempt_cap_still_wins(self) -> None:
        h = Harness(lambda n: _failure("overloaded"), auto=5, max_attempts=2)
        q = h.queue(); await q.start()
        try:
            task = await h.submit(q)
            for _ in range(6):
                await h.settle(q, advance=200)
            done = await h.get(task)
            assert h.runs == 2 and done.status == TaskStatus.FAILED
            assert done.error["details"]["dead_letter"] is True
        finally:
            await q.stop()


class TestBackoff:
    def test_it_doubles_is_capped_and_honours_retry_after(self) -> None:
        h = Harness(lambda n: None)
        q = h.queue()
        for n, (lo, hi) in {0: (8, 12), 1: (16, 24), 2: (32, 48), 3: (64, 96)}.items():
            for _ in range(20):
                assert lo <= q._backoff(n, None) <= hi
        assert all(q._backoff(10, None) <= 100 for _ in range(20)), "capped"
        assert q._backoff(0, 60) >= 60, "never sooner than the provider asked"
        assert q._backoff(0, "junk") <= 12


class TestARestartIsTransient:
    async def test_a_running_task_with_no_side_effects_is_handed_to_the_next_process(self) -> None:
        gate = asyncio.Event()

        async def script(n: int) -> TaskOutcome:
            if n == 1:
                await gate.wait()  # the first process is stopped while this runs
            return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"})

        h = Harness(script)
        first = h.queue(); await first.start()
        task = await h.submit(first)
        await h.settle(first, rounds=5)
        assert (await h.get(task)).status == TaskStatus.RUNNING
        await first.stop()  # the deploy
        held = await h.get(task)
        assert held.status == TaskStatus.QUEUED and held.orphaned and held.error is None
        assert h.released == [], "its reservation stays with the task"

        second = h.queue(); await second.start()
        try:
            await h.settle(second, advance=0, rounds=15)
            assert (await h.get(task)).status == TaskStatus.SUCCEEDED
        finally:
            await second.stop()
