"""Files a person attached to a project task (ADR-064, decision D-5).

Uploaded once (``POST /api/v3/agents/tasks/attachments``), read by ``tasks/intake.py``, and kept
here -- the extracted text and what could not be read -- until a task attaches them by id. The
shared cache, owner-namespaced and with a TTL, like the task record itself (ADR-043: no table, by
decision); an id alone never reaches another person's file.
"""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from typing import Any, Callable, Mapping

__all__ = ["TaskAttachmentStore"]


class TaskAttachmentStore:
    """Attachments by owner and id, and what each owner holds in total (KAN-234).

    The per-file limit bounds one upload; nothing bounded how many a person could stack up inside the
    24 hours they live, each up to 25 MB of cache. So each owner also has a small usage index (id, bytes
    and expiry of every live attachment) next to their records; :meth:`usage` is its live total and
    :meth:`put` refuses, through the caller's ``quota``, to take a file that would go past it. The index
    is a read-modify-write on a cache key, so two uploads landing in the same instant can both pass a
    check that only one should: the quota is a bound on abuse, not an exact meter, and the real ceiling
    is the per-file limit times what fits in one race window.
    """

    def __init__(self, cache: Any, *, ttl_s: int = 86_400, clock: Callable[[], float] = time.time) -> None:
        self._cache = cache
        self._ttl_s = int(ttl_s)
        self._clock = clock

    @staticmethod
    def _index_key(owner: str) -> str:
        digest = hashlib.sha256(f"attachment\x00{owner}".encode("utf-8")).hexdigest()[:32]
        return f"aura:attachment:usage:v1:{digest}"

    async def _live_index(self, owner: str) -> list[list[Any]]:
        raw = await self._cache.get(self._index_key(owner))
        try:
            entries = json.loads(raw) if raw else []
        except ValueError:
            entries = []
        now = self._clock()
        return [e for e in entries if isinstance(e, list) and len(e) == 3 and e[2] > now]

    async def usage(self, owner: str) -> int:
        """Bytes this owner holds in attachments that have not yet expired."""
        return sum(int(entry[1]) for entry in await self._live_index(owner))

    async def _record_usage(self, owner: str, attachment_id: str, nbytes: int) -> None:
        entries = await self._live_index(owner)
        entries.append([attachment_id, int(nbytes), self._clock() + self._ttl_s])
        await self._cache.set(self._index_key(owner), json.dumps(entries).encode("utf-8"),
                              ttl_s=self._ttl_s + 60)

    @staticmethod
    def _key(owner: str, attachment_id: str) -> str:
        digest = hashlib.sha256(f"attachment\x00{owner}".encode("utf-8")).hexdigest()[:32]
        return f"aura:attachment:v1:{digest}:{attachment_id}"

    async def put(self, owner: str, record: Mapping[str, Any]) -> str:
        attachment_id = str(uuid.uuid4())
        value = {**dict(record), "id": attachment_id}
        await self._cache.set(
            self._key(owner, attachment_id), json.dumps(value).encode("utf-8"), ttl_s=self._ttl_s,
        )
        await self._record_usage(owner, attachment_id, int(record.get("bytes", 0) or 0))
        return attachment_id

    async def get(self, owner: str, attachment_id: str) -> dict[str, Any] | None:
        raw = await self._cache.get(self._key(owner, attachment_id))
        if raw is None:
            return None
        try:
            value = json.loads(raw)
        except ValueError:
            return None
        return value if isinstance(value, dict) else None

    async def finish(self, owner: str, attachment_id: str, fields: Mapping[str, Any]) -> bool:
        """Write what was read into an attachment that is still being read (ADR-096). ``False`` when it
        expired or another worker finished it first."""
        key = self._key(owner, attachment_id)
        raw = await self._cache.get(key)
        try:
            held = json.loads(raw) if raw else None
        except ValueError:
            held = None
        if not isinstance(held, dict) or held.get("state") != "reading":
            return False
        return bool(await self._cache.compare_and_set(
            key, raw, json.dumps({**held, **dict(fields)}).encode("utf-8"), ttl_s=self._ttl_s))
