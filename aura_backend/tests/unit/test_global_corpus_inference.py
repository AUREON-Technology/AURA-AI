"""The global corpus on Qdrant Cloud Inference (ADR-081).

What these pin, in order of how badly it would go wrong:

1. **A user's content never reaches the hosted-inference collection** -- not through the engine's
   routing, and not through the adapter, which refuses a non-global point before sending anything.
2. **Owner isolation still holds** when retrieval merges the shared index with the global one.
3. **Nothing changes in the default local mode**, and ``cloud`` is refused at startup unless the
   cluster is Qdrant Cloud and the local embedder is the hosted model (queries stay local).
4. The global corpus leaves the shared index, the in-process BM25 index and the reconciler, and a
   batch the cluster cannot embed is embedded locally instead of failing the ingest.
"""

from __future__ import annotations

import math
from collections.abc import AsyncIterator, Sequence
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

import pytest

from aura_core.adapters.qdrant_global import DENSE, LEXICAL, QdrantGlobalCorpus
from aura_core.config.settings import (
    InfrastructureSettings,
    KnowledgeSettings,
    LLMSettings,
    global_corpus_inference_problems,
)
from aura_core.domain.errors import (
    ConflictError,
    DependencyUnavailableError,
    InferenceUnavailableError,
    ValidationError,
)
from aura_core.domain.identifiers import DocumentId, UserId
from aura_core.domain.knowledge import IndexIdentity
from aura_core.knowledge import KnowledgeEngine
from aura_core.knowledge.global_corpus import GlobalCorpus, global_identity
from aura_core.knowledge.retrieval import sparse_terms
from aura_core.ports.storage import GLOBAL_OWNER, GlobalCorpusIndex, GlobalPoint

MODEL = "intfloat/multilingual-e5-small"


# -- fakes --------------------------------------------------------------------------------


