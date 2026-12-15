"""KAN-231: Postgres and Qdrant drift apart; the reconciler measures and repairs it.

Postgres is canonical for memory and knowledge, Qdrant derived, and they are written one after the
other with no transaction. These tests make them disagree on purpose (drop half the points; leave
points behind for rows that are gone) and require the reconciler to put them back in step, and the
drift metric and its alert to say so.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from aura_core.domain.identifiers import UserId
from aura_core.domain.memory import MemoryKind, MemoryQuery
from aura_core.domain.reconcile import DRIFT_ALERT_THRESHOLD
from aura_core.observability.metrics import Metrics

ALICE, BOB = UserId("alice"), UserId("bob")
REPO = Path(__file__).resolve().parents[3]


def _value(metrics: Metrics, name: str, **labels) -> float | None:
    return metrics.registry.get_sample_value(f"aura_{name}", labels)


async def _point_ids(vectors, identity, owner: str | None = None) -> set[str]:
    found: set[str] = set()
    async for batch in vectors.scan_points(identity):
        found |= {pid for pid, who in batch if owner is None or who == owner}
    return found


class TestMemory:
    @pytest.fixture
    def metrics(self) -> Metrics:
        return Metrics(enabled=True)

    @pytest.fixture
    def engine(self, vectors, embedder, metrics, events, clock):
        from aura_core.adapters import InMemoryMemoryStore
        from aura_core.memory import MemoryEngine

        return MemoryEngine(store=InMemoryMemoryStore(), vectors=vectors, embedder=embedder,
                            index_alias="rec_memory", metrics=metrics, event_bus=events, clock=clock,
                            duplicate_threshold=1.01)

    async def _seed(self, engine, owner, n):
        return [await engine.remember(owner_id=owner, content=f"{owner.value} fact {i}: unique wording {i * 7919}",
                                      source="t") for i in range(n)]

    async def test_half_the_points_dropped_then_reconciled_postgres_and_qdrant_match(
        self, engine, vectors, metrics
    ) -> None:
        records = await self._seed(engine, ALICE, 12) + await self._seed(engine, BOB, 8)
        identity = engine.index_identity
        wanted = {r.id.value for r in records}
        assert await _point_ids(vectors, identity) == wanted

        dropped = sorted(wanted)[::2]                                   # every second point: half
        await vectors.delete(identity, point_ids=dropped)
        assert await vectors.count(identity) == len(wanted) - len(dropped)

        measured = await engine.reconciler.reconcile(repair=False)       # measure only
        assert (measured.missing, measured.orphans, measured.repaired) == (10, 0, 0)
        assert measured.drift_ratio == pytest.approx(0.5)
        assert _value(metrics, "vector_drift_ratio", store="memory") == pytest.approx(0.5)
        assert await vectors.count(identity) == len(wanted) - len(dropped), "measuring repairs nothing"

        repaired = await engine.reconciler.reconcile()
        assert repaired.repaired == 10 and repaired.failures == 0
        assert await _point_ids(vectors, identity) == wanted             # the same ids, not only the same count
        assert await vectors.count(identity) == await engine._store.count_active() == 20
        assert (await engine.reconciler.reconcile(repair=False)).in_step
        assert _value(metrics, "vector_reconcile_repaired_total", store="memory", kind="missing") == 10
        # And recall sees every one of them again.
        for owner, text in ((ALICE, records[0].content), (BOB, records[-1].content)):
            hits = await engine.recall(MemoryQuery(owner_id=owner, text=text, limit=3, min_score=0.5))
            assert any(h.record.content == text for h in hits)

    async def test_superseded_and_forgotten_rows_leave_no_point_behind(self, engine, vectors) -> None:
        old = await engine.remember(owner_id=ALICE, content="The manager is Sara.", subject="manager", source="t")
        new = await engine.remember(owner_id=ALICE, content="The manager is Omar.", subject="manager",
                                    source="t", corrects_subject=True)
        gone = await engine.remember(owner_id=ALICE, content="Something to be deleted from Postgres only.", source="t")
        await engine._store.delete(gone.id, owner_id=ALICE)             # the row goes, the point stays
        identity = engine.index_identity
        assert {old.id.value, gone.id.value} <= await _point_ids(vectors, identity)

        report = await engine.reconciler.reconcile()

        assert report.orphans == 2 and report.removed == 2 and report.missing == 0
        assert await _point_ids(vectors, identity) == {new.id.value}

    async def test_points_of_an_owner_with_no_rows_are_removed_and_other_owners_untouched(
        self, engine, vectors
    ) -> None:
        mine = await self._seed(engine, ALICE, 3)
        theirs = await self._seed(engine, BOB, 2)
        for record in theirs:                                           # an erased account whose vector delete failed
            await engine._store.delete(record.id, owner_id=BOB)
        report = await engine.reconciler.reconcile()
        assert report.removed == 2
        assert await _point_ids(vectors, engine.index_identity) == {r.id.value for r in mine}

    async def test_a_failing_embedder_is_counted_and_nothing_is_lost(self, engine, vectors) -> None:
        records = await self._seed(engine, ALICE, 4)
        await vectors.delete(engine.index_identity, point_ids=[records[0].id.value])

        async def broken(*a, **k):
            raise RuntimeError("embedding backend down")

        engine._embedder.embed = broken                                  # type: ignore[method-assign]
        report = await engine.reconciler.reconcile()
        assert report.failures == 1 and report.repaired == 0 and report.missing == 1
        assert len(await engine._store.list_for_owner(ALICE)) == 4, "Postgres is never touched"


class TestKnowledge:
    @pytest.fixture
    async def corpus(self, knowledge, index_manager):
        await index_manager.ensure_ready()
        for owner, tag in ((ALICE, "alice"), (BOB, "bob"), (None, "global")):
            for n in range(3):
                body = "\n\n".join(f"# Section {n}.{k}\n\n{tag} document {n} paragraph {k} " + "lorem ipsum " * 60
                                   for k in range(3))
                await knowledge.ingest(content=body, title=f"{tag}-{n}", owner_id=owner)
        return knowledge

    async def test_half_the_points_dropped_then_reconciled_postgres_and_qdrant_match(
        self, corpus, vectors, documents, index_manager
    ) -> None:
        metrics = Metrics(enabled=True)
        identity = await index_manager.resolve_for_read()
        wanted = set()
        for owner in await documents.active_owner_keys():
            wanted |= set(await documents.active_chunk_ids(owner))
        assert len(wanted) >= 9 and await _point_ids(vectors, identity) == wanted

        dropped = sorted(wanted)[::2]
        await vectors.delete(identity, point_ids=dropped)

        reconciler = corpus.reconciler(orphan_grace_s=0)
        reconciler._metrics = metrics
        measured = await reconciler.reconcile(repair=False)
        assert measured.missing == len(dropped) and measured.repaired == 0
        assert measured.drift_ratio == pytest.approx(len(dropped) / len(wanted))
        assert _value(metrics, "vector_drift_ratio", store="knowledge") > DRIFT_ALERT_THRESHOLD

        repaired = await reconciler.reconcile()
        assert repaired.repaired == len(dropped) and repaired.failures == 0
        assert await _point_ids(vectors, identity) == wanted
        assert await vectors.count(identity) == len(wanted)
        assert (await reconciler.reconcile(repair=False)).in_step
        assert _value(metrics, "vector_drift_ratio", store="knowledge") == 0

    async def test_a_deleted_documents_leftover_points_are_removed(self, corpus, vectors, documents, index_manager) -> None:
        identity = await index_manager.resolve_for_read()
        victim = (await documents.list_active(owner_id=ALICE))[0]
        chunks = [c.id.value for c in await documents.chunks_for(victim.id, victim.version)]
        await documents.tombstone(victim.id, owner_id=ALICE)             # Postgres says deleted; the vector delete "failed"
        assert set(chunks) <= await _point_ids(vectors, identity)

        report = await corpus.reconciler(orphan_grace_s=0).reconcile()

        assert report.orphans == len(chunks) == report.removed
        assert not set(chunks) & await _point_ids(vectors, identity)

    async def test_a_point_whose_row_appears_during_the_grace_is_kept(
        self, corpus, vectors, documents, index_manager, embedder
    ) -> None:
        """An ingest writes its points before its rows: an in-flight one must not be deleted."""
        from aura_core.ports.storage import VectorPoint

        identity = await index_manager.resolve_for_read()
        await vectors.upsert(identity, [VectorPoint("inflight-chunk", embedder._vector("x"),
                                                    {"owner_id": ALICE.value, "chunk_id": "inflight-chunk"})])

        class _Arrives:
            """Reports the in-flight chunk as active from the second look on, as when the ingest commits."""
            def __init__(self, inner): self.inner, self.looks = inner, 0
            def __getattr__(self, name): return getattr(self.inner, name)
            async def active_chunk_ids(self, owner_key):
                ids = list(await self.inner.active_chunk_ids(owner_key))
                if owner_key == ALICE.value:
                    self.looks += 1
                    if self.looks > 1:
                        ids.append("inflight-chunk")
                return ids

        reconciler = corpus.reconciler(orphan_grace_s=0.01)
        reconciler._documents = _Arrives(documents)
        report = await reconciler.reconcile()
        assert report.orphans == 1 and report.removed == 0
        assert "inflight-chunk" in await _point_ids(vectors, identity)

    async def test_an_index_that_cannot_answer_is_skipped_not_repaired(self, knowledge) -> None:
        report = await knowledge.reconciler(orphan_grace_s=0).reconcile()   # nothing published yet
        assert report.skipped == "index_not_ready" and report.missing == 0 and report.repaired == 0


class TestAlertAndWiring:
    @pytest.mark.parametrize("path", ["deploy/monitoring/alerts/aura.yml",
                                      "aura_backend/aura_core/control/assets/aura-alerts.yml"])
    def test_the_drift_alert_reads_the_gauge_at_the_documented_threshold(self, path) -> None:
        groups = yaml.safe_load((REPO / path).read_text())["groups"]
        rules = {r["alert"]: r for g in groups for r in g["rules"] if "alert" in r}
        rule = rules["AuraVectorDrift"]
        metric, op, threshold = rule["expr"].split()
        assert (metric, op) == ("aura_vector_drift_ratio", ">")
        assert float(threshold) == DRIFT_ALERT_THRESHOLD
        # Dropping half the points measures 0.5: well past it. A tidy index measures 0: nowhere near.
        assert 0.5 > float(threshold) > 0.0
        assert "aura_vector_reconcile_last_success_timestamp_seconds" in rules["AuraVectorReconcileStale"]["expr"]

    def test_the_two_alert_files_still_agree(self) -> None:
        assert (REPO / "deploy/monitoring/alerts/aura.yml").read_text() == \
               (REPO / "aura_backend/aura_core/control/assets/aura-alerts.yml").read_text()

    async def test_the_container_runs_both_and_one_failing_does_not_stop_the_other(self, container) -> None:
        container.memory.reconciler  # builds
        done = await container.reconcile_vectors(repair=True, orphan_grace_s=0)
        assert set(done) == {"memory", "knowledge"}

        class _Broken:
            def reconciler(self, **kw): raise RuntimeError("boom")

        container.knowledge = _Broken()
        done = await container.reconcile_vectors(repair=False, orphan_grace_s=0)
        assert "error" in done["knowledge"] and done["memory"]["store"] == "memory"
