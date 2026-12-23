"""Queueing a task again is compare-and-set on its status (FR-AG-02; AG-103, AG-111).

Approve and retry read a task, check its status, then queue it. Without a key, two requests could
both pass the check and both queue it; a cancel landing in between was overwritten. Now the write
happens only if the stored record is still the one that was read, and the loser gets 409.
Real queue and store (in-memory cache), two queue instances sharing one cache.
"""

from __future__ import annotations

import asyncio
import uuid

import pytest

from aura_core.tasks import AgentTask, AgentTaskQueue, TaskStateMovedError, TaskStatus
from tests.unit.test_agent_task_queue import Harness


@pytest.fixture
async def harness():
    """A harness whose queues are stopped afterwards: ``requeue`` starts the queue's loop and
    heartbeat, and a task left parked on the runner's gate would outlive the test."""
    h = Harness()
    h.extra: list[AgentTaskQueue] = []
    yield h
    for queue in (h.queue, *h.extra):
        await queue.stop()


def _failed(h: Harness) -> AgentTask:
    now = h.clock.now()
    return AgentTask(id=str(uuid.uuid4()), owner="u", goal="again", persona="orchestrator",
                     status=TaskStatus.FAILED, priority="normal", created_at=now, updated_at=now,
                     attempts=1, error={"kind": "interrupted", "retryable": True, "message": "x", "details": {}})


def _second_queue(h: Harness) -> AgentTaskQueue:
    queue = AgentTaskQueue(store=h.store, runner=h._run, settings=h.settings, clock=h.clock)
    h.extra.append(queue)
    return queue


def _again(task: AgentTask) -> AgentTask:
    return task.with_(status=TaskStatus.QUEUED, attempts=task.attempts + 1, error=None)


@pytest.mark.asyncio
async def test_two_concurrent_retries_queue_the_task_once_and_the_other_gets_409(harness: Harness) -> None:
    h = harness
    other = _second_queue(h)
    task = _failed(h)
    await h.store.create(task, {"message": "again"})
    outcomes = await asyncio.gather(
        h.queue.requeue(_again(task), {"message": "again"}, expected_status=TaskStatus.FAILED),
        other.requeue(_again(task), {"message": "again"}, expected_status=TaskStatus.FAILED),
        return_exceptions=True,
    )
    assert [isinstance(o, TaskStateMovedError) for o in outcomes].count(True) == 1
    assert [isinstance(o, AgentTask) for o in outcomes].count(True) == 1
    assert (await h.store.get("u", task.id)).attempts == 2  # one new attempt, not two
    assert sum(q.owns(task.id) for q in (h.queue, other)) == 1


@pytest.mark.asyncio
async def test_a_cancel_that_lands_first_is_not_overwritten(harness: Harness) -> None:
    h = harness
    task = _failed(h)
    await h.store.create(task, {"message": "again"})
    stale_read = await h.store.get("u", task.id)  # the route read the task as failed...
    await h.store.save(stale_read.with_(status=TaskStatus.CANCELLED))  # ...then it was cancelled
    with pytest.raises(TaskStateMovedError) as moved:
        await h.queue.requeue(_again(stale_read), {"message": "again"}, expected_status=TaskStatus.FAILED)
    assert moved.value.http_status == 409
    assert (await h.store.get("u", task.id)).status == TaskStatus.CANCELLED
    assert not h.queue.owns(task.id), "a refused requeue must not leave the task pending"


@pytest.mark.asyncio
async def test_without_an_expectation_requeue_behaves_as_before(harness: Harness) -> None:
    h = harness
    task = _failed(h)
    await h.store.create(task, {"message": "again"})
    await h.queue.requeue(_again(task), {"message": "again"})
    assert (await h.store.get("u", task.id)).status == TaskStatus.QUEUED


@pytest.mark.asyncio
async def test_two_approves_in_one_process_keep_the_winner_queued_with_its_own_spec(harness: Harness) -> None:
    """Review of #595 (2026-12-21): both requests on the same queue. The loser used to replace the
    winner's queue entry, pop it on failure (leaving a 'queued' task nothing dispatched) and write
    its own spec, approvals included, before losing the compare-and-set."""
    h = harness
    task = _failed(h)
    await h.store.create(task, {"message": "again"})
    outcomes = await asyncio.gather(
        h.queue.requeue(_again(task), {"message": "again", "approval_ids": ["first"]},
                        expected_status=TaskStatus.FAILED),
        h.queue.requeue(_again(task), {"message": "again", "approval_ids": ["second"]},
                        expected_status=TaskStatus.FAILED),
        return_exceptions=True,
    )
    winners = [o for o in outcomes if isinstance(o, AgentTask)]
    assert len(winners) == 1 and [isinstance(o, TaskStateMovedError) for o in outcomes].count(True) == 1
    assert h.queue.owns(task.id), "the winner's entry must still be queued"
    won = "first" if isinstance(outcomes[0], AgentTask) else "second"
    spec = await h.store.spec("u", task.id)
    assert spec["approval_ids"] == [won]
