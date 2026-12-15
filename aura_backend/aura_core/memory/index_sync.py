"""Memory vector-index lifecycle: re-embed after an embedder change, and say when it is needed.

Why this exists (KAN-226). A memory index's physical name carries the embedding model and its
dimension (``IndexIdentity.physical_name``), so changing ``AURA_EMBEDDING_MODEL`` -- which every
production deploy does once, because the hash embedder is refused there -- points
``MemoryEngine`` at a different, empty collection. ``recall`` then returns ``[]`` without an error,
and nothing showed it: knowledge has ``IndexManager`` (build, gate, promote) and a mismatch gauge,
memory had neither.

Postgres is the source of truth for memory (the vector point is derived, ADR-004/ADR-007), so the
repair is the same shape as the knowledge one: scan ``aura_memories``, embed in batches, upsert into
the identity the running embedder needs, then publish that identity under the memory alias. The
old collection is left in place, for rollback, exactly as a knowledge rebuild leaves its
predecessor.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Sequence

from ..domain.identifiers import UserId
from ..domain.knowledge import IndexIdentity
from ..domain.memory import MemoryRecord
from ..observability.logging import get_logger
from ..ports.llm import EmbeddingProvider
from ..ports.storage import MemoryStore, VectorPoint, VectorStore

__all__ = ["MemoryIndexSync", "ReembedReport", "memory_point_payload"]

logger = get_logger("memory.index")

#: Fraction of a store's active memories that must have a vector point in the index the running
#: embedder reads before recall is considered healthy. Below it, most of what the user told AURA
#: is invisible to recall, which is the failure this module exists to surface. Not 1.0: a single
#: failed upsert (drift, KAN-231) must not page anyone -- the reconciler repairs that.
DEFAULT_MIN_COVERAGE = 0.9


def memory_point_payload(record: MemoryRecord, *, payload_content: bool) -> dict[str, Any]:
    """The vector payload for a memory: identity and scope always, the subject only when the
    vector store is allowed to hold readable text (audit FSA-018). One definition, used by the
    write path and by every rebuild, so a rebuilt point is indistinguishable from a written one."""
    return {
        "memory_id": record.id.value,
        "kind": str(record.kind),
        "owner_id": record.owner_id.value,
        **({"subject": record.subject or ""} if payload_content else {}),
        "scope": record.scope,
        # What forget_source filters on (audit FSA-066).
        "source": record.provenance.source,
    }


@dataclass(frozen=True, slots=True)
class ReembedReport:
    identity: IndexIdentity
    owners: int
    scanned: int
    embedded: int
    failures: int
    duration_ms: float
    promoted: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.identity.physical_name, "owners": self.owners, "scanned": self.scanned,
            "embedded": self.embedded, "failures": self.failures,
            "duration_ms": round(self.duration_ms, 1), "promoted": self.promoted,
        }


class MemoryIndexSync:
    """Re-embed and mismatch detection for the memory index."""

    def __init__(
        self,
        *,
        store: MemoryStore,
        vectors: VectorStore,
        embedder: EmbeddingProvider,
        identity: IndexIdentity,
        alias: str,
        payload_content: bool = True,
        metrics: Any = None,
        clock: Any = None,
        batch_size: int = 64,
        min_coverage: float = DEFAULT_MIN_COVERAGE,
        status_ttl_s: float = 120.0,
    ) -> None:
        self._store = store
        self._vectors = vectors
        self._embedder = embedder
        self._identity = identity
        self._alias = alias
        self._payload_content = payload_content
        self._metrics = metrics
        self._clock = clock
        self._batch_size = max(1, min(batch_size, embedder.max_batch_size))
        self._min_coverage = min_coverage
        self._status_ttl_s = status_ttl_s
        self._cached: tuple[float, dict[str, Any]] | None = None

    @property
    def identity(self) -> IndexIdentity:
        return self._identity

    # -- status ------------------------------------------------------------------------

    async def status(self, *, max_age_s: float | None = None) -> dict[str, Any]:
        """What readiness reports about memory recall (informational; never gates readiness).

        ``matches_embedder`` is false when memories exist that the index the running embedder
        reads cannot return: the published identity differs from the required one, or fewer than
        ``min_coverage`` of the active memories have a point in it. Cached for ``status_ttl_s``
        because readiness is probed often and this counts every owner's rows.
        """
        ttl = self._status_ttl_s if max_age_s is None else max_age_s
        now = time.monotonic()
        if self._cached is not None and now - self._cached[0] < ttl:
            return self._cached[1]
        required = self._identity.physical_name
        published_identity = await self._vectors.resolve_alias(self._alias)
        published = published_identity.physical_name if published_identity else None
        active = await self._store.count_active()
        exists = await self._vectors.index_exists(self._identity)
        points = await self._vectors.count(self._identity) if exists else 0
        coverage = 1.0 if active == 0 else min(1.0, points / active)
        alias_stale = published is not None and published != required and active > 0
        mismatch = alias_stale or coverage < self._min_coverage
        result = {
            "published": published,
            "required": required,
            "active_memories": active,
            "indexed_points": points,
            "coverage": round(coverage, 4),
            "matches_embedder": not mismatch,
            "needs_reembed": mismatch,
        }
        if self._metrics is not None:
            self._metrics.memory_index_mismatch.set(1 if mismatch else 0)
        self._cached = (now, result)
        return result

    def invalidate(self) -> None:
        self._cached = None

    # -- re-embed ----------------------------------------------------------------------

    async def reembed(
        self, *, owner_id: UserId | None = None, publish: bool = True,
    ) -> ReembedReport:
        """Embed every active memory (of ``owner_id``, or of every owner) into the identity the
        running embedder needs, then publish it. Idempotent: a point is upserted by memory id, so
        a re-run after a partial failure repairs the rest and duplicates nothing.

        Superseded and expired records are skipped -- recall ignores them -- which also means a
        rebuilt index carries none of the superseded points the write path leaves behind.
        Publication is withheld when any batch failed: an index missing memories must keep
        reading as a mismatch, not report healthy.
        """
        started = time.perf_counter()
        await self._vectors.ensure_index(self._identity)
        owners = [owner_id] if owner_id is not None else list(await self._store.owner_ids())
        scanned = embedded = failures = 0
        for owner in owners:
            offset = 0
            while True:
                page = await self._store.list_for_owner(owner, limit=self._batch_size, offset=offset)
                if not page:
                    break
                offset += len(page)
                live = [r for r in page if r.is_active]
                scanned += len(page)
                if not live:
                    continue
                try:
                    result = await self._embedder.embed([r.content for r in live], for_query=False)
                    points = [
                        VectorPoint(
                            id=r.id.value, vector=vec,
                            payload=memory_point_payload(r, payload_content=self._payload_content),
                        )
                        for r, vec in zip(live, result.vectors)
                    ]
                    await self._vectors.upsert(self._identity, points)
                    embedded += len(points)
                except Exception as exc:  # noqa: BLE001 - counted, never half-promote
                    failures += len(live)
                    logger.warning(
                        "memory re-embed batch failed",
                        extra={"size": len(live), "error": type(exc).__name__},
                    )
        promoted = False
        if publish and failures == 0 and owner_id is None:
            await self._vectors.set_alias(self._alias, self._identity)
            promoted = True
        self.invalidate()
        duration = (time.perf_counter() - started) * 1000.0
        report = ReembedReport(self._identity, len(owners), scanned, embedded, failures,
                               duration, promoted)
        logger.info("memory re-embed complete", extra=report.as_dict())
        await self.status(max_age_s=0)  # refresh the gauge
        return report
