"""Where agent tasks live: the cache port, namespaced by owner (ADR-043).

No table, by decision (Alembic is the only schema authority and a new table needs a real-Postgres
round trip). A task is small, short-lived and its history is a convenience, so the shared cache --
Redis in production, so every gateway worker sees the same record -- is the right size:

* ``aura:task:v1:<owner digest>:<task id>`` -- the record (status, result), TTL refreshed on every
  save, so a task is kept ``record_ttl_s`` after its last change;
* ``aura:task:spec:v1:...`` -- what is needed to (re)run the turn; never returned by any route;
* a per-owner :class:`CacheLog` of task ids, which is what ``GET /agents/tasks`` lists;
* idempotency claims and values (see :meth:`claim_idempotency`).

Every key carries a digest of the owner, and every read takes the owner as an argument and checks
it against the stored record as well, so a task id is never enough to read someone else's task.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
from datetime import datetime
from typing import Any, Callable, Mapping

from ..domain.errors import ConflictError, DependencyUnavailableError
from ..history.cache_log import CacheLog, owner_digest
from ..observability.logging import get_logger
from .models import AgentTask, TaskStatus

#: The one owner key of the all-owners index (it names nobody; ``CacheLog`` digests it).
_ALL = "*"

__all__ = ["AgentTaskStore", "TaskRecordContended", "TaskStoreUnavailableError"]


class TaskRecordContended(RuntimeError):
    """A record changed under every attempt to update it."""

logger = get_logger("tasks.store")

#: How long an idempotency *claim* lasts. The claim only says "a request with this key is being
#: accepted right now"; once it has produced a task the stored value (a day) is what answers repeats.
#: Short on purpose: if the request dies and the release cannot be written (the cache is down), the
#: key frees itself instead of locking the caller out for the full day (G-09).
_CLAIM_LEASE_S = 120


class TaskStoreUnavailableError(DependencyUnavailableError):
    """The task could not be stored, so it was **not** accepted. 503 with ``Retry-After``; sending the
    same request again (same ``client_request_id``) is safe -- nothing was left behind (G-03)."""

    kind = "task_store_unavailable"

    def __init__(self, message: str = "the task could not be stored; nothing was accepted, try again shortly",
                 *, retry_after: int = 5, **kwargs: Any) -> None:
        super().__init__(message, dependency="task_store", **kwargs)
        self.retry_after = retry_after
        self.details.setdefault("retry_after", retry_after)


class AgentTaskStore:
    def __init__(
        self, cache: Any, *, record_ttl_s: int = 7 * 86_400, idempotency_ttl_s: int = 86_400,
        window: int = 200, live_window: int = 1000,
    ) -> None:
        self._cache = cache
        self._ttl = int(record_ttl_s)
        self._idem_ttl = int(idempotency_ttl_s)
        self._index = CacheLog(cache, namespace="aura:task:idx:v1", ttl_s=self._ttl, window=window)
        # Every owner's newest tasks in one place: the cache has no scan, and recovery after a
        # restart has to find tasks whose owner nobody is vouching for (KAN-191).
        self._all = CacheLog(cache, namespace="aura:task:all:v1", ttl_s=self._ttl, window=live_window)

    # -- keys ----------------------------------------------------------------------------

    @staticmethod
    def _record_key(owner: str, task_id: str) -> str:
        return f"aura:task:v1:{owner_digest(owner)}:{task_id}"

    @staticmethod
    def _spec_key(owner: str, task_id: str) -> str:
        return f"aura:task:spec:v1:{owner_digest(owner)}:{task_id}"

    @staticmethod
    def _idem_key(owner: str, scope: str, key: str) -> str:
        digest = hashlib.sha256(f"{scope}\x00{key}".encode("utf-8")).hexdigest()[:32]
        return f"aura:task:idem:v1:{owner_digest(owner)}:{digest}"

    # -- records -------------------------------------------------------------------------

    async def create(self, task: AgentTask, spec: Mapping[str, Any]) -> None:
        """Store a new task, or raise: :class:`TaskStoreUnavailableError` when the cache could not take
        the write, ``ConflictError`` when the id is already taken. Strict: it uses the cache's
        operations that raise on a backend failure (``compare_and_set``, ``incr``), never the
        best-effort ``set`` that reports a lost write as success. If it fails part way, what it already
        wrote is taken back, so a task is either fully stored (record, spec, both listings) or absent."""
        record_key = self._record_key(task.owner, task.id)
        spec_key = self._spec_key(task.owner, task.id)
        try:
            if not await self._cache.compare_and_set(
                record_key, None, self._encode(task), ttl_s=self._ttl,
            ):
                raise ConflictError("a task with this id already exists")
            if not await self._cache.compare_and_set(
                spec_key, None, json.dumps(dict(spec)).encode("utf-8"), ttl_s=self._ttl,
            ):
                raise ConflictError("a task with this id already exists")
            await self._index.append(task.owner, {"id": task.id}, strict=True)
            await self._all.append(_ALL, {"id": task.id, "owner": task.owner}, strict=True)
        except ConflictError:
            raise
        except Exception as exc:
            logger.warning("could not store a task", extra={"error": type(exc).__name__})
            for key in (record_key, spec_key):
                await self._cache.delete(key)
            raise TaskStoreUnavailableError() from exc

    @staticmethod
    def _encode(task: AgentTask) -> bytes:
        return json.dumps(task.to_record(), separators=(",", ":")).encode("utf-8")

    async def _write(self, task: AgentTask) -> None:
        await self._cache.set(
            self._record_key(task.owner, task.id),
            json.dumps(task.to_record(), separators=(",", ":")).encode("utf-8"),
            ttl_s=self._ttl,
        )

    async def save(self, task: AgentTask) -> None:
        await self._write(task)

    async def get(self, owner: str, task_id: str) -> AgentTask | None:
        blob = await self._cache.get(self._record_key(owner, task_id))
        return self._decode(owner, blob)

    async def get_versioned(self, owner: str, task_id: str) -> tuple[AgentTask | None, bytes | None]:
        """The record and the exact bytes it was read as: hand those to :meth:`save_if` to write only
        if nobody else wrote in between (AG-021)."""
        blob = await self._cache.get(self._record_key(owner, task_id))
        return self._decode(owner, blob), blob

    async def save_if(self, task: AgentTask, version: bytes | None) -> bool:
        """Write ``task`` only if the record is still exactly ``version``; whether it was written."""
        return await self._cache.compare_and_set(
            self._record_key(task.owner, task.id), version,
            json.dumps(task.to_record(), separators=(",", ":")).encode("utf-8"), ttl_s=self._ttl)

    async def update(
        self, owner: str, task_id: str, mutate: Callable[[AgentTask], AgentTask | None], *, attempts: int = 16,
    ) -> AgentTask | None:
        """Change a record without erasing a concurrent change: read it, apply ``mutate`` (pure; it may run
        again) and write only if it is unchanged, else start over from what the other writer left.
        ``mutate`` returns ``None`` to leave the record alone. Returns the record as it stands afterwards,
        or ``None`` if there is none."""
        for attempt in range(max(1, attempts)):
            if attempt:
                await asyncio.sleep(random.uniform(0, 0.004 * attempt))  # writers that collided spread out
            task, version = await self.get_versioned(owner, task_id)
            if task is None:
                return None
            changed = mutate(task)
            if changed is None or changed == task:
                return task
            if await self.save_if(changed, version):
                return changed
        raise TaskRecordContended(f"task {task_id} kept changing under {attempts} attempts")

    @staticmethod
    def _decode(owner: str, blob: bytes | None) -> AgentTask | None:
        if blob is None:
            return None
        try:
            task = AgentTask.from_record(json.loads(blob))
        except (ValueError, KeyError, AssertionError, TypeError):
            logger.warning("unreadable task record")
            return None
        # The key is already owner-scoped; this makes a wrong-owner record unreadable even if a
        # key were ever built wrongly.
        return task if task.owner == owner else None

    async def spec(self, owner: str, task_id: str) -> dict[str, Any] | None:
        blob = await self._cache.get(self._spec_key(owner, task_id))
        if blob is None:
            return None
        try:
            decoded = json.loads(blob)
        except ValueError:
            return None
        return decoded if isinstance(decoded, dict) else None

    async def set_spec(self, owner: str, task_id: str, spec: Mapping[str, Any]) -> None:
        await self._cache.set(
            self._spec_key(owner, task_id), json.dumps(dict(spec)).encode("utf-8"), ttl_s=self._ttl
        )

    async def list_tasks(
        self, owner: str, *, status: str | None = None, persona: str | None = None,
        since: datetime | None = None, limit: int = 50,
    ) -> list[AgentTask]:
        """The owner's tasks, newest first. ``limit`` bounds the result, not the search: the
        index holds the newest ``window`` tasks and older ones are not listed."""
        entries = await self._index.recent(owner)
        ids = [e["id"] for e in entries if isinstance(e.get("id"), str)]
        keys = {self._record_key(owner, i): i for i in ids}
        found = await self._cache.get_many(list(keys))
        out: list[AgentTask] = []
        for task_id in ids:
            task = self._decode(owner, found.get(self._record_key(owner, task_id)))
            if task is None:
                continue
            if status is not None and task.status != status:
                continue
            if persona is not None and task.persona != persona:
                continue
            if since is not None and task.created_at < since:
                continue
            out.append(task)
            if len(out) >= limit:
                break
        return out

    # -- recovery (KAN-191) ------------------------------------------------------------------

    async def live_tasks(self, *, limit: int | None = None) -> list[AgentTask]:
        """Queued or running tasks among the newest created, of every owner, newest first."""
        entries = await self._all.recent(_ALL, limit)
        pairs = [(e["owner"], e["id"]) for e in entries
                 if isinstance(e.get("owner"), str) and isinstance(e.get("id"), str)]
        keys = {self._record_key(o, i): o for o, i in pairs}
        found = await self._cache.get_many(list(keys))
        out: list[AgentTask] = []
        for key, owner in keys.items():
            task = self._decode(owner, found.get(key))
            if task is not None and task.status in TaskStatus.LIVE:
                out.append(task)
        return out

    async def set_reservation(self, owner: str, task_id: str, reservation: Mapping[str, Any] | None) -> None:
        """What was reserved for this task (a plan message), so a process that did not take the
        reservation can still give it back. ``None`` clears it."""
        key = self._reservation_key(owner, task_id)
        if reservation is None:
            await self._cache.delete(key)
            return
        await self._cache.set(key, json.dumps(dict(reservation)).encode("utf-8"), ttl_s=self._ttl)

    async def reservation(self, owner: str, task_id: str) -> dict[str, Any] | None:
        blob = await self._cache.get(self._reservation_key(owner, task_id))
        if blob is None:
            return None
        try:
            decoded = json.loads(blob)
        except ValueError:
            return None
        return decoded if isinstance(decoded, dict) else None

    async def claim_once(self, owner: str, scope: str, key: str) -> bool:
        """``True`` for exactly one caller across every worker (an atomic ``incr``): used so one
        process recovers a task and one gives its reservation back."""
        return await self.claim_idempotency(owner, scope, key)

    # -- per-user running slots, across workers (KAN-195) ---------------------------------

    @staticmethod
    def _slot_key(owner: str, index: int) -> str:
        return f"aura:task:slot:v1:{owner_digest(owner)}:{index}"

    async def claim_user_slot(self, owner: str, slots: int, lease_s: int) -> int | None:
        """Take one of ``slots`` running places for ``owner``, across every worker: the index taken,
        or ``None`` when all are held. Each place is an atomic ``incr`` on its own key (``1`` means
        this caller made it), so two workers never both get the same one. A place is a *lease*: it
        expires ``lease_s`` after it was taken unless its holder refreshes it, so a worker that
        died does not hold a place for ever. Raises when the cache does."""
        for index in range(max(1, int(slots))):
            if int(await self._cache.incr(self._slot_key(owner, index), ttl_s=int(lease_s))) == 1:
                return index
        return None

    @staticmethod
    def _global_slot_key(index: int) -> str:
        return f"aura:task:gslot:v1:{index}"

    async def claim_global_slot(self, slots: int, lease_s: int) -> int | None:
        """One of ``slots`` running places for the whole fleet (same lease scheme as the per-user
        ones, :meth:`claim_user_slot`)."""
        for index in range(max(1, int(slots))):
            if int(await self._cache.incr(self._global_slot_key(index), ttl_s=int(lease_s))) == 1:
                return index
        return None

    async def refresh_global_slot(self, index: int, lease_s: int) -> None:
        await self._cache.set(self._global_slot_key(index), b"1", ttl_s=int(lease_s))

    async def release_global_slot(self, index: int) -> None:
        await self._cache.delete(self._global_slot_key(index))

    async def refresh_user_slot(self, owner: str, index: int, lease_s: int) -> None:
        """Hold a place longer. Writing ``1`` keeps the key a counter, so a contender's ``incr``
        still reads ``2`` (refused) rather than failing."""
        await self._cache.set(self._slot_key(owner, index), b"1", ttl_s=int(lease_s))

    async def release_user_slot(self, owner: str, index: int) -> None:
        await self._cache.delete(self._slot_key(owner, index))

    @staticmethod
    def _reservation_key(owner: str, task_id: str) -> str:
        return f"aura:task:resv:v1:{owner_digest(owner)}:{task_id}"

    # -- idempotency ---------------------------------------------------------------------

    async def idempotency_value(self, owner: str, scope: str, key: str) -> dict[str, Any] | None:
        blob = await self._cache.get(self._idem_key(owner, scope, key) + ":val")
        if blob is None:
            return None
        try:
            decoded = json.loads(blob)
        except ValueError:
            return None
        return decoded if isinstance(decoded, dict) else None

    async def claim_idempotency(self, owner: str, scope: str, key: str) -> bool:
        """``True`` for the one caller that first presents this ``(owner, scope, key)`` in the
        TTL window. Atomic: it is an ``incr``, which is atomic across gateway workers on Redis
        (a get-then-set could let two retries both win)."""
        try:
            n = await self._cache.incr(
                self._idem_key(owner, scope, key) + ":claim", ttl_s=min(self._idem_ttl, _CLAIM_LEASE_S))
        except Exception as exc:
            # Cannot tell whether this is the first request with the key: refuse rather than guess,
            # and say so as the same retryable 503 a failed store write is.
            logger.warning("could not claim an idempotency key", extra={"error": type(exc).__name__})
            raise TaskStoreUnavailableError() from exc
        return int(n) == 1

    async def store_idempotency(
        self, owner: str, scope: str, key: str, value: Mapping[str, Any]
    ) -> None:
        await self._cache.set(
            self._idem_key(owner, scope, key) + ":val", json.dumps(dict(value)).encode("utf-8"),
            ttl_s=self._idem_ttl,
        )

    async def release_idempotency(self, owner: str, scope: str, key: str) -> None:
        """Forget a claim whose request was refused before it created anything, so the same key
        can be sent again once the cause (validation, a full queue) is fixed."""
        base = self._idem_key(owner, scope, key)
        await self._cache.delete(base + ":claim")
        await self._cache.delete(base + ":val")