class CountingEmbedder:
    """Wraps an embedder and counts document (ingest) and query calls separately."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.document_texts: list[str] = []
        self.query_calls = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    async def embed(self, texts: Sequence[str], *, for_query: bool = False) -> Any:
        if for_query:
            self.query_calls += 1
        else:
            self.document_texts.extend(texts)
        return await self._inner.embed(texts, for_query=for_query)


class FakeGlobalStore:
    """An in-memory :class:`GlobalCorpusIndex`. "Hosted" embedding is the same hash embedder the
    engine uses, which is what the real setup guarantees (one model on both sides)."""

    def __init__(self, embedder: Any, *, fail_inference: bool = False) -> None:
        self._embedder = embedder
        self.fail_inference = fail_inference
        self.points: dict[str, dict[str, Any]] = {}
        self.hosted_texts: list[str] = []
        self.ensured = 0

    async def ensure_global_index(self, identity: IndexIdentity) -> None:
        self.ensured += 1

    async def upsert_global(
        self, identity: IndexIdentity, points: Sequence[GlobalPoint]
    ) -> int:
        for point in points:
            if point.payload.get("owner_id") != GLOBAL_OWNER:
                raise ValidationError("non-global point")
        hosted = [p for p in points if p.vector is None]
        if hosted and self.fail_inference:
            raise InferenceUnavailableError(
                "model not enabled", dependency="qdrant-inference"
            )
        if hosted:
            self.hosted_texts.extend(p.text for p in hosted)
            result = await self._embedder.embed(
                [p.text for p in hosted], for_query=False
            )
            vectors = dict(zip((p.id for p in hosted), result.vectors))
        else:
            vectors = {}
        for point in points:
            self.points[point.id] = {
                "vector": tuple(point.vector)
                if point.vector is not None
                else tuple(vectors[point.id]),
                "sparse": dict(zip(*point.sparse)),
                "payload": dict(point.payload),
                "hosted": point.vector is None,
            }
        return len(points)

    async def search_global(self, identity, *, vector, sparse, limit, filters=None):
        def cos(a: Sequence[float], b: Sequence[float]) -> float:
            na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
            return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0

        rows = [
            (pid, row)
            for pid, row in self.points.items()
            if row["payload"].get("owner_id") == GLOBAL_OWNER
            and all(row["payload"].get(k) == v for k, v in (filters or {}).items())
        ]
        dense = (
            sorted(
                (
                    (pid, cos(vector, row["vector"]), row["payload"])
                    for pid, row in rows
                ),
                key=lambda h: h[1],
                reverse=True,
            )[:limit]
            if vector is not None
            else []
        )
        lexical: list[tuple[str, float]] = []
        if sparse:
            query = dict(zip(*sparse))
            for pid, row in rows:
                score = sum(v * row["sparse"].get(i, 0.0) for i, v in query.items())
                if score > 0:
                    lexical.append((pid, score))
            lexical.sort(key=lambda h: h[1], reverse=True)
        return dense, lexical[:limit]

    async def delete_global(self, identity, *, point_ids):
        for pid in point_ids:
            self.points.pop(pid, None)
        return len(point_ids)

    async def count_global(self, identity) -> int:
        return len(self.points)

    async def scan_global(
        self, identity, *, batch_size: int = 1000
    ) -> AsyncIterator[list[str]]:
        ids = list(self.points)
        for start in range(0, len(ids), batch_size):
            yield ids[start : start + batch_size]


@pytest.fixture
def counting(embedder) -> CountingEmbedder:
    return CountingEmbedder(embedder)


@pytest.fixture
def global_store(embedder) -> FakeGlobalStore:
    return FakeGlobalStore(embedder)


@pytest.fixture
def cloud(vectors, documents, counting, index_manager, metrics, global_store):
    """A KnowledgeEngine in cloud mode, plus the pieces a test inspects."""
    index_manager._embedder = counting
    corpus = GlobalCorpus(
        store=global_store,
        embedder=counting,
        identity=global_identity(
            logical_name="test_knowledge_global",
            schema_version=1,
            model=MODEL,
            dimension=counting.dimension,
        ),
        payload_for=index_manager.payload_for,
        model=MODEL,
        metrics=metrics,
    )
    engine = KnowledgeEngine(
        documents=documents,
        vectors=vectors,
        embedder=counting,
        index_manager=index_manager,
        metrics=metrics,
        score_threshold=0.0,
        global_corpus=corpus,
    )
    return SimpleNamespace(
        engine=engine,
        corpus=corpus,
        store=global_store,
        vectors=vectors,
        embedder=counting,
        index_manager=index_manager,
    )


PUBLIC = "Photosynthesis converts light energy into chemical energy stored in glucose."
PRIVATE = (
    "My salary review meeting with Dana is on Thursday about the photosynthesis grant."
)


async def _shared_owners(vectors, index_manager) -> set[str]:
    identity = await index_manager.resolve_for_read()
    owners: set[str] = set()
    async for batch in vectors.scan_points(identity):
        owners.update(owner for _pid, owner in batch)
    return owners


# -- 1. user content never reaches hosted inference -----------------------------------------


class TestUserContentStaysLocal:
    async def test_a_user_document_never_reaches_the_global_store(
        self, cloud, user
    ) -> None:
        await cloud.engine.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )
        assert cloud.store.points == {}
        assert cloud.store.hosted_texts == []
        assert await _shared_owners(cloud.vectors, cloud.index_manager) == {user.value}
        assert cloud.embedder.document_texts  # embedded here, as before

    async def test_the_corpus_refuses_a_user_chunk_even_if_routed_to_it(
        self, cloud, user
    ) -> None:
        await cloud.engine.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )
        chunks = await cloud.engine._documents.chunks_for(DocumentId("notes"), 1)
        with pytest.raises(ValidationError):
            await cloud.corpus.write(chunks)
        assert cloud.store.points == {}

    async def test_the_adapter_refuses_a_user_point_before_calling_qdrant(self) -> None:
        store = QdrantGlobalCorpus("https://x.cloud.qdrant.io", model=MODEL)
        store._client = SimpleNamespace(upsert=AsyncMock())
        identity = global_identity(
            logical_name="g", schema_version=1, model=MODEL, dimension=4
        )
        with pytest.raises(ValidationError):
            await store.upsert_global(
                identity,
                [
                    GlobalPoint("a", text="private", payload={"owner_id": "user-1"}),
                ],
            )
        store._client.upsert.assert_not_awaited()

    async def test_queries_are_embedded_locally(self, cloud, user) -> None:
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        hosted_before = list(cloud.store.hosted_texts)
        await cloud.engine.retrieve(
            "how does photosynthesis store energy", owner_id=user
        )
        assert cloud.embedder.query_calls >= 1
        assert cloud.store.hosted_texts == hosted_before


# -- 2. isolation in merged retrieval -------------------------------------------------------


class TestRetrievalMergesWithIsolation:
    async def test_a_user_sees_their_own_and_global_content(self, cloud, user) -> None:
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        await cloud.engine.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )

        result = await cloud.engine.retrieve("photosynthesis", owner_id=user, limit=5)
        documents = {c.chunk.document_id.value for c in result.chunks}
        assert documents == {"bio", "notes"}
        global_hit = next(
            c for c in result.chunks if c.chunk.document_id.value == "bio"
        )
        assert global_hit.chunk.content == PUBLIC  # resolved from the document store
        assert (
            global_hit.lexical_rank is not None
        )  # the global sparse ranking took part

    async def test_another_user_never_sees_a_private_document(
        self, cloud, user
    ) -> None:
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        await cloud.engine.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )

        other = await cloud.engine.retrieve(
            "photosynthesis salary Dana", owner_id=UserId("someone-else"), limit=5
        )
        assert {c.chunk.document_id.value for c in other.chunks} == {"bio"}
        anonymous = await cloud.engine.retrieve(
            "photosynthesis salary Dana", owner_id=None, limit=5
        )
        assert {c.chunk.document_id.value for c in anonymous.chunks} == {"bio"}

    async def test_include_global_false_skips_the_global_corpus(
        self, cloud, user
    ) -> None:
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        result = await cloud.engine.retrieve(
            "photosynthesis", owner_id=user, include_global=False
        )
        assert not result.chunks

    async def test_a_global_index_outage_leaves_the_users_own_results(
        self, cloud, user
    ) -> None:
        await cloud.engine.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )

        async def down(*_a, **_k):
            raise DependencyUnavailableError("down", dependency="qdrant")

        cloud.store.search_global = down
        result = await cloud.engine.retrieve("salary review", owner_id=user)
        assert {c.chunk.document_id.value for c in result.chunks} == {"notes"}


# -- 4. where the global corpus lives -------------------------------------------------------


class TestGlobalCorpusPlacement:
    async def test_global_chunks_go_to_their_own_collection_embedded_by_the_host(
        self, cloud
    ) -> None:
        result = await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        assert result.chunks and len(cloud.store.points) == result.chunks
        assert all(row["hosted"] for row in cloud.store.points.values())
        assert cloud.embedder.document_texts == []  # no local CPU spent on the corpus
        assert cloud.engine.lexical_size == 0  # and no in-process BM25 shard for it
        assert await _shared_owners(cloud.vectors, cloud.index_manager) == set()
        assert cloud.store.ensured == 1

    async def test_the_payload_never_carries_readable_text(self, cloud) -> None:
        cloud.index_manager.payload_content = (
            True  # even when the shared rule would allow it
        )
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        for row in cloud.store.points.values():
            assert (
                "content" not in row["payload"] and "heading_path" not in row["payload"]
            )
            assert row["payload"]["owner_id"] == GLOBAL_OWNER

    async def test_a_batch_the_host_cannot_embed_is_embedded_locally(
        self, cloud
    ) -> None:
        cloud.store.fail_inference = True
        result = await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        assert result.created and len(cloud.store.points) == result.chunks
        assert not any(row["hosted"] for row in cloud.store.points.values())
        assert cloud.embedder.document_texts
        assert cloud.corpus.local_fallbacks == 1

    async def test_a_new_version_and_a_delete_reach_the_global_collection(
        self, cloud
    ) -> None:
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        first = set(cloud.store.points)
        await cloud.engine.ingest(
            content=PUBLIC + " Chlorophyll absorbs mostly blue and red light.",
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        assert not first & set(cloud.store.points)  # the old version's points are gone
        assert cloud.store.points

        removed = await cloud.engine.delete_document(DocumentId("bio"), owner_id=None)
        assert removed and cloud.store.points == {}

    async def test_the_reconciler_leaves_the_global_corpus_alone(
        self, cloud, user
    ) -> None:
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        await cloud.engine.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )
        report = await cloud.engine.reconciler(orphan_grace_s=0).reconcile(repair=True)
        assert report.missing == 0 and report.repaired == 0
        assert await _shared_owners(cloud.vectors, cloud.index_manager) == {user.value}

    async def test_the_lexical_rebuild_skips_the_global_corpus(
        self, cloud, user
    ) -> None:
        await cloud.engine.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        await cloud.engine.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )
        rebuilt = await cloud.engine.rebuild_lexical_index()
        assert rebuilt == cloud.engine.lexical_size
        assert cloud.engine._lexical.ids_in(GLOBAL_OWNER) == set()


class TestLocalModeIsUnchanged:
    async def test_global_content_stays_in_the_shared_index(
        self, knowledge, user
    ) -> None:
        assert knowledge.global_corpus is None
        result = await knowledge.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        assert knowledge.lexical_size == result.chunks
        found = await knowledge.retrieve("photosynthesis", owner_id=user)
        assert {c.chunk.document_id.value for c in found.chunks} == {"bio"}

    def test_the_container_builds_no_global_corpus_by_default(self, container) -> None:
        assert container.settings.knowledge.global_corpus_inference == "local"
        assert container.global_corpus is None
        assert container.knowledge.global_corpus is None


# -- 3. settings --------------------------------------------------------------------------


def _check(
    mode: str = "cloud",
    *,
    backend: str = "qdrant",
    url: str = "https://abc.eu-central-1-0.aws.cloud.qdrant.io",
    model: str = MODEL,
    dimension: int = 384,
) -> list[str]:
    return global_corpus_inference_problems(
        KnowledgeSettings(global_corpus_inference=mode),
        InfrastructureSettings(vector_backend=backend, qdrant_url=url),
        LLMSettings(embedding_model=model, embedding_dimension=dimension),
    )


class TestSettings:
    def test_default_is_local(self) -> None:
        assert KnowledgeSettings().global_corpus_inference == "local"
        assert KnowledgeSettings.from_env().global_corpus_inference == "local"
        assert _check("local", backend="memory", url="", model="hash-embed-v1") == []

    def test_from_env(self, monkeypatch) -> None:
        monkeypatch.setenv("AURA_GLOBAL_CORPUS_INFERENCE", "Cloud")
        assert KnowledgeSettings.from_env().global_corpus_inference == "cloud"

    def test_a_good_cloud_configuration_passes(self) -> None:
        assert _check() == []
        assert _check(model="multilingual-e5-small") == []

    @pytest.mark.parametrize(
        ("kwargs", "fragment"),
        [
            ({"mode": "hosted"}, "must be one of"),
            ({"backend": "memory", "url": ""}, "AURA_VECTOR_BACKEND=qdrant"),
            ({"url": "http://qdrant:6333"}, "on this host"),
            ({"model": "BAAI/bge-small-en-v1.5"}, "AURA_EMBEDDING_MODEL"),
            ({"dimension": 768}, "dimension 768"),
        ],
    )
    def test_cloud_is_refused_when_it_cannot_work(self, kwargs, fragment) -> None:
        problems = _check(**kwargs)
        assert problems and any(fragment in p for p in problems)


# -- sparse terms -------------------------------------------------------------------------


class TestSparseTerms:
    def test_arabic_document_and_query_forms_share_terms(self) -> None:
        document, _ = sparse_terms("الطلاب يدرسون في المكتبة")
        query, values = sparse_terms("طلاب", query=True)
        assert query and set(query) <= set(document)
        assert values == (1.0,) * len(query)

    def test_ids_are_stable_sorted_and_unique(self) -> None:
        first = sparse_terms("AURA-4419 error in the gateway gateway")
        assert first == sparse_terms("AURA-4419 error in the gateway gateway")
        indices, values = first
        assert list(indices) == sorted(set(indices))
        assert all(0 <= i < 2**32 for i in indices) and all(v > 0 for v in values)

    def test_repeated_terms_saturate(self) -> None:
        indices, values = sparse_terms(
            "gateway gateway gateway gateway gateway gateway"
        )
        assert len(indices) == 1 and 1.0 < values[0] < 2.2

    def test_empty_text(self) -> None:
        assert sparse_terms("the of and") == ((), ())


# -- adapter ------------------------------------------------------------------------------


IDENTITY = global_identity(
    logical_name="aura_knowledge_global", schema_version=1, model=MODEL, dimension=4
)


def _adapter(client: Any) -> QdrantGlobalCorpus:
    store = QdrantGlobalCorpus("https://x.cloud.qdrant.io", model=MODEL)
    store._client = client
    return store


class TestQdrantAdapter:
    def test_the_identity_never_names_the_shared_collection(self) -> None:
        shared = IndexIdentity("aura_knowledge", 1, MODEL, 384)
        mine = global_identity(
            logical_name="aura_knowledge_global",
            schema_version=1,
            model=MODEL,
            dimension=384,
        )
        assert mine.physical_name != shared.physical_name
        assert "qdrant-cloud" in mine.physical_name

    def test_it_implements_the_port(self) -> None:
        assert isinstance(
            QdrantGlobalCorpus("https://x.cloud.qdrant.io", model=MODEL),
            GlobalCorpusIndex,
        )

    async def test_hosted_points_send_a_document_and_local_ones_a_vector(self) -> None:
        from qdrant_client import models

        client = SimpleNamespace(upsert=AsyncMock())
        await _adapter(client).upsert_global(
            IDENTITY,
            [
                GlobalPoint(
                    "a",
                    text="public text",
                    sparse=((3, 9), (1.0, 0.5)),
                    payload={
                        "owner_id": GLOBAL_OWNER,
                        "content": "public text",
                        "chunk_id": "a",
                    },
                ),
                GlobalPoint(
                    "b",
                    text="more",
                    vector=(0.1, 0.2, 0.3, 0.4),
                    payload={"owner_id": GLOBAL_OWNER},
                ),
            ],
        )
        points = client.upsert.await_args.kwargs["points"]
        hosted, local = points
        assert isinstance(hosted.vector[DENSE], models.Document)
        assert (
            hosted.vector[DENSE].model == MODEL
            and hosted.vector[DENSE].text == "public text"
        )
        assert hosted.vector[LEXICAL].indices == [3, 9]
        assert "content" not in hosted.payload and hosted.payload["_point_key"] == "a"
        assert (
            local.vector[DENSE] == [0.1, 0.2, 0.3, 0.4] and LEXICAL not in local.vector
        )

    async def test_an_upsert_error_on_a_hosted_batch_is_inference_unavailable(
        self,
    ) -> None:
        client = SimpleNamespace(
            upsert=AsyncMock(side_effect=RuntimeError("model not enabled"))
        )
        with pytest.raises(InferenceUnavailableError):
            await _adapter(client).upsert_global(
                IDENTITY,
                [
                    GlobalPoint("a", text="t", payload={"owner_id": GLOBAL_OWNER}),
                ],
            )
        with pytest.raises(DependencyUnavailableError) as raised:
            await _adapter(client).upsert_global(
                IDENTITY,
                [
                    GlobalPoint(
                        "a",
                        text="t",
                        vector=(0, 0, 0, 1),
                        payload={"owner_id": GLOBAL_OWNER},
                    ),
                ],
            )
        assert not isinstance(raised.value, InferenceUnavailableError)

    async def test_an_existing_collection_of_another_shape_is_never_altered(
        self,
    ) -> None:
        info = SimpleNamespace(
            config=SimpleNamespace(
                params=SimpleNamespace(
                    vectors=SimpleNamespace(size=4),
                    sparse_vectors=None,
                )
            )
        )
        client = SimpleNamespace(
            collection_exists=AsyncMock(return_value=True),
            get_collection=AsyncMock(return_value=info),
            create_collection=AsyncMock(),
            delete_collection=AsyncMock(),
        )
        with pytest.raises(ConflictError):
            await _adapter(client).ensure_global_index(IDENTITY)
        client.create_collection.assert_not_awaited()
        client.delete_collection.assert_not_awaited()

    async def test_against_a_local_qdrant(self) -> None:
        """Create, write (with local vectors -- no hosted model here), search, count, delete."""
        from qdrant_client import AsyncQdrantClient

        store = _adapter(AsyncQdrantClient(location=":memory:"))
        await store.ensure_global_index(IDENTITY)
        await store.ensure_global_index(IDENTITY)  # idempotent
        text_a, text_b = "photosynthesis light energy", "الطلاب في المكتبة"
        await store.upsert_global(
            IDENTITY,
            [
                GlobalPoint(
                    "doc:v1:0",
                    text=text_a,
                    vector=(1, 0, 0, 0),
                    sparse=sparse_terms(text_a),
                    payload={"owner_id": GLOBAL_OWNER, "document_id": "doc"},
                ),
                GlobalPoint(
                    "ar:v1:0",
                    text=text_b,
                    vector=(0, 1, 0, 0),
                    sparse=sparse_terms(text_b),
                    payload={"owner_id": GLOBAL_OWNER, "document_id": "ar"},
                ),
            ],
        )
        assert await store.count_global(IDENTITY) == 2

        dense, lexical = await store.search_global(
            IDENTITY,
            vector=(0.9, 0.1, 0, 0),
            sparse=sparse_terms("طلاب", query=True),
            limit=5,
        )
        assert dense[0][0] == "doc:v1:0" and dense[0][2]["document_id"] == "doc"
        assert [hit[0] for hit in lexical] == ["ar:v1:0"]

        only_ar, _ = await store.search_global(
            IDENTITY,
            vector=(1, 0, 0, 0),
            sparse=None,
            limit=5,
            filters={"document_id": "ar"},
        )
        assert [hit[0] for hit in only_ar] == ["ar:v1:0"]

        ids = [i async for batch in store.scan_global(IDENTITY) for i in batch]
        assert sorted(ids) == ["ar:v1:0", "doc:v1:0"]
        await store.delete_global(IDENTITY, point_ids=["ar:v1:0"])
        assert await store.count_global(IDENTITY) == 1


# -- backfill script ----------------------------------------------------------------------


def _script():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts" / "global_corpus_backfill.py"
    spec = importlib.util.spec_from_file_location("global_corpus_backfill", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)  # type: ignore[union-attr]
    return module


class TestBackfillScript:
    async def test_backfill_copies_only_global_chunks_and_verify_passes(
        self, knowledge, documents, embedder, index_manager, user
    ) -> None:
        """Run while the deployment is still local: the shared index keeps everything, and the
        global collection gets exactly the global chunks."""
        await knowledge.ingest(
            content=PUBLIC,
            title="Biology",
            document_id=DocumentId("bio"),
            owner_id=None,
        )
        await knowledge.ingest(
            content=PRIVATE,
            title="Notes",
            document_id=DocumentId("notes"),
            owner_id=user,
        )
        store = FakeGlobalStore(embedder)
        corpus = GlobalCorpus(
            store=store,
            embedder=embedder,
            identity=global_identity(
                logical_name="g",
                schema_version=1,
                model=MODEL,
                dimension=embedder.dimension,
            ),
            payload_for=index_manager.payload_for,
            model=MODEL,
        )
        container = SimpleNamespace(documents=documents, embedder=embedder)
        script = _script()

        assert await script.backfill(container, corpus) == 0
        global_ids = set(await documents.active_chunk_ids(GLOBAL_OWNER))
        assert set(store.points) == global_ids and global_ids
        assert await script.backfill(container, corpus) == 0  # idempotent
        assert await script.verify(container, corpus, samples=10) == 0

        store.points.pop(next(iter(store.points)))
        assert await script.verify(container, corpus, samples=10) == 1

    async def test_cleanup_refuses_while_the_deployment_is_local(self) -> None:
        container = SimpleNamespace(
            settings=SimpleNamespace(knowledge=KnowledgeSettings())
        )
        assert await _script().cleanup(container, confirm=True) == 2
