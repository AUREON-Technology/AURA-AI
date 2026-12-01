"""Background admin operations (audit A6, 2026-11-30): their state is shared through the cache, one
of a kind runs at a time, and a failure is recorded rather than lost."""

from __future__ import annotations

import asyncio

import pytest

from aura_core.api.admin_operations import AdminOperationTracker
from aura_core.llm.cache import InMemoryCache


async def _settle(tracker: AdminOperationTracker, operation_id: str) -> dict:
    for _ in range(200):
        operation = await tracker.get(operation_id)
        if operation is not None and operation.status != "running":
            return operation.as_dict()
        await asyncio.sleep(0.005)
    raise AssertionError("the operation did not finish")


@pytest.mark.anyio
async def test_an_operation_records_its_result_and_frees_its_kind() -> None:
    tracker = AdminOperationTracker(InMemoryCache())
    gate = asyncio.Event()

    async def work():
        await gate.wait()
        return {"pulled": "qwen"}

    first = await tracker.start("pull", target="qwen", started_by="ops", work=work)
    assert first is not None and first.status == "running"
    assert await tracker.start("pull", target="other", started_by="ops", work=work) is None, "one at a time"

    gate.set()
    assert (await _settle(tracker, first.id))["result"] == {"pulled": "qwen"}
    again = await tracker.start("pull", target="qwen", started_by="ops", work=work)
    assert again is not None, "the lock is released when it ends"


@pytest.mark.anyio
async def test_a_failure_is_recorded_with_its_error() -> None:
    tracker = AdminOperationTracker(InMemoryCache())

    async def work():
        raise RuntimeError("ollama is unreachable")

    operation = await tracker.start("pull", target="qwen", started_by="ops", work=work)
    settled = await _settle(tracker, operation.id)
    assert settled["status"] == "failed" and "unreachable" in settled["error"]


@pytest.mark.anyio
async def test_another_worker_sees_the_same_record() -> None:
    cache = InMemoryCache()
    here, there = AdminOperationTracker(cache), AdminOperationTracker(cache)

    async def work():
        return {"ok": True}

    operation = await here.start("rebuild", target="idx", started_by="ops", work=work)
    assert (await _settle(there, operation.id))["result"] == {"ok": True}
