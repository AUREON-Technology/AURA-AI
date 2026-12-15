"""An accepted task is a stored task, or the caller is told it was not accepted (WP-02, G-03, G-09).

``RedisCache.set`` swallows its own errors by design (a cache that is down degrades latency). The task
store used it for the record, so ``POST /agents/tasks`` could answer 202 for a task nobody had stored:
the queue later found no record and dropped it, and the caller polled a 404 for a task they had been
promised. Now the store writes with the cache's *strict* primitives (``compare_and_set`` / ``incr`` /
``append_capped`` raise on a backend failure), a failed write is ``503 task_store_unavailable`` with
``Retry-After``, nothing half-written is left behind, and the idempotency key is usable again once the
cache is back -- on its own, within a short lease, even if the release itself could not be written.

The cache here is the real in-memory adapter with a switch that makes writes fail the way Redis does:
the strict primitives raise, the best-effort ``set`` / ``delete`` quietly do nothing.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

pytest.importorskip("fastapi")

from fastapi.testclient import TestClient  # noqa: E402

from aura_core.domain.errors import DependencyUnavailableError  # noqa: E402
from aura_core.llm.cache import InMemoryCache  # noqa: E402
from aura_core.tasks.models import AgentTask, TaskStatus  # noqa: E402
from aura_core.tasks.store import AgentTaskStore, TaskStoreUnavailableError  # noqa: E402
from tests.unit.test_agent_task_gateway import AUTH_A, TASKS, _app, _submit, _wait  # noqa: E402


class FlakyCache(InMemoryCache):
    """Redis as it behaves when it is unreachable: strict operations raise, best-effort ones do nothing."""

    def __init__(self) -> None:
        super().__init__()
        self.down = False
        #: Fail the Nth strict write onward (1-based) instead of all of them: a failure half way.
        self.fail_from: int | None = None
        self._strict_writes = 0

    def _strict(self) -> None:
        self._strict_writes += 1
        if self.down or (self.fail_from is not None and self._strict_writes >= self.fail_from):
            raise ConnectionError("redis is unreachable")

    async def set(self, key, value, *, ttl_s=None):
        if self.down:
            return  # swallowed, as RedisCache.set does
        await super().set(key, value, ttl_s=ttl_s)

    async def delete(self, key):
        if self.down:
            return
        await super().delete(key)

    async def incr(self, key, *, ttl_s=None, amount=1):
        self._strict()
        return await super().incr(key, ttl_s=ttl_s, amount=amount)

    async def compare_and_set(self, key, expected, value, *, ttl_s=None):
        self._strict()
        return await super().compare_and_set(key, expected, value, ttl_s=ttl_s)


def _task(task_id="t1", owner="alice") -> AgentTask:
    now = datetime.now(timezone.utc)
    return AgentTask(
        id=task_id, owner=owner, goal="g", persona="orchestrator", status=TaskStatus.QUEUED, priority="normal",
        created_at=now, updated_at=now, heartbeat_at=now, attempts=1,
    )


def _run(coro):
    return asyncio.run(coro)


class TestTheStoreWritesStrictly:
    def test_a_stored_task_is_readable_with_its_spec_and_listing(self) -> None:
        cache = FlakyCache()
        store = AgentTaskStore(cache)

        async def go():
            await store.create(_task(), {"goal": "g"})
            return (
                await store.get("alice", "t1"), await store.spec("alice", "t1"),
                [t.id for t in await store.list_tasks("alice")],
            )

        record, spec, listed = _run(go())
        assert record is not None and record.id == "t1"
        assert spec == {"goal": "g"} and listed == ["t1"]

    def test_a_cache_that_is_down_is_an_error_not_a_silent_success(self) -> None:
        cache = FlakyCache()
        cache.down = True
        store = AgentTaskStore(cache)
        with pytest.raises(TaskStoreUnavailableError) as raised:
            _run(store.create(_task(), {"goal": "g"}))
        error = raised.value
        assert isinstance(error, DependencyUnavailableError)
        assert error.http_status == 503 and error.kind == "task_store_unavailable" and error.retryable
        assert error.retry_after >= 1

    def test_a_failure_part_way_leaves_no_half_written_task(self) -> None:
        """The record is written, then the index fails: the record is taken back, so nothing is stored
        that no list and no recovery sweep could ever find."""
        cache = FlakyCache()
        cache.fail_from = 3  # record (1), spec (2) written; the index counter (3) fails
        store = AgentTaskStore(cache)
        with pytest.raises(TaskStoreUnavailableError):
            _run(store.create(_task(), {"goal": "g"}))
        cache.fail_from = None
        assert _run(store.get("alice", "t1")) is None
        assert _run(store.spec("alice", "t1")) is None
        assert _run(store.list_tasks("alice")) == []

    def test_two_creates_of_one_id_do_not_overwrite_each_other(self) -> None:
        store = AgentTaskStore(FlakyCache())
        _run(store.create(_task(), {"goal": "first"}))
        with pytest.raises(Exception):
            _run(store.create(_task(), {"goal": "second"}))
        assert _run(store.spec("alice", "t1")) == {"goal": "first"}


class TestTheRouteAnswersHonestly:
    @pytest.fixture
    def flaky(self, container) -> FlakyCache:
        cache = FlakyCache()
        container.agent_task_store._cache = cache
        container.agent_task_store._index._cache = cache
        container.agent_task_store._all._cache = cache
        return cache

    def test_submit_is_503_with_retry_after_when_the_store_cannot_write(self, container, flaky) -> None:
        with TestClient(_app(container)) as client:
            flaky.down = True
            refused = _submit(client, "important work")
            assert refused.status_code == 503, refused.text
            assert refused.json()["error"] == "task_store_unavailable"
            assert refused.json()["retryable"] is True
            assert int(refused.headers["Retry-After"]) >= 1
            flaky.down = False
            assert client.get(TASKS, headers=AUTH_A).json()["tasks"] == [], "no task was accepted"

    def test_the_same_request_succeeds_once_the_store_is_back(self, container, flaky) -> None:
        with TestClient(_app(container)) as client:
            flaky.down = True
            first = _submit(client, "important work", client_request_id="req-1")
            assert first.status_code == 503
            flaky.down = False
            retry = _submit(client, "important work", client_request_id="req-1")
            assert retry.status_code == 202, retry.text
            done = _wait(client, retry.json()["task"]["id"], AUTH_A, {"succeeded", "failed"})
            assert done["status"] == "succeeded", done

    def test_a_key_whose_release_was_lost_does_not_stay_claimed_for_a_day(self, container, flaky) -> None:
        """While the cache is down the claim cannot be released (the delete is swallowed). The claim
        is a short lease, so it expires by itself; the old 24 h TTL left the caller locked out."""
        store = container.agent_task_store
        _run(store.claim_idempotency("alice", "create", "k"))
        keys = [k for k in flaky._data if k.endswith(":claim")]
        assert len(keys) == 1
        expires_at, _ = flaky._data[keys[0]]
        remaining = expires_at - flaky._time()
        assert 0 < remaining <= 300, f"a claim must be a short lease, not {remaining:.0f}s"
