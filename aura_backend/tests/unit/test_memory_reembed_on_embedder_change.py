"""KAN-226: an embedder change must not silently blind memory recall.

The memory index's physical name includes the embedding model, so switching the embedder (which
every production deploy does once: the hash embedder is refused there) points recall at an empty
collection. Recall used to return ``[]`` with no signal; now readiness and a gauge say so, and a
re-embed from Postgres restores every memory.
"""

from __future__ import annotations

import pytest

from aura_core.adapters import InMemoryMemoryStore, InMemoryVectorStore
from aura_core.domain.identifiers import UserId
from aura_core.domain.memory import MemoryKind, MemoryQuery
from aura_core.llm import HashEmbeddingProvider
from aura_core.memory import MemoryEngine

N = 25
ALIAS = "reembed_memory"


class _Gauge:
    def __init__(self) -> None:
        self.values: list[float] = []

    def set(self, value: float) -> None:
        self.values.append(value)


class _Metrics:
    """Only what memory touches; every counter is a no-op, the gauge records."""

    def __init__(self) -> None:
        self.memory_index_mismatch = _Gauge()

    def __getattr__(self, name):  # counters / histograms
        class _Noop:
            def labels(self, *a, **k): return self
            def inc(self, *a, **k): return None
            def observe(self, *a, **k): return None
            def set(self, *a, **k): return None
        return _Noop()


def _engine(store, vectors, embedder, metrics) -> MemoryEngine:
    return MemoryEngine(store=store, vectors=vectors, embedder=embedder, index_alias=ALIAS,
                        metrics=metrics, duplicate_threshold=1.01, max_records_per_owner=1000)


async def _recall_all(engine: MemoryEngine, owner: UserId, texts: list[str]) -> set[str]:
    found: set[str] = set()
    for text in texts:
        hits = await engine.recall(MemoryQuery(owner_id=owner, text=text, limit=3, min_score=0.5))
        found.update(h.record.content for h in hits)
    return found


@pytest.fixture
def parts():
    return InMemoryMemoryStore(), InMemoryVectorStore(), _Metrics()


class TestReembedAfterEmbedderChange:
    async def test_seed_switch_embedder_recall_empty_then_reembed_restores_all(self, parts) -> None:
        store, vectors, metrics = parts
        owner = UserId("reembed-user")
        embedder_a = HashEmbeddingProvider(dimension=128, model_id="hash-embed-v1")
        embedder_b = HashEmbeddingProvider(dimension=128, model_id="multilingual-e5-small")
        texts = [f"Memory number {i} is about the topic zebra{i}x and quokka{i}y." for i in range(N)]

        engine_a = _engine(store, vectors, embedder_a, metrics)
        for text in texts:
            await engine_a.remember(owner_id=owner, content=text, kind=MemoryKind.SEMANTIC,
                                    source="test")
        assert await store.count(owner) == N
        assert await _recall_all(engine_a, owner, texts) == set(texts)
        assert (await engine_a.index_sync.status(max_age_s=0))["matches_embedder"] is True

        # The deploy switches embedders: same Postgres rows, a different (empty) collection.
        engine_b = _engine(store, vectors, embedder_b, metrics)
        assert await _recall_all(engine_b, owner, texts) == set()          # silent blindness...
        status = await engine_b.index_sync.status(max_age_s=0)
        assert status["matches_embedder"] is False                          # ...now reported
        assert status["needs_reembed"] is True
        assert status["indexed_points"] == 0 and status["active_memories"] == N
        assert metrics.memory_index_mismatch.values[-1] == 1

        report = await engine_b.index_sync.reembed()
        assert report.embedded == N and report.failures == 0 and report.promoted is True

        assert await _recall_all(engine_b, owner, texts) == set(texts)     # all N back
        status = await engine_b.index_sync.status(max_age_s=0)
        assert status["matches_embedder"] is True and status["coverage"] == 1.0
        assert metrics.memory_index_mismatch.values[-1] == 0
        published = await vectors.resolve_alias(ALIAS)
        assert published == engine_b.index_identity or (
            published.physical_name == engine_b.index_identity.physical_name)

    async def test_reembed_skips_superseded_and_is_idempotent(self, parts) -> None:
        store, vectors, metrics = parts
        owner = UserId("reembed-user-2")
        engine = _engine(store, vectors, HashEmbeddingProvider(dimension=128, model_id="m1"), metrics)
        old = await engine.remember(owner_id=owner, content="The manager is Sara.",
                                    subject="manager", source="t")
        await engine.remember(owner_id=owner, content="The manager is Omar.", subject="manager",
                              source="t", corrects_subject=True)
        engine2 = _engine(store, vectors, HashEmbeddingProvider(dimension=128, model_id="m2"), metrics)
        first = await engine2.index_sync.reembed()
        second = await engine2.index_sync.reembed()
        assert first.embedded == 1 and second.embedded == 1          # only the active one
        assert await vectors.count(engine2.index_identity) == 1       # no duplicates, no stale point
        assert old.id.value not in {  # the superseded point was not carried over
            pid for pid in vectors._indexes[engine2.index_identity.physical_name]}

    async def test_a_failed_batch_is_not_published(self, parts) -> None:
        store, vectors, metrics = parts
        owner = UserId("reembed-user-3")
        good = HashEmbeddingProvider(dimension=128, model_id="g1")
        await _engine(store, vectors, good, metrics).remember(
            owner_id=owner, content="fact one", source="t")

        class _Broken(HashEmbeddingProvider):
            async def embed(self, texts, *, for_query=False):
                if not for_query:
                    raise RuntimeError("backend down")
                return await super().embed(texts, for_query=for_query)

        engine = _engine(store, vectors, _Broken(dimension=128, model_id="g2"), metrics)
        report = await engine.index_sync.reembed()
        assert report.failures == 1 and report.promoted is False
        assert (await engine.index_sync.status(max_age_s=0))["matches_embedder"] is False


async def test_readiness_reports_the_memory_index(container) -> None:
    health = await container.health()
    assert health["memory_index"]["matches_embedder"] is True
    assert health["healthy"] in (True, False)  # informational: never gates readiness
