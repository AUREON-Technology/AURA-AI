"""Long admin operations run in the background, with their state shared by every gateway worker.

Audit A6 (2026-11-30): pulling a local model and rebuilding the index ran inside the request.
Behind the console's proxy (nginx gives ``/console`` 120 s) a long one answered 504 while the work
went on, and the operator's retry started it again. With ``?background=true`` the route returns
``202`` and an operation id at once; ``GET /admin/operations/{id}`` reports ``running``,
``succeeded`` (with the result the synchronous route returns) or ``failed`` (with the error).

The record lives in the shared cache, so a poll that lands on another worker sees it, and a lock per
kind keeps two of the same operation from running at once. Like the refresh tracker
(``learning/refresh_runs.py``) the cache is best-effort: when it is down an operation cannot be
started reliably, and a record whose worker died is reported as abandoned after the lock's TTL.
Depends on the ``Cache`` port only.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping

__all__ = ["AdminOperation", "AdminOperationTracker", "operations_for"]

_RECORD_KEY = "aura:admin:operation:{id}"
_LOCK_KEY = "aura:admin:operation:lock:{kind}"


@dataclass(frozen=True, slots=True)
class AdminOperation:
    id: str
    kind: str
    target: str
    started_by: str
    started_at: datetime
    status: str = "running"  # running | succeeded | failed
    finished_at: datetime | None = None
    result: Mapping[str, Any] | None = None
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "target": self.target,
            "started_by": self.started_by,
            "status": self.status,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "result": dict(self.result) if self.result is not None else None,
            "error": self.error,
        }


def _parse(raw: bytes) -> AdminOperation | None:
    try:
        data = json.loads(raw)
        return AdminOperation(
            id=data["id"], kind=data["kind"], target=data["target"], started_by=data["started_by"],
            started_at=datetime.fromisoformat(data["started_at"]), status=data["status"],
            finished_at=datetime.fromisoformat(data["finished_at"]) if data.get("finished_at") else None,
            result=data.get("result"), error=data.get("error"),
        )
    except (ValueError, KeyError, TypeError):
        return None


class AdminOperationTracker:
    def __init__(self, cache: Any, *, lock_ttl_s: int = 3600, record_ttl_s: int = 24 * 3600) -> None:
        self._cache = cache
        self._lock_ttl = lock_ttl_s
        self._record_ttl = record_ttl_s
        #: Tasks this worker is running, so they are not garbage-collected mid-run.
        self._tasks: set[asyncio.Task[None]] = set()

    async def start(
        self, kind: str, *, target: str, started_by: str,
        work: Callable[[], Awaitable[Mapping[str, Any]]],
    ) -> AdminOperation | None:
        """Record a running operation and run ``work`` in the background; ``None`` while another
        operation of the same ``kind`` holds the lock."""
        lock = _LOCK_KEY.format(kind=kind)
        if await self._cache.incr(lock, ttl_s=self._lock_ttl) > 1:
            return None
        operation = AdminOperation(
            id=uuid.uuid4().hex[:16], kind=kind, target=target, started_by=started_by,
            started_at=datetime.now(timezone.utc),
        )
        try:
            await self._store(operation)
        except Exception:
            await self._cache.delete(lock)
            raise

        async def run() -> None:
            try:
                result = await work()
                done = replace(operation, status="succeeded", result=dict(result))
            except Exception as exc:  # noqa: BLE001 -- the operator reads the error instead
                done = replace(operation, status="failed", error=str(exc) or type(exc).__name__)
            done = replace(done, finished_at=datetime.now(timezone.utc))
            try:
                await self._store(done)
            finally:
                await self._cache.delete(lock)

        task = asyncio.create_task(run())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return operation

    async def get(self, operation_id: str) -> AdminOperation | None:
        raw = await self._cache.get(_RECORD_KEY.format(id=operation_id))
        operation = _parse(raw) if raw else None
        if operation is not None and operation.status == "running":
            # The worker that started it stopped (a deploy, a crash): the lock expires by TTL and
            # the record must not claim an operation that can no longer finish.
            if datetime.now(timezone.utc) - operation.started_at >= timedelta(seconds=self._lock_ttl):
                return replace(
                    operation, status="failed",
                    error="abandoned: the worker that started it stopped before it finished",
                )
        return operation

    async def _store(self, operation: AdminOperation) -> None:
        await self._cache.set(
            _RECORD_KEY.format(id=operation.id),
            json.dumps(operation.as_dict(), default=str).encode("utf-8"),
            ttl_s=self._record_ttl,
        )


def operations_for(container: Any) -> AdminOperationTracker:
    """The deployment's one tracker, made on first use (routes in two modules share it)."""
    tracker = getattr(container, "admin_operations", None)
    if tracker is None:
        tracker = AdminOperationTracker(container.cache_backend)
        container.admin_operations = tracker
    return tracker

