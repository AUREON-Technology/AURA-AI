"""Files on their way into someone's Library: still being read, or not finished (ADR-096).

A document exists once its text does, so until then the file is a note here, in the shared cache
beside the other short-lived records (ADR-043): its name, its size, how to ask after it, and nothing
of what is in it. :meth:`LibraryReads.take` is what makes two lookers store it once: only one of them
gets the note out.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Any, Callable, Mapping

__all__ = ["LibraryReads"]

#: How long a file that could not be finished stays in the list, for the person to see it.
FAILED_TTL_S = 3600
TTL_S = 86_400
#: Files one Library may have waiting at once.
MAX_WAITING = 50


class LibraryReads:
    def __init__(self, cache: Any, *, clock: Callable[[], float] = time.time) -> None:
        self._cache, self._clock = cache, clock

    @staticmethod
    def _key(owner: str) -> str:
        return f"aura:library:reading:v1:{hashlib.sha256(f'library{chr(0)}{owner}'.encode()).hexdigest()[:32]}"

    def _parse(self, raw: bytes | None) -> list[dict[str, Any]]:
        try:
            found = json.loads(raw) if raw else []
        except ValueError:
            return []
        now = self._clock()
        return [e for e in found if isinstance(e, dict)
                and now - float(e.get("at") or 0) < (FAILED_TTL_S if e.get("state") == "failed" else TTL_S)]

    async def _change(self, owner: str, change: Callable[[list[dict[str, Any]]], list[dict[str, Any]] | None]) -> bool:
        """Apply ``change`` to the list as it is now, however many others are changing it."""
        key = self._key(owner)
        for _ in range(20):
            raw = await self._cache.get(key)
            entries = change(self._parse(raw))
            if entries is None:
                return False
            if await self._cache.compare_and_set(key, raw, json.dumps(entries).encode(), ttl_s=TTL_S):
                return True
        raise RuntimeError("the list of files being read is changing too fast")

    async def list(self, owner: str) -> list[dict[str, Any]]:
        """Newest first."""
        return list(reversed(self._parse(await self._cache.get(self._key(owner)))))

    async def add(self, owner: str, entry: Mapping[str, Any]) -> dict[str, Any] | None:
        """Keep a note; ``None`` when this Library has too many files waiting."""
        kept = {"id": f"reading-{uuid.uuid4().hex}", "state": "reading", **dict(entry), "at": self._clock()}
        added = await self._change(owner, lambda now: None if len(now) >= MAX_WAITING else [*now, kept])
        return kept if added else None

    async def take(self, owner: str, entry_id: str) -> dict[str, Any] | None:
        """The note, removed: for the one caller that will finish the file."""
        taken: list[dict[str, Any]] = []

        def change(now: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
            taken[:] = [e for e in now if e["id"] == entry_id]
            return [e for e in now if e["id"] != entry_id] if taken else None

        return taken[0] if await self._change(owner, change) else None

    async def clear(self, owner: str) -> list[dict[str, Any]]:
        """Every note, removed."""
        taken: list[dict[str, Any]] = []

        def change(now: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
            taken[:] = now
            return [] if now else None

        await self._change(owner, change)
        return taken
