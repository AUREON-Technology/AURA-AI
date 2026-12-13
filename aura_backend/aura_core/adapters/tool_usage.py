"""In-memory :class:`~aura_core.ports.tool_usage.ToolUsageCounter` (the default suite's substrate).

Per process, so a multi-worker deployment must use the Postgres adapter; the container does.
"""

from __future__ import annotations

import asyncio

__all__ = ["InMemoryToolUsageCounter"]


class InMemoryToolUsageCounter:
    def __init__(self) -> None:
        self._counts: dict[tuple[str, str, str], int] = {}
        self._lock = asyncio.Lock()

    async def admit(self, owner_key: str, tool: str, day: str, cap: int) -> tuple[bool, int]:
        async with self._lock:
            key = (owner_key, tool, day)
            used = self._counts.get(key, 0)
            if used >= cap:
                return False, used
            self._counts[key] = used + 1
            # Only today's and yesterday's rows matter; keep the dict from growing for ever.
            if len(self._counts) > 50_000:
                newest = sorted({k[2] for k in self._counts})[-2:]
                self._counts = {k: v for k, v in self._counts.items() if k[2] in newest}
            return True, used + 1

    async def used(self, owner_key: str, tool: str, day: str) -> int:
        return self._counts.get((owner_key, tool, day), 0)

    async def delete_all_for_owner(self, owner_key: str) -> int:
        async with self._lock:
            doomed = [k for k in self._counts if k[0] == owner_key]
            for key in doomed:
                del self._counts[key]
            return len(doomed)
