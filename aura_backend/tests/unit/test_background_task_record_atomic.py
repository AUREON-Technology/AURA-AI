"""A cancel from another worker cannot erase the result the running worker just wrote (AG-021).

``AgentTaskManager.cancel`` on a worker that does not run the task read the record, set
``cancel_requested`` and wrote the whole record back; if the running worker finished in between,
its ``succeeded`` record and result were replaced by a ``running`` one that was then never updated.
"""

from __future__ import annotations

import asyncio

from aura_core.agents.tasks import AgentTaskManager, TaskResult
from aura_core.llm.cache import InMemoryCache


class RacingCache(InMemoryCache):
    def __init__(self) -> None:
        super().__init__(max_entries=512)
        self.hook = None

    async def get(self, key):
        value = await super().get(key)
        if self.hook is not None and key.startswith("agent-task:v1:"):
            hook, self.hook = self.hook, None
            await hook()
        return value


async def test_a_cancel_flag_written_late_does_not_replace_a_finished_record() -> None:
    cache = RacingCache()
    runs, other = AgentTaskManager(cache, poll_s=60.0), AgentTaskManager(cache, poll_s=60.0)
    release = asyncio.Event()

    async def runner() -> TaskResult:
        await release.wait()
        return TaskResult(ok=True, text="the answer")

    task = await runs.submit(owner_id="alice", agent_id="research_agent", subtask="x", runner=runner)

    async def worker_finishes() -> None:
        release.set()
        await runs.drain()  # its final record is written

    cache.hook = worker_finishes  # fires right after the other worker's cancel() read the record
    await other.cancel("alice", task.id)
    got = await other.get("alice", task.id)
    assert got.status == "succeeded" and got.result == "the answer"
