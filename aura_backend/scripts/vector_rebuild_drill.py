#!/usr/bin/env python3
"""Qdrant-loss drill: rebuild the knowledge and memory vectors from Postgres alone (KAN-233).

Postgres is canonical for documents, chunks and memories; Qdrant is derived. This proves it: seed a
real Postgres, index it, **lose the whole vector store**, rebuild both collections from Postgres into an
empty one, and require retrieval and recall to work again. It measures what an operator needs to size the
real thing: wall-clock for each rebuild, items per second, the number of texts embedded and the tokens
(and so the money) that costs.

What runs where:

* Postgres: a throwaway database on the server ``--admin-url`` names, migrated with ``alembic upgrade head``.
* Qdrant: the real ``QdrantVectorStore`` adapter over qdrant-client's in-process engine (no server). "Empty
  Qdrant" is a fresh client with no collections, as after a restore onto a new host.
* Embedder: the one the environment configures (``AURA_EMBEDDING_*``), else the deterministic hash embedder.
  **The timings are only as representative as that choice**: the hash embedder is thousands of times faster
  than ``multilingual-e5-small`` on CPU, so rebuild time for production is ``texts / (e5 texts-per-second)``,
  not what this prints with the hash embedder; the report says which embedder it used and gives that formula.

    python scripts/vector_rebuild_drill.py --admin-url postgresql://postgres:pw@localhost:5432/postgres \\
        --documents 120 --memories 400 --report docs/reports/vector-rebuild-drill-2026-12-15.md

Exit status 0 when every check passes, 1 when one fails, 2 on setup errors.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

OWNER_A, OWNER_B = "drill-alice", "drill-bob"
PROBES = 25   # how many seeded items are queried back, per store


def _with_database(url: str, name: str) -> str:
    return urlunsplit(urlsplit(url)._replace(path=f"/{name}"))


async def _admin(url: str, *statements: str) -> None:
    import asyncpg

    conn = await asyncpg.connect(url)
    try:
        for statement in statements:
            await conn.execute(statement)
    finally:
        await conn.close()


def _migrate(url: str) -> None:
    sqlalchemy_url = url.replace("postgresql://", "postgresql+asyncpg://", 1)
    env = {**os.environ, "DATABASE_URL": sqlalchemy_url, "AURA_DATABASE_URL": sqlalchemy_url}
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, env=env,
                            capture_output=True, text=True, timeout=600)
    if result.returncode != 0:
        raise RuntimeError(f"alembic upgrade failed:\n{result.stderr[-2000:]}")


_WHO = ["the pharmacist", "my landlord", "Dr. Okafor", "the accountant", "my sister Mona", "the plumber", "the dean",
        "my coach", "the notary", "a client in Giza", "my supervisor", "the librarian", "our neighbour", "the tailor",
        "the bank manager", "my cousin Karim", "the dentist", "the translator", "the electrician", "my tutor"]
_WHAT = ["prefers invoices in euros", "is allergic to penicillin", "moved the exam to Thursday", "lost the lease copy",
         "asked for the passport scan", "will visit Alexandria in May", "changed the pickup to the north gate",
         "needs the thesis draft by Sunday", "likes jasmine tea", "cancelled the Tuesday appointment",
         "wants a receipt for the deposit", "is learning to swim", "booked the 7am train", "forgot the keys again",
         "recommended the blue notebook", "pays rent on the fifth", "speaks only Arabic on the phone",
         "has a daughter named Laila", "sold the old scooter", "takes the metro to Maadi"]


def _memory_text(n: int, owner: str) -> str:
    """Distinct enough that a semantic embedder can tell them apart: 400 near-identical sentences would make
    "the exact memory is in the top few" a test of the embedder's resolution, not of the rebuild."""
    return f"{_WHO[n % len(_WHO)]} {_WHAT[(n * 7 + n // len(_WHO)) % len(_WHAT)]} (note {n}, {owner})."


