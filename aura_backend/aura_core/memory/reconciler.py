"""Memory: Postgres rows versus Qdrant points (KAN-231).

``MemoryEngine.remember`` stores the row, then upserts the point, with no transaction between them
(storing the row first is deliberate: a failure leaves a row a retry can see, never a point nothing
can reach). Two kinds of drift follow:

* a row whose upsert failed -- **missing**: the memory exists but recall cannot find it;
* a point whose row is gone, superseded or expired -- **orphan**: superseded points are left in the
  index on purpose at write time (``MemoryEngine.remember``), and a failed ``forget`` can leave one.

Per owner this compares the ids of the memories recall can return (active rows) with the ids of the
points the index holds for that owner, re-embeds what is missing and deletes what is not wanted.
"""

from __future__ import annotations

import time
from typing import Any

from ..domain.identifiers import UserId
from ..domain.knowledge import IndexIdentity
from ..domain.reconcile import DriftReport, publish_drift
from ..observability.logging import get_logger
from ..ports.llm import EmbeddingProvider
from ..ports.storage import MemoryStore, VectorPoint, VectorStore
from .index_sync import memory_point_payload

__all__ = ["MemoryReconciler"]

logger = get_logger("memory.reconcile")


class MemoryReconciler:
    def __init__(
        self, *, store: MemoryStore, vectors: VectorStore, embedder: EmbeddingProvider,
        identity: IndexIdentity, payload_content: bool = True, metrics: Any = None, batch_size: int = 64,
    ) -> None:
        self._store = store
        self._vectors = vectors
        self._embedder = embedder
        self._identity = identity
        self._payload_content = payload_content
        self._metrics = metrics
        self._batch = max(1, min(batch_size, embedder.max_batch_size))

    async def _points_by_owner(self) -> dict[str, set[str]]:
        found: dict[str, set[str]] = {}
        async for batch in self._vectors.scan_points(self._identity):
            for point_id, owner in batch:
                found.setdefault(owner, set()).add(point_id)
        return found

    async def _active(self, owner: UserId) -> dict[str, Any]:
        records: dict[str, Any] = {}
        offset = 0
        while True:
            page = await self._store.list_for_owner(owner, limit=200, offset=offset)
            if not page:
                return records
            offset += len(page)
            for record in page:
                if record.is_active:
                    records[record.id.value] = record

    async def reconcile(self, *, repair: bool = True, owner_id: UserId | None = None) -> DriftReport:
        started = time.perf_counter()
        report = DriftReport(store="memory", index=self._identity.physical_name, repair=repair)
        if not await self._vectors.index_exists(self._identity):
            if not repair:
                report.skipped = "index_missing"
                return report
            await self._vectors.ensure_index(self._identity)
        by_owner = await self._points_by_owner()
        if owner_id is not None:
            by_owner = {k: v for k, v in by_owner.items() if k == owner_id.value}
            owners = [owner_id]
        else:
            owners = list(await self._store.owner_ids())
        report.indexed = sum(len(v) for v in by_owner.values())
        known = {o.value for o in owners}
        # Points of an owner with no rows at all (an erased account whose vector delete failed) are
        # orphans too -- and so are points that name no owner, which nothing can ever reach.
        strays = [o for o in by_owner if o not in known]
        report.owners = len(owners)

        for owner in owners:
            expected = await self._active(owner)
            have = by_owner.get(owner.value, set())
            missing = [expected[i] for i in expected.keys() - have]
            orphans = sorted(have - expected.keys())
            report.expected += len(expected)
            report.missing += len(missing)
            report.orphans += len(orphans)
            report.by_owner[owner.value] = {"expected": len(expected), "missing": len(missing), "orphans": len(orphans)}
            if repair:
                await self._repair(report, missing, orphans)
        for stray in strays:
            orphans = sorted(by_owner[stray])
            report.orphans += len(orphans)
            report.by_owner[stray or "(no owner)"] = {"expected": 0, "missing": 0, "orphans": len(orphans)}
            if repair:
                await self._repair(report, [], orphans)

        report.duration_ms = (time.perf_counter() - started) * 1000.0
        publish_drift(self._metrics, report)
        logger.info("memory vector reconcile", extra={k: v for k, v in report.as_dict().items() if k != "worst_owners"})
        return report

    async def _repair(self, report: DriftReport, missing: list[Any], orphans: list[str]) -> None:
        for start in range(0, len(missing), self._batch):
            batch = missing[start:start + self._batch]
            try:
                result = await self._embedder.embed([r.content for r in batch], for_query=False)
                await self._vectors.upsert(self._identity, [
                    VectorPoint(id=r.id.value, vector=vec,
                                payload=memory_point_payload(r, payload_content=self._payload_content))
                    for r, vec in zip(batch, result.vectors)
                ])
                report.repaired += len(batch)
            except Exception as exc:  # noqa: BLE001 - counted; the next run retries
                report.failures += len(batch)
                logger.warning("memory reconcile could not re-embed a batch",
                               extra={"size": len(batch), "error": type(exc).__name__})
        for start in range(0, len(orphans), 500):
            batch = orphans[start:start + 500]
            try:
                await self._vectors.delete(self._identity, point_ids=batch)
                report.removed += len(batch)
            except Exception as exc:  # noqa: BLE001
                report.failures += len(batch)
                logger.warning("memory reconcile could not delete orphan points",
                               extra={"size": len(batch), "error": type(exc).__name__})
