"""Files a person attached to a project task (ADR-064, decision D-5).

Uploaded once (``POST /api/v3/agents/tasks/attachments``), read by ``tasks/intake.py``, and kept
here -- the extracted text and what could not be read -- until a task attaches them by id. The
shared cache, owner-namespaced and with a TTL, like the task record itself (ADR-043: no table, by
decision); an id alone never reaches another person's file.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from typing import Any, Mapping

__all__ = ["TaskAttachmentStore"]


class TaskAttachmentStore:
    def __init__(self, cache: Any, *, ttl_s: int = 86_400) -> None:
        self._cache = cache
        self._ttl_s = int(ttl_s)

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