def _document(n: int, owner: str) -> tuple[str, str]:
    topic = f"{owner}-topic-{n:04d}"
    sections = "\n\n".join(
        f"# Section {k} of {topic}\n\nThe {topic} procedure step {k} concerns zebra{n}x{k} and quokka{n}y{k}. "
        + "Operational notes follow. " * 40
        for k in range(3)
    )
    return f"Doc {topic}", sections


class _CountingEmbedder:
    """Wraps the embedder to count what a rebuild really sends to it (texts and characters)."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.texts = 0
        self.chars = 0

    def __getattr__(self, name):
        return getattr(self._inner, name)

    async def embed(self, texts, *, for_query: bool = False):
        if not for_query:
            self.texts += len(texts)
            self.chars += sum(len(t) for t in texts)
        return await self._inner.embed(texts, for_query=for_query)

    def reset(self) -> None:
        self.texts = self.chars = 0


def _build_embedder():
    from aura_core.config.settings import load_settings
    from aura_core.llm.embeddings import HashEmbeddingProvider

    settings = load_settings(refresh=True, validate=False)
    name = settings.llm.embedding_provider
    if name == "local-embeddings":
        return HashEmbeddingProvider(dimension=settings.llm.embedding_dimension, model_id=settings.llm.embedding_model)
    from aura_core.container import Container

    return Container(settings).embedder   # a real model: slower, and what the timings should come from


async def drill(args: argparse.Namespace) -> int:
    from qdrant_client import AsyncQdrantClient

    from aura_core.adapters.postgres_store import PostgresDocumentStore, PostgresMemoryStore
    from aura_core.adapters.qdrant_store import QdrantVectorStore
    from aura_core.domain.identifiers import UserId
    from aura_core.domain.memory import MemoryKind, MemoryQuery
    from aura_core.knowledge.engine import KnowledgeEngine
    from aura_core.knowledge.index_manager import IndexManager
    from aura_core.memory.engine import MemoryEngine

    suffix = uuid.uuid4().hex[:8]
    db_name = f"vecdrill_{suffix}"
    checks: list[tuple[str, bool, str]] = []
    figures: dict[str, float | int | str] = {}
    await _admin(args.admin_url, f'CREATE DATABASE "{db_name}"')
    url = _with_database(args.admin_url, db_name)
    qdrant_clients = []

    def empty_qdrant() -> QdrantVectorStore:
        store = QdrantVectorStore("http://unused")
        client = AsyncQdrantClient(location=":memory:")
        store._client = client
        qdrant_clients.append(client)
        return store

    try:
        _migrate(url)
        embedder = _CountingEmbedder(_build_embedder())
        figures["cpu_count"] = os.cpu_count() or 0
        figures["embedder"] = embedder.model_id
        figures["embedding_dimension"] = embedder.dimension
        documents, memory_store = PostgresDocumentStore(url), PostgresMemoryStore(url)

        def engines(vectors: QdrantVectorStore):
            manager = IndexManager(vectors=vectors, documents=documents, embedder=embedder, alias="drill_knowledge")
            knowledge = KnowledgeEngine(documents=documents, vectors=vectors, embedder=embedder,
                                        index_manager=manager, score_threshold=0.0)
            memory = MemoryEngine(store=memory_store, vectors=vectors, embedder=embedder,
                                  index_alias="drill_memory", duplicate_threshold=1.01,
                                  max_records_per_owner=10_000_000)
            return manager, knowledge, memory

        # -- 1. seed Postgres and index it (the "before") --------------------------------------
        vectors = empty_qdrant()
        manager, knowledge, memory = engines(vectors)
        await manager.ensure_ready()
        seeded_started = time.perf_counter()
        doc_probes: list[tuple[str, str, str]] = []
        for n in range(args.documents):
            owner = OWNER_A if n % 2 == 0 else OWNER_B
            title, body = _document(n, owner)
            await knowledge.ingest(content=body, title=title, owner_id=UserId(owner))
            if n % max(1, args.documents // PROBES) == 0:
                doc_probes.append((owner, f"zebra{n}x1 quokka{n}y1", title))
        mem_probes: list[tuple[str, str]] = []
        for n in range(args.memories):
            owner = OWNER_A if n % 3 else OWNER_B
            text = _memory_text(n, owner)
            await memory.remember(owner_id=UserId(owner), content=text, kind=MemoryKind.SEMANTIC, source="drill")
            if n % max(1, args.memories // PROBES) == 0:
                mem_probes.append((owner, text))
        figures["seed_s"] = round(time.perf_counter() - seeded_started, 2)

        async def probe_knowledge(knowledge_engine) -> int:
            hit = 0
            for owner, query, title in doc_probes:
                result = await knowledge_engine.retrieve(query, owner_id=UserId(owner), limit=5)
                hit += any(rc.chunk.metadata.get("title", title) == title or title.split()[-1] in rc.chunk.content
                           or title.split()[-1] in " ".join(rc.chunk.heading_path) for rc in result.chunks)
            return hit

        async def probe_memory(memory_engine) -> int:
            hit = 0
            for owner, text in mem_probes:
                hits = await memory_engine.recall(MemoryQuery(owner_id=UserId(owner), text=text, limit=5, min_score=0.0))
                hit += any(h.record.content == text for h in hits)
            return hit

        before_k, before_m = await probe_knowledge(knowledge), await probe_memory(memory)
        checks.append(("before the loss: every knowledge probe retrieves its document",
                       before_k == len(doc_probes), f"{before_k}/{len(doc_probes)}"))
        checks.append(("before the loss: every memory probe is recalled", before_m == len(mem_probes),
                       f"{before_m}/{len(mem_probes)}"))
        chunk_count = await vectors.count(await manager.resolve_for_read())
        memory_count = await memory_store.count_active()
        figures.update(documents=args.documents, chunks=chunk_count, memories=memory_count)

        # -- 2. the disaster: every vector gone ---------------------------------------------------
        vectors = empty_qdrant()
        manager, knowledge, memory = engines(vectors)
        lost_k, lost_m = await probe_knowledge(knowledge), await probe_memory(memory)
        checks.append(("after the loss: retrieval and recall find nothing (the failure being drilled)",
                       lost_k == 0 and lost_m == 0, f"knowledge {lost_k}, memory {lost_m}"))
        checks.append(("after the loss: Postgres is untouched",
                       await memory_store.count_active() == memory_count, f"{memory_count} memories"))

        # -- 3. rebuild both from Postgres alone --------------------------------------------------
        embedder.reset()
        started = time.perf_counter()
        target = manager.identity_for_current_embedder()
        report = await manager.build(identity=target)
        gate = await manager.evaluate_promotion(target, report=report)
        if gate.passed:
            await manager.promote(target, gate=gate, reason="drill")
        knowledge_s = time.perf_counter() - started
        knowledge_texts, knowledge_chars = embedder.texts, embedder.chars
        figures.update(knowledge_rebuild_s=round(knowledge_s, 3), knowledge_texts_embedded=knowledge_texts,
                       knowledge_chars_embedded=knowledge_chars, knowledge_chunks_per_s=round(report.chunks / max(knowledge_s, 1e-9), 1))
        checks.append(("knowledge rebuilt from Postgres and promoted", gate.passed and report.chunks == chunk_count,
                       f"{report.chunks}/{chunk_count} chunks, failures {report.failures}, gate {list(gate.failures)}"))

        embedder.reset()
        started = time.perf_counter()
        reembed = await memory.index_sync.reembed()
        memory_s = time.perf_counter() - started
        figures.update(memory_rebuild_s=round(memory_s, 3), memory_texts_embedded=embedder.texts,
                       memory_chars_embedded=embedder.chars, memories_per_s=round(reembed.embedded / max(memory_s, 1e-9), 1))
        checks.append(("memory re-embedded from Postgres and published",
                       reembed.promoted and reembed.embedded == memory_count and reembed.failures == 0,
                       f"{reembed.embedded}/{memory_count}"))

        # -- 4. verify ----------------------------------------------------------------------------
        after_k, after_m = await probe_knowledge(knowledge), await probe_memory(memory)
        checks.append(("after the rebuild: every knowledge probe retrieves its document",
                       after_k == len(doc_probes), f"{after_k}/{len(doc_probes)}"))
        checks.append(("after the rebuild: every memory probe is recalled", after_m == len(mem_probes),
                       f"{after_m}/{len(mem_probes)}"))
        drift = await memory.reconciler.reconcile(repair=False), await knowledge.reconciler(orphan_grace_s=0).reconcile(repair=False)
        checks.append(("after the rebuild: Postgres and Qdrant are in step (reconciler finds no drift)",
                       all(d.in_step for d in drift), json.dumps([d.as_dict()["drift_ratio"] for d in drift])))

        # -- 5. cost ----------------------------------------------------------------------------------
        chars = knowledge_chars + figures["memory_chars_embedded"]
        tokens = round(chars / 4)                                 # the same 4-chars-per-token estimate the codebase uses
        figures["estimated_tokens"] = tokens
        figures["estimated_cost_usd"] = round(tokens / 1_000_000 * args.price_per_million_tokens, 6)
        figures["rebuild_total_s"] = round(knowledge_s + memory_s, 3)
        await documents.close()
        await memory_store.close()
    except Exception as exc:  # noqa: BLE001
        print(f"drill setup failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        for client in qdrant_clients:
            await client.close()
        await _admin(args.admin_url, f'DROP DATABASE IF EXISTS "{db_name}" WITH (FORCE)')

    passed = all(ok for _, ok, _ in checks)
    text = _report(passed, checks, figures, args)
    print(text)
    if args.report:
        Path(args.report).parent.mkdir(parents=True, exist_ok=True)
        Path(args.report).write_text(text, encoding="utf-8")
    return 0 if passed else 1


def _report(passed: bool, checks, figures, args) -> str:
    lines = [f"# Qdrant-loss rebuild drill - {datetime.now(timezone.utc):%Y-%m-%d}", "",
             f"Result: **{'PASS' if passed else 'FAIL'}**. Embedder `{figures.get('embedder')}` "
             f"(dimension {figures.get('embedding_dimension')}); Postgres is real, Qdrant is the real adapter over "
             "qdrant-client's in-process engine started empty; no content is printed.", "",
             "| Check | Result | Detail |", "|---|---|---|"]
    lines += [f"| {name} | {'pass' if ok else 'FAIL'} | {detail} |" for name, ok, detail in checks]
    lines += ["", "## Measured", "", "| Figure | Value |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in figures.items()]
    lines += ["", "## Reading the numbers", "",
              f"- Embedding price assumed: **{args.price_per_million_tokens} USD per million tokens** "
              "(`--embedding-price-per-million-tokens`; 0 for a self-hosted embedder, whose cost is CPU time).",
              "- **Production RTO** for the vector tier = `(chunks + memories) / texts-per-second of the production embedder` "
              "+ the fixed steps. This run's rate is for the embedder named above; with the hash embedder it is far faster "
              "than `multilingual-e5-small` on CPU. Re-run with `AURA_EMBEDDING_PROVIDER=sentence-transformers "
              "AURA_EMBEDDING_MODEL=intfloat/multilingual-e5-small` on the real host to get the figure to quote.",
              "- **RPO for the vector tier is 0 for content**: nothing in Qdrant is unique. Only the index is lost, and it is "
              "rebuilt from the Postgres rows (the Postgres RPO is the backup interval)."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--admin-url", required=True, help="superuser DSN of a server where throwaway databases may be created")
    parser.add_argument("--documents", type=int, default=120)
    parser.add_argument("--memories", type=int, default=400)
    parser.add_argument("--embedding-price-per-million-tokens", dest="price_per_million_tokens", type=float, default=0.0)
    parser.add_argument("--report", help="write the markdown report here")
    return asyncio.run(drill(parser.parse_args(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
