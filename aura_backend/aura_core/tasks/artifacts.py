"""A project task's downloadable result: the ZIP of its workspace (ADR-063, owner decision D-4).

A cloud task with no repository is delivered as a ZIP the person downloads. The Engineer's
``package_workspace`` tool builds it from the workspace's files and files it here, under the
task; ``GET /api/v3/agents/tasks/{id}/artifact`` serves it.

Kept in the shared cache with a TTL, like the task record itself (ADR-043: no table, by
decision), namespaced by a digest of the owner so a task id alone never reaches another
person's archive. One artifact per task: packaging again replaces it.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from ..domain.delivery import build_workspace_zip

__all__ = ["TaskArtifactStore", "build_workspace_zip"]


class TaskArtifactStore:
    """``put`` / ``get`` / ``meta`` for one ZIP per task, over the ``Cache`` port."""

    def __init__(self, cache: Any, *, ttl_s: int = 7 * 86_400) -> None:
        self._cache = cache
        self._ttl_s = int(ttl_s)

    @staticmethod
    def _key(owner: str, task_id: str, part: str) -> str:
        digest = hashlib.sha256(f"artifact\x00{owner}".encode("utf-8")).hexdigest()[:32]
        return f"aura:artifact:v1:{part}:{digest}:{task_id}"

    async def put(self, owner: str, task_id: str, *, data: bytes, meta: Mapping[str, Any]) -> None:
        # The bytes first: a reader that finds the meta always finds the archive it describes.
        await self._cache.set(self._key(owner, task_id, "data"), data, ttl_s=self._ttl_s)
        record = {**dict(meta), "bytes": len(data), "ttl_s": self._ttl_s}
        await self._cache.set(
            self._key(owner, task_id, "meta"), json.dumps(record).encode("utf-8"), ttl_s=self._ttl_s,
        )

    async def meta(self, owner: str, task_id: str) -> dict[str, Any] | None:
        raw = await self._cache.get(self._key(owner, task_id, "meta"))
        if raw is None:
            return None
        try:
            value = json.loads(raw)
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    async def get(self, owner: str, task_id: str) -> tuple[bytes, dict[str, Any]] | None:
        meta = await self.meta(owner, task_id)
        if meta is None:
            return None
        data = await self._cache.get(self._key(owner, task_id, "data"))
        if data is None:
            return None
        return bytes(data), meta
