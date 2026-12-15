"""Knowledge: Postgres chunks versus Qdrant points (KAN-231).

An ingest embeds and upserts the chunks' points, *then* writes the document and its chunks
(``KnowledgeEngine.ingest``), and a delete swallows a failed vector delete (``_remove_points``: the
tombstone already hides the document). So the index can lack points for chunks Postgres has
(**missing**: that text is unsearchable) or hold points for chunks Postgres no longer treats as
active (**orphans**: dead weight that scoring still pays for). Per owner key this compares
``DocumentStore.active_chunk_ids`` with the points the index holds, re-embeds what is missing from
the published index and deletes what is not wanted.

An in-flight ingest's points are briefly "orphans" (they are written before their rows), so a point
is deleted only if it is *still* not wanted after ``orphan_grace_s`` -- and if one is deleted anyway,
the next run finds its chunks missing and puts it back, so the worst case is a delay, never a loss.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

from ..domain.errors import IndexNotReadyError
from ..domain.reconcile import DriftReport, publish_drift
from ..observability.logging import get_logger
from ..ports.llm import EmbeddingProvider
from ..ports.storage import GLOBAL_OWNER, DocumentStore, VectorPoint, VectorStore
from .index_manager import IndexManager

__all__ = ["KnowledgeReconciler"]

logger = get_logger("knowledge.reconcile")


class KnowledgeReconciler:
    def __init__(
        self, *, documents: DocumentStore, vectors: VectorStore, embedder: EmbeddingProvider,
        index_manager: IndexManager, metrics: Any = None, batch_size: int = 64,
        orphan_grace_s: float = 120.0, skip_owners: frozenset[str] = frozenset(),
    ) -> None:
        self._documents = documents
        # Owner keys this index does not reconcile at all: neither restored nor treated as
        # orphans. The global sentinel, when the global corpus has its own collection (ADR-081).
        self._skip = skip_owners
        self._vectors = vectors
        self._embedder = embedder
        self._indexes = index_manager
        self._metrics = metrics
        self._batch = max(1, min(batch_size, embedder.max_batch_size))
        self._grace = orphan_grace_s

    async def reconcile(self, *, repair: bool = True) -> DriftReport:
        started = time.perf_counter()
        report = DriftReport(store="knowledge", repair=repair)
        try:
            identity = await self._indexes.resolve_for_read()
        except IndexNotReadyError as exc:
            # Not drift: no index can answer a query yet, or it was built by another embedder. The
            # fix is a rebuild (scripts/rebuild_index.py), and writing points here would only
            # populate an index nothing reads.
            report.skipped = "index_not_ready"
            logger.info("knowledge reconcile skipped", extra={"reason": str(exc)[:200]})
            return report
        report.index = identity.physical_name

        points: dict[str, set[str]] = {}
        async for batch in self._vectors.scan_points(identity):
            for point_id, owner in batch:
                if owner in self._skip:
                    continue
                points.setdefault(owner, set()).add(point_id)
        report.indexed = sum(len(v) for v in points.values())
        owners = sorted(set(await self._documents.active_owner_keys()) - self._skip)
        report.owners = len(owners)

        wanted_by_owner: dict[str, set[str]] = {}
        for owner in owners:
            expected = set(await self._documents.active_chunk_ids(owner))
            wanted_by_owner[owner] = expected
            have = points.get(owner, set())
            missing, orphans = expected - have, have - expected
            report.expected += len(expected)
            report.missing += len(missing)
            report.orphans += len(orphans)
            report.by_owner[owner] = {"expected": len(expected), "missing": len(missing), "orphans": len(orphans)}
            if repair and missing:
                await self._restore(identity, sorted(missing), report)
        for stray in sorted(set(points) - set(owners)):
            report.orphans += len(points[stray])
            report.by_owner[stray or "(no owner)"] = {"expected": 0, "missing": 0, "orphans": len(points[stray])}

        if repair and report.orphans:
            await self._remove_orphans(identity, points, wanted_by_owner, report)

        report.duration_ms = (time.perf_counter() - started) * 1000.0
        publish_drift(self._metrics, report)
        logger.info("knowledge vector reconcile", extra={k: v for k, v in report.as_dict().items() if k != "worst_owners"})
        return report

    async def _restore(self, identity: Any, chunk_ids: list[str], report: DriftReport) -> None:
        for start in range(0, len(chunk_ids), self._batch):
            ids = chunk_ids[start:start + self._batch]
            try:
                chunks = list(await self._documents.active_chunks(ids))
                if not chunks:
                    continue  # superseded between the two reads: nothing to restore
                result = await self._embedder.embed([c.content for c in chunks], for_query=False)
                await self._vectors.upsert(identity, [
                    VectorPoint(id=c.id.value, vector=vec, payload=self._indexes.payload_for(c))
                    for c, vec in zip(chunks, result.vectors)
                ])
                report.repaired += len(chunks)
            except Exception as exc:  # noqa: BLE001 - counted; the next run retries
                report.failures += len(ids)
                logger.warning("knowledge reconcile could not re-embed a batch",
                               extra={"size": len(ids), "error": type(exc).__name__})

    async def _remove_orphans(
        self, identity: Any, points: dict[str, set[str]], wanted: dict[str, set[str]], report: DriftReport,
    ) -> None:
        doomed: set[str] = set()
        for owner, have in points.items():
            doomed |= have - wanted.get(owner, set())
        if not doomed:
            return
        if self._grace > 0:
            # An ingest in flight has points whose rows are about to appear: look again, later.
            await asyncio.sleep(self._grace)
            for owner in {o for o in points if points[o] & doomed}:
                if owner in wanted:
                    doomed -= set(await self._documents.active_chunk_ids(owner))
        ids = sorted(doomed)
        for start in range(0, len(ids), 500):
            batch = ids[start:start + 500]
            try:
                await self._vectors.delete(identity, point_ids=batch)
                report.removed += len(batch)
            except Exception as exc:  # noqa: BLE001
                report.failures += len(batch)
                logger.warning("knowledge reconcile could not delete orphan points",
                               extra={"size": len(batch), "error": type(exc).__name__})
