"""The global corpus on hosted inference (ADR-081).

When ``AURA_GLOBAL_CORPUS_INFERENCE=cloud``, chunks whose owner is the global sentinel are written
to their own collection and embedded by Qdrant Cloud Inference instead of this host's model. This
class is the one place the :class:`~aura_core.knowledge.engine.KnowledgeEngine` talks to that
collection through: it builds the points (no readable text in the payload, the sparse vector from
AURA's own tokenizer), falls back to local embedding for a batch the cluster could not embed, and
searches with the query vector the engine already computed locally.

Users' content never passes through here. The engine routes only global chunks to :meth:`write`,
and the adapter refuses anything else (``adapters/qdrant_global.require_global``).
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from ..domain.errors import InferenceUnavailableError, ValidationError
from ..domain.knowledge import Chunk, IndexIdentity
from ..ports.storage import GLOBAL_OWNER, GlobalCorpusIndex, GlobalPoint
from .retrieval import sparse_terms

logger = logging.getLogger(__name__)

__all__ = ["GlobalCorpus", "global_identity"]


def global_identity(
    *, logical_name: str, schema_version: int, model: str, dimension: int
) -> IndexIdentity:
    """The global collection's identity. The ``qdrant-cloud/`` prefix keeps its physical name
    apart from the shared index's even though the model is the same one (ADR-007, ADR-081)."""
    return IndexIdentity(
        logical_name=logical_name,
        schema_version=schema_version,
        embedding_model_id=f"qdrant-cloud/{model}",
        dimension=dimension,
    )


class GlobalCorpus:
    """Writes, searches and deletes the global corpus in its hosted-inference collection."""

    #: The payload keys that would carry readable text; dropped whatever the payload rule says.
    _TEXT_KEYS = ("content", "heading_path")

    def __init__(
        self,
        *,
        store: GlobalCorpusIndex,
        embedder: Any,
        identity: IndexIdentity,
        payload_for: Callable[[Chunk], Mapping[str, Any]],
        model: str,
        batch_size: int = 64,
        metrics: Any = None,
    ) -> None:
        self._store = store
        self._embedder = embedder
        self._identity = identity
        self._payload_for = payload_for
        self._model = model
        self._batch = max(1, batch_size)
        self._metrics = metrics
        self._ready = False
        self._ready_lock = asyncio.Lock()
        #: Batches embedded locally because the cluster could not, since this process started.
        self.local_fallbacks = 0

    @property
    def identity(self) -> IndexIdentity:
        return self._identity

    @property
    def store(self) -> GlobalCorpusIndex:
        return self._store

    @staticmethod
    def is_global(chunk: Chunk) -> bool:
        return chunk.owner_id is None or chunk.owner_id.value == GLOBAL_OWNER

    async def ensure_ready(self) -> None:
        if self._ready:
            return
        async with self._ready_lock:
            if not self._ready:
                await self._store.ensure_global_index(self._identity)
                self._ready = True

    def _point(
        self, chunk: Chunk, vector: Sequence[float] | None = None
    ) -> GlobalPoint:
        if not self.is_global(chunk):
            raise ValidationError(
                "a user's chunk was routed to the global corpus",
                details={"chunk": chunk.id.value},
            )
        payload = {
            k: v
            for k, v in self._payload_for(chunk).items()
            if k not in self._TEXT_KEYS
        }
        return GlobalPoint(
            chunk.id.value,
            text=chunk.content,
            payload=payload,
            sparse=sparse_terms(chunk.content),
            vector=vector,
        )

    async def write(self, chunks: Sequence[Chunk]) -> None:
        """Upsert global chunks, letting the cluster embed them; a batch it cannot embed is
        embedded here instead and written to the same collection (same model, so the vectors
        compare). Raises if even that fails: a partly written document must not be recorded as
        ingested."""
        if not chunks:
            return
        await self.ensure_ready()
        for start in range(0, len(chunks), self._batch):
            batch = list(chunks[start : start + self._batch])
            points = [self._point(c) for c in batch]
            try:
                await self._store.upsert_global(self._identity, points)
            except InferenceUnavailableError as exc:
                self.local_fallbacks += 1
                logger.warning(
                    "hosted inference unavailable; embedding a global batch locally",
                    extra={"size": len(batch), "error": str(exc)[:200]},
                )
                if self._metrics is not None:
                    self._metrics.embedding_failures_total.labels(
                        provider="qdrant-cloud-inference", reason="ingest"
                    ).inc()
                embeddings = await self._embedder.embed(
                    [c.content for c in batch], for_query=False
                )
                await self._store.upsert_global(
                    self._identity,
                    [self._point(c, v) for c, v in zip(batch, embeddings.vectors)],
                )
            if self._metrics is not None:
                self._metrics.chunks_indexed_total.inc(len(batch))

    async def search(
        self,
        text: str,
        vector: Sequence[float] | None,
        *,
        limit: int,
        filters: Mapping[str, Any] | None = None,
        lexical: bool = True,
    ) -> tuple[list[tuple[str, float, Mapping[str, Any]]], list[tuple[str, float]]]:
        """``(dense hits, sparse hits)`` from the global collection. Never raises: a global
        index that cannot answer leaves the turn with the user's own results, as a dense outage
        already leaves it with lexical ones."""
        sparse = sparse_terms(text, query=True) if lexical else None
        if vector is None and not (sparse and sparse[0]):
            return [], []
        try:
            return await self._store.search_global(
                self._identity,
                vector=vector,
                sparse=sparse,
                limit=limit,
                filters=filters,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "global corpus search unavailable", extra={"error": type(exc).__name__}
            )
            return [], []

    async def delete(self, point_ids: Sequence[str]) -> None:
        """Best effort, like the shared index's cleanup: the tombstone already hides the chunks."""
        if not point_ids:
            return
        try:
            await self._store.delete_global(self._identity, point_ids=list(point_ids))
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "global corpus cleanup after delete failed",
                extra={"error": type(exc).__name__},
            )

    async def count(self) -> int:
        return await self._store.count_global(self._identity)

    def status(self) -> dict[str, Any]:
        return {
            "mode": "cloud",
            "index": self._identity.physical_name,
            "model": self._model,
            "local_fallbacks": self.local_fallbacks,
        }
