#!/usr/bin/env python3
"""Move the global corpus to Qdrant Cloud Inference, and prove it is safe first (ADR-081).

Run inside the gateway (Railway: ``railway ssh``, then ``python scripts/global_corpus_backfill.py
<step>``). Every step works while ``AURA_GLOBAL_CORPUS_INFERENCE`` is still ``local``, so the
collection is full and checked before any request reads it. The order is::

    check      # the hosted model gives the same vectors as the local one (cosine >= 0.98)
    backfill   # every active global chunk into the global collection (idempotent, resumable)
    verify     # ids match the document store, and each sampled chunk finds itself
    # then set AURA_GLOBAL_CORPUS_INFERENCE=cloud, redeploy, and after a week on it:
    cleanup --confirm   # delete the global points from the shared collection (the rollback)

Only global chunks (owner = the global sentinel) are read or sent; users' documents are never
touched, and the adapter refuses anything else.

Exit status: 0 passed or done, 1 a check failed, 2 the step could not run.
"""

from __future__ import annotations

import argparse
import asyncio
import dataclasses
import json
import math
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

_ARABIC = re.compile(r"[ء-ي]")


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(x * x for x in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def _sample(ids: Sequence[str], n: int) -> list[str]:
    """``n`` ids spread evenly over the list, so one large source does not fill the sample."""
    if len(ids) <= n:
        return list(ids)
    step = len(ids) / n
    return [ids[int(i * step)] for i in range(n)]


async def _global_chunks(
    documents: Any, ids: Sequence[str], batch: int = 200
) -> list[Any]:
    chunks: list[Any] = []
    for start in range(0, len(ids), batch):
        chunks.extend(await documents.active_chunks(list(ids[start : start + batch])))
    return chunks


def _build(container: Any) -> Any:
    """The global corpus as ``cloud`` mode would build it, whatever the current mode."""
    from aura_core.adapters.qdrant_global import QdrantGlobalCorpus
    from aura_core.config.settings import global_corpus_inference_problems
    from aura_core.knowledge.global_corpus import GlobalCorpus, global_identity

    settings = container.settings
    knowledge = dataclasses.replace(settings.knowledge, global_corpus_inference="cloud")
    problems = global_corpus_inference_problems(
        knowledge, settings.infrastructure, settings.llm
    )
    if problems:
        raise SystemExit("cannot use Cloud Inference here:\n  " + "\n  ".join(problems))
    return GlobalCorpus(
        store=QdrantGlobalCorpus(
            url=settings.infrastructure.qdrant_url,
            api_key=settings.infrastructure.qdrant_api_key,
            model=knowledge.cloud_inference_model,
        ),
        embedder=container.embedder,
        identity=global_identity(
            logical_name=knowledge.global_index_name,
            schema_version=knowledge.schema_version,
            model=knowledge.cloud_inference_model,
            dimension=settings.llm.embedding_dimension,
        ),
        payload_for=container.index_manager.payload_for,
        model=knowledge.cloud_inference_model,
        batch_size=settings.llm.embedding_batch_size,
    )


async def check(container: Any, corpus: Any, *, samples: int, floor: float) -> int:
    """Embed sample global chunks both ways and compare. The hosted vectors are written to a
    throwaway collection, read back and the collection dropped."""
    from aura_core.knowledge.global_corpus import global_identity
    from aura_core.ports.storage import GLOBAL_OWNER, GlobalPoint

    ids = list(await container.documents.active_chunk_ids(GLOBAL_OWNER))
    if not ids:
        print("no active global chunks to compare", file=sys.stderr)
        return 2
    chunks = await _global_chunks(
        container.documents, _sample(ids, max(samples * 4, samples))
    )
    arabic = [c for c in chunks if _ARABIC.search(c.content)]
    other = [c for c in chunks if not _ARABIC.search(c.content)]
    picked = (arabic[: samples // 2] + other)[:samples]
    if len(picked) < samples:
        picked += [c for c in arabic[samples // 2 :]][: samples - len(picked)]

    store = corpus.store
    probe = global_identity(
        logical_name=corpus.identity.logical_name + "_check",
        schema_version=corpus.identity.schema_version,
        model=store.model,
        dimension=corpus.identity.dimension,
    )
    client = store._get_client()
    from aura_core.adapters.qdrant_store import _point_id

    try:
        await store.ensure_global_index(probe)
        await store.upsert_global(
            probe,
            [
                GlobalPoint(
                    c.id.value, text=c.content, payload={"owner_id": GLOBAL_OWNER}
                )
                for c in picked
            ],
        )
        records = await client.retrieve(
            collection_name=probe.physical_name,
            ids=[_point_id(c.id.value) for c in picked],
            with_vectors=True,
            with_payload=["_point_key"],
        )
    except Exception as exc:  # noqa: BLE001
        print(
            f"Cloud Inference did not answer: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )
        return 2
    finally:
        try:
            await client.delete_collection(probe.physical_name)
        except Exception:  # noqa: BLE001, S110
            pass

    hosted = {
        str((r.payload or {}).get("_point_key")): (r.vector or {}).get("dense")
        for r in records
    }
    local = await container.embedder.embed([c.content for c in picked], for_query=False)
    scores = [
        (
            c.id.value,
            bool(_ARABIC.search(c.content)),
            _cosine(v, hosted.get(c.id.value) or ()),
        )
        for c, v in zip(picked, local.vectors)
    ]
    worst = min(s for _i, _a, s in scores)
    print(
        json.dumps(
            {
                "local_model": getattr(container.embedder, "model_id", None),
                "hosted_model": store.model,
                "samples": len(scores),
                "arabic_samples": sum(1 for _i, a, _s in scores if a),
                "min_cosine": round(worst, 4),
                "mean_cosine": round(sum(s for *_r, s in scores) / len(scores), 4),
                "below_floor": [i for i, _a, s in scores if s < floor],
                "floor": floor,
            },
            indent=2,
        )
    )
    return 0 if worst >= floor else 1


async def backfill(container: Any, corpus: Any) -> int:
    from aura_core.ports.storage import GLOBAL_OWNER

    await corpus.ensure_ready()
    wanted = list(await container.documents.active_chunk_ids(GLOBAL_OWNER))
    present = {
        i async for batch in corpus.store.scan_global(corpus.identity) for i in batch
    }
    missing = [i for i in wanted if i not in present]
    written = 0
    for start in range(0, len(missing), 512):
        chunks = await _global_chunks(container.documents, missing[start : start + 512])
        await corpus.write(chunks)
        written += len(chunks)
        print(f"  {written}/{len(missing)} written", flush=True)
    print(
        json.dumps(
            {
                "index": corpus.identity.physical_name,
                "active_global_chunks": len(wanted),
                "already_present": len(wanted) - len(missing),
                "written": written,
                "embedded_locally_batches": corpus.local_fallbacks,
            },
            indent=2,
        )
    )
    return 0


async def verify(container: Any, corpus: Any, *, samples: int) -> int:
    from aura_core.ports.storage import GLOBAL_OWNER

    wanted = set(await container.documents.active_chunk_ids(GLOBAL_OWNER))
    present = {
        i async for batch in corpus.store.scan_global(corpus.identity) for i in batch
    }
    missing, extra = wanted - present, present - wanted

    # Each sampled chunk, asked for by its own opening words, should come back in the top 5 of
    # the fused global search -- the query embedded locally, as a live question would be.
    found = 0
    picked = await _global_chunks(
        container.documents, _sample(sorted(wanted & present), samples)
    )
    for chunk in picked:
        question = " ".join(chunk.content.split()[:24])
        vector = (await container.embedder.embed([question], for_query=True)).first
        dense, lexical = await corpus.search(question, vector, limit=5)
        if chunk.id.value in {h[0] for h in dense} | {h[0] for h in lexical}:
            found += 1
    recall = found / len(picked) if picked else 1.0
    print(
        json.dumps(
            {
                "active_global_chunks": len(wanted),
                "global_points": len(present),
                "missing": len(missing),
                "extra": len(extra),
                "missing_examples": sorted(missing)[:10],
                "self_recall_at_5": round(recall, 3),
                "sampled": len(picked),
            },
            indent=2,
        )
    )
    return 0 if not missing and recall >= 0.9 else 1


async def cleanup(container: Any, *, confirm: bool) -> int:
    from aura_core.ports.storage import GLOBAL_OWNER

    if container.settings.knowledge.global_corpus_inference != "cloud":
        print(
            "refusing: AURA_GLOBAL_CORPUS_INFERENCE is not 'cloud', so the shared collection's "
            "global points are still the live copy",
            file=sys.stderr,
        )
        return 2
    identities = await container.index_manager.identities_for_removal()
    counts = {}
    for identity in identities:
        if not confirm:
            counts[identity.physical_name] = "dry run (add --confirm)"
            continue
        counts[identity.physical_name] = await container.vectors.delete_by_filter(
            identity, filters={"owner_id": GLOBAL_OWNER}, owner_id=None
        )
    print(json.dumps({"deleted_global_points": counts}, indent=2))
    return 0


async def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    steps = parser.add_subparsers(dest="step", required=True)
    c = steps.add_parser("check")
    c.add_argument("--samples", type=int, default=40)
    c.add_argument("--floor", type=float, default=0.98)
    steps.add_parser("backfill")
    v = steps.add_parser("verify")
    v.add_argument("--samples", type=int, default=40)
    cl = steps.add_parser("cleanup")
    cl.add_argument("--confirm", action="store_true")
    args = parser.parse_args(argv)

    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    container = Container(load_settings(refresh=True, validate=False))
    await container.startup()
    corpus = None
    try:
        if args.step == "cleanup":
            return await cleanup(container, confirm=args.confirm)
        corpus = container.global_corpus or _build(container)
        if args.step == "check":
            return await check(
                container, corpus, samples=args.samples, floor=args.floor
            )
        if args.step == "backfill":
            return await backfill(container, corpus)
        return await verify(container, corpus, samples=args.samples)
    finally:
        if corpus is not None and corpus is not container.global_corpus:
            await corpus.store.close()
        await container.shutdown()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
