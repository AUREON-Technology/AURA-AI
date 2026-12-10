"""Task-queue health is visible to an operator (KAN-198).

Real queue, real task store, real ``Metrics`` (a private Prometheus registry); the runner is the only
stand-in. Each outcome that used to leave only a log line -- a timeout, a restart that interrupted a
task, a cancel, an automatic retry, a dead letter -- must move a counter an alert can read.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from aura_core.adapters.runtime import FrozenClock
from aura_core.config.settings import AgentTaskSettings
from aura_core.llm.cache import InMemoryCache
from aura_core.observability.metrics import Metrics
from aura_core.tasks import AgentTask, AgentTaskQueue, AgentTaskStore, TaskOutcome, TaskStatus

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)


def _metrics():
    metrics = Metrics(enabled=True, namespace="t")  # a private registry per test: no shared counts
    if not metrics.enabled:
        pytest.skip("prometheus_client is not installed")
    return metrics


def sample(metrics, name: str, **labels) -> float:
    return metrics.registry.get_sample_value(f"t_{name}", labels) or 0.0


class Harness:
    def __init__(self, runner, **settings) -> None:
        self.clock = FrozenClock(T0)
        self.store = AgentTaskStore(InMemoryCache(max_entries=1000))
        self.metrics = _metrics()
        base = dict(max_concurrent=2, max_concurrent_per_user=2, heartbeat_s=0.2, stale_after_s=5.0)
        base.update(settings)
        self.queue = AgentTaskQueue(
            store=self.store, runner=runner, settings=AgentTaskSettings(**base),
            clock=self.clock, metrics=self.metrics)

    async def submit(self, *, owner: str = "u", status=TaskStatus.QUEUED, **fields) -> AgentTask:
        task = AgentTask(
            id=str(uuid.uuid4()), owner=owner, goal="g", persona="orchestrator", status=status,
            priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0, **fields)
        return await self.queue.submit(task, {"message": "g"})

    async def settle(self, *, advance: float = 0.0, rounds: int = 10) -> None:
        if advance:
            self.clock.advance(advance)
        for _ in range(rounds):
            self.queue.poke()
            await asyncio.sleep(0.02)


async def _ok(task, spec) -> TaskOutcome:
    return TaskOutcome(status=TaskStatus.SUCCEEDED, result={"message": "ok"})


class TestOutcomes:
    async def test_a_success_is_counted_with_no_error_kind(self) -> None:
        h = Harness(_ok)
        await h.queue.start()
        try:
            await h.submit()
            await h.settle()
            assert sample(h.metrics, "agent_tasks_total", status="succeeded", error_kind="") == 1
        finally:
            await h.queue.stop()

    async def test_a_timeout_is_counted_by_its_kind(self) -> None:
        async def slow(task, spec):
            await asyncio.sleep(30)

        h = Harness(slow, task_timeout_s=1.0)
        await h.queue.start()
        try:
            await h.submit()
            await h.settle(rounds=80)
            assert sample(h.metrics, "agent_tasks_total", status="failed", error_kind="timeout") == 1
        finally:
            await h.queue.stop()

    async def test_a_cancel_while_waiting_is_counted(self) -> None:
        gate = asyncio.Event()

        async def hold(task, spec):
            await gate.wait()
            return await _ok(task, spec)

        h = Harness(hold, max_concurrent=1, max_concurrent_per_user=1)
        await h.queue.start()
        try:
            await h.submit()
            waiting = await h.submit()
            await h.settle()
            await h.queue.cancel(await h.store.get("u", waiting.id))
            assert sample(h.metrics, "agent_tasks_total", status="cancelled", error_kind="") == 1
        finally:
            gate.set()
            await h.queue.stop()

    async def test_a_task_interrupted_by_a_restart_is_counted_as_interrupted(self) -> None:
        h = Harness(_ok)
        # A task another process was running, whose heartbeat stopped long ago.
        task = AgentTask(
            id=str(uuid.uuid4()), owner="u", goal="g", persona="orchestrator", status=TaskStatus.RUNNING,
            priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0, started_at=T0, attempts=1)
        await h.store.create(task, {"message": "g"})
        h.clock.advance(600)
        assert await h.queue.recover() == 1
        assert sample(h.metrics, "agent_tasks_total", status="failed", error_kind="interrupted") == 1

    async def test_a_queued_task_whose_record_vanished_is_counted_as_lost(self) -> None:
        """An evicted or expired record leaves nothing to mark failed. It used to leave one log line;
        it is now a counter an alert reads (WP-02, G-03): work the caller was promised, gone."""
        h = Harness(_ok, max_concurrent=1, max_concurrent_per_user=1)
        await h.queue.start()
        try:
            gate = asyncio.Event()

            async def hold(task, spec):
                await gate.wait()
                return await _ok(task, spec)

            h.queue._runner = hold
            await h.submit()  # takes the only place
            lost = await h.submit()  # waits behind it
            await h.settle()
            await h.store._cache.delete(h.store._record_key("u", lost.id))  # evicted
            gate.set()
            await h.settle(rounds=30)
            assert sample(h.metrics, "agent_tasks_total", status="failed", error_kind="lost") == 1
        finally:
            await h.queue.stop()

    async def test_a_dead_letter_is_counted(self) -> None:
        async def fail(task, spec):
            return TaskOutcome(status=TaskStatus.FAILED, error={
                "kind": "all_providers_failed", "message": "x", "retryable": True, "details": {}})

        h = Harness(fail, max_attempts=1)
        await h.queue.start()
        try:
            await h.submit(attempts=1)
            await h.settle()
            assert sample(h.metrics, "agent_tasks_dead_lettered_total") == 1
            assert sample(h.metrics, "agent_tasks_total", status="failed", error_kind="all_providers_failed") == 1
        finally:
            await h.queue.stop()

    async def test_an_automatic_retry_is_counted_and_the_final_result_once(self) -> None:
        runs = []

        async def flaky(task, spec):
            runs.append(1)
            if len(runs) == 1:
                return TaskOutcome(status=TaskStatus.FAILED, error={
                    "kind": "overloaded", "message": "x", "retryable": True, "details": {}})
            return await _ok(task, spec)

        h = Harness(flaky, auto_retry_attempts=2, auto_retry_base_s=10.0, auto_retry_max_s=100.0)
        await h.queue.start()
        try:
            await h.submit()
            await h.settle()
            await h.settle(advance=200)
            assert sample(h.metrics, "agent_task_retries_total", error_kind="overloaded") == 1
            assert sample(h.metrics, "agent_tasks_total", status="succeeded", error_kind="") == 1
            assert sample(h.metrics, "agent_tasks_total", status="failed", error_kind="overloaded") == 0, \
                "an attempt that was retried is not a failed task"
        finally:
            await h.queue.stop()

    async def test_an_unknown_error_kind_is_one_series_not_many(self) -> None:
        async def odd(task, spec):
            return TaskOutcome(status=TaskStatus.FAILED, error={
                "kind": "Some Free Text: user 123", "message": "x", "retryable": False, "details": {}})

        h = Harness(odd)
        await h.queue.start()
        try:
            await h.submit()
            await h.settle()
            assert sample(h.metrics, "agent_tasks_total", status="failed", error_kind="other") == 1
        finally:
            await h.queue.stop()


class TestWait:
    async def test_the_time_spent_waiting_is_observed(self) -> None:
        h = Harness(_ok)
        await h.queue.start()
        try:
            h.clock.advance(42)  # the task is created at T0 and only picked up 42 s later
            await h.submit()
            await h.settle()
            assert sample(h.metrics, "agent_task_queue_wait_seconds_count") == 1
            assert sample(h.metrics, "agent_task_queue_wait_seconds_sum") == pytest.approx(42, abs=1)
        finally:
            await h.queue.stop()


class TestFleetHealth:
    async def test_it_reports_the_whole_fleet_from_the_shared_store(self) -> None:
        h = Harness(_ok)
        # Tasks that belong to other workers: one waiting for 90 s, one running and silent.
        waiting = AgentTask(id="w", owner="a", goal="g", persona="p", status=TaskStatus.QUEUED,
                            priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0)
        silent = AgentTask(id="s", owner="b", goal="g", persona="p", status=TaskStatus.RUNNING,
                           priority="normal", created_at=T0, updated_at=T0, heartbeat_at=T0, started_at=T0)
        fresh = AgentTask(id="f", owner="c", goal="g", persona="p", status=TaskStatus.RUNNING,
                          priority="normal", created_at=T0, updated_at=T0,
                          heartbeat_at=T0 + timedelta(seconds=88), started_at=T0)
        for t in (waiting, silent, fresh):
            await h.store.create(t, {"message": "g"})
        h.clock.advance(90)
        health = await h.queue.fleet_health()
        assert health["queued"] == 1 and health["running"] == 2 and health["stale"] == 1
        assert health["oldest_queued_age_s"] == pytest.approx(90, abs=1)


class TestThroughTheContainer:
    """What an operator actually reads: ``/health/ready`` and ``/metrics``, on a real container."""

    def _container(self, monkeypatch):
        from aura_core.config import load_settings
        from aura_core.container import Container

        from aura_core.observability.metrics import reset_metrics

        reset_metrics()  # the singleton may have been built disabled (conftest turns metrics off)
        monkeypatch.setenv("AURA_AGENT_TASKS_ENABLED", "true")
        monkeypatch.setenv("AURA_METRICS_ENABLED", "true")
        container = Container(load_settings(refresh=True, validate=False))
        monkeypatch.delenv("AURA_AGENT_TASKS_ENABLED")
        return container

    async def test_readiness_carries_a_queue_health_entry_that_never_gates_it(self, monkeypatch) -> None:
        container = self._container(monkeypatch)
        assert container.task_queue is not None
        health = await container.health()
        queue = health["task_queue"]
        assert {"queued", "running", "stale", "oldest_queued_age_s"} <= set(queue)
        assert queue["queued"] == 0 and queue["oldest_queued_age_s"] == 0.0
        assert health["healthy"] is True

    async def test_the_scrape_shows_the_fleet_queue_and_the_new_series(self, monkeypatch) -> None:
        from aura_core.api.v3 import refresh_scrape_gauges

        container = self._container(monkeypatch)
        if not container.metrics.enabled:
            pytest.skip("prometheus_client is not installed")
        await container.task_queue._store.create(
            AgentTask(id="w", owner="a", goal="g", persona="p", status=TaskStatus.QUEUED, priority="normal",
                      created_at=T0, updated_at=T0, heartbeat_at=T0), {"message": "g"})
        await refresh_scrape_gauges(container)
        text = container.metrics.render().decode()
        assert "aura_agent_tasks_queued 1.0" in text
        assert "aura_agent_task_oldest_queued_age_seconds" in text
        assert "aura_agent_tasks_running 0.0" in text
        from aura_core.observability.metrics import reset_metrics

        reset_metrics()  # do not leave an enabled singleton for the next test


class TestPerWorkerAndExpiry:
    async def test_this_workers_own_counts_are_reported(self) -> None:
        gate = asyncio.Event()

        async def hold(task, spec):
            await gate.wait()
            return await _ok(task, spec)

        h = Harness(hold, max_concurrent=1, max_concurrent_per_user=1)
        await h.queue.start()
        try:
            await h.submit()
            await h.submit()
            await h.settle()
            assert sample(h.metrics, "agent_tasks_running_here") == 1
            assert sample(h.metrics, "agent_tasks_queued_here") == 1
        finally:
            gate.set()
            await h.queue.stop()

    async def test_a_task_whose_request_expired_is_counted_as_task_expired(self) -> None:
        gate = asyncio.Event()

        async def hold(task, spec):
            await gate.wait()
            return await _ok(task, spec)

        h = Harness(hold, max_concurrent=1, max_concurrent_per_user=1)
        await h.queue.start()
        try:
            await h.submit()  # holds the only place, so the next one waits
            waiting = await h.submit()
            await h.settle()
            # The waiting task's stored request outlives only its TTL: here it simply expires.
            await h.store._cache.delete(h.store._spec_key(waiting.owner, waiting.id))
            gate.set()
            await h.settle(rounds=30)
            seen = sample(h.metrics, "agent_tasks_total", status="failed", error_kind="task_expired")
            assert seen == 1, "the spec's TTL passing is a failure an operator must be able to see"
        finally:
            gate.set()
            await h.queue.stop()
