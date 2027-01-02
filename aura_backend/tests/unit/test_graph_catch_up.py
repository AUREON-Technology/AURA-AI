"""The nightly check that reads again the documents the knowledge graph is missing."""

from __future__ import annotations

import pytest

from aura_core.adapters.memory_stores import InMemoryGraphStore
from aura_core.domain.errors import DependencyUnavailableError
from aura_core.domain.identifiers import DocumentId, UserId
from aura_core.knowledge import KnowledgeEngine, RuleEntityExtractor
from aura_core.knowledge.graph_catch_up import GraphCatchUp, _document_of

ALICE = UserId("alice")
WHO_WORKS_WHERE = "Sarah Chen works at Acme Corp. Sarah Chen reports to Omar Farouk."


class _Graph(InMemoryGraphStore):
    """Throws away a whole document while ``down``, as a stopped transaction did."""

    down = False

    async def apply(self, delta, *, owner_id) -> None:
        if self.down:
            raise DependencyUnavailableError("deadlock detected", dependency="postgres")
        await super().apply(delta, owner_id=owner_id)

    async def retire_document(self, document_id, **kw) -> int:
        if self.down:
            raise DependencyUnavailableError("deadlock detected", dependency="postgres")
        return await super().retire_document(document_id, **kw)


@pytest.fixture
def graph() -> _Graph:
    return _Graph()


@pytest.fixture
def engine(vectors, documents, embedder, index_manager, safety, graph, metrics) -> KnowledgeEngine:
    return KnowledgeEngine(
        documents=documents, vectors=vectors, embedder=embedder, index_manager=index_manager,
        safety=safety, graph=graph, extractor=RuleEntityExtractor(), metrics=metrics)


async def _ingest(engine, name: str, text: str, owner=ALICE) -> None:
    await engine.ingest(document_id=DocumentId(name), title=name, content=text, owner_id=owner)


async def _names(graph, owner=ALICE) -> set[str]:
    return {e.name for e in await graph.find_entities(owner_id=owner)}


@pytest.mark.parametrize("owner", [ALICE, None])
async def test_a_document_whose_facts_were_lost_is_read_again(engine, graph, owner) -> None:
    graph.down = True
    await _ingest(engine, "who:is:v2:who", WHO_WORKS_WHERE, owner)
    graph.down = False
    assert await _names(graph, owner) == set()

    report = await engine.graph_catch_up().run()
    assert (report.documents, report.missing, report.repaired, report.failures) == (1, 1, 1, 0)
    assert "Sarah Chen" in await _names(graph, owner)
    # Nothing is left to do, and nothing is counted twice.
    before = await graph.find_entities(owner_id=owner)
    again = await engine.graph_catch_up().run()
    assert (again.missing, again.read_again) == (0, 0)
    assert await graph.find_entities(owner_id=owner) == before


async def test_what_only_the_old_version_said_is_retired(engine, graph) -> None:
    await _ingest(engine, "chart", WHO_WORKS_WHERE)
    graph.down = True
    await _ingest(engine, "chart", "Mona Adel works at Nile Labs Inc.")
    graph.down = False
    assert "Sarah Chen" in await _names(graph)

    report = await engine.graph_catch_up().run()
    assert (report.missing, report.outdated, report.repaired) == (1, 1, 1)
    names = await _names(graph)
    assert "Mona Adel" in names and "Sarah Chen" not in names


async def test_measuring_changes_nothing(engine, graph) -> None:
    graph.down = True
    await _ingest(engine, "chart", WHO_WORKS_WHERE)
    graph.down = False
    report = await engine.graph_catch_up().run(repair=False)
    assert (report.missing, report.read_again) == (1, 0)
    assert await _names(graph) == set()


async def test_one_failure_does_not_stop_the_others(engine, graph, documents) -> None:
    graph.down = True
    for n in range(3):
        await _ingest(engine, f"doc{n}", f"{WHO_WORKS_WHERE} Page {n}.")
    graph.down = False
    real = graph.apply

    async def apply(delta, *, owner_id) -> None:
        if delta.source.startswith("doc1@"):
            raise DependencyUnavailableError("away", dependency="postgres")
        await real(delta, owner_id=owner_id)

    graph.apply = apply
    report = await engine.graph_catch_up().run()
    assert (report.read_again, report.repaired, report.failures) == (3, 2, 1)


async def test_a_run_is_bounded_and_the_next_day_picks_other_documents(engine, graph, documents) -> None:
    for n in range(8):
        await _ingest(engine, f"empty{n}", f"nothing to see here, number {n}")
    read: dict[str, set[str]] = {}
    real = documents.active_chunks

    async def active_chunks(ids):
        read[day].update(i.split(":")[0] for i in ids)
        return await real(ids)

    documents.active_chunks = active_chunks
    catch_up = GraphCatchUp(documents=documents, graph=graph, pipeline=engine._graph_pipeline, max_documents=3)
    for day in ("2027-01-01", "2027-01-02"):
        read[day] = set()
        report = await catch_up.run(today=day)
        assert (report.missing, report.read_again, report.repaired) == (8, 3, 0)
        assert len(read[day]) == 3
    assert read["2027-01-01"] != read["2027-01-02"]


async def test_a_document_deleted_meanwhile_leaves_no_facts(engine, graph) -> None:
    graph.down = True
    await _ingest(engine, "secret", WHO_WORKS_WHERE)
    graph.down = False
    real = graph.apply

    async def apply(delta, *, owner_id) -> None:
        await engine.delete_document(DocumentId("secret"), owner_id=ALICE)
        await real(delta, owner_id=owner_id)

    graph.apply = apply
    report = await engine.graph_catch_up().run()
    assert report.repaired == 0
    assert await _names(graph) == set()


async def test_owners_stay_apart(engine, graph) -> None:
    graph.down = True
    await _ingest(engine, "chart", WHO_WORKS_WHERE)
    graph.down = False
    await engine.graph_catch_up().run()
    assert await _names(graph, UserId("bob")) == set() and await _names(graph, None) == set()


def test_no_graph_means_no_check(vectors, documents, embedder, index_manager) -> None:
    engine = KnowledgeEngine(documents=documents, vectors=vectors, embedder=embedder, index_manager=index_manager)
    assert engine.graph_catch_up() is None


@pytest.mark.parametrize(("chunk", "document"), [
    ("doc:v3:0", ("doc", 3)), ("a:v2:b:v10:7", ("a:v2:b", 10)), ("no-version", None), (":v1:0", None), ("doc:vx:1", None),
])
def test_a_chunk_id_names_its_document(chunk, document) -> None:
    assert _document_of(chunk) == document
