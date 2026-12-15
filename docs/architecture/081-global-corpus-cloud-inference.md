# ADR-081 — Public knowledge corpus embedded by Qdrant Cloud Inference (opt-in)

**Status:** Accepted 2026-12-15 (owner asked to build the plan in
`docs/plans/qdrant-cloud-inference_plan.md`). Built and TESTED locally
(`tests/unit/test_global_corpus_inference.py`); not deployed. Off by default
(`AURA_GLOBAL_CORPUS_INFERENCE=local`). ·
**Reads with:** ADR-007 (Postgres canonical, indexes derived), ADR-030 and ADR-033 (gated hosted
inference), FSA-018 (no readable text in an off-host vector store)

## Context

AURA runs its own embedding model (`intfloat/multilingual-e5-small`, 384 dims) for every chunk it
indexes, including the public corpus the learning sources fill (`owner_id = "global"`). Re-indexing
that corpus costs gateway CPU and RAM, and a slow refresh has already starved the web worker once.

Qdrant Cloud, where AURA's vectors already live, now embeds text for free with the same model
(Cloud Inference). Sending the public corpus there moves that work off the gateway. The rule
"no inference leaves our infrastructure" (`tests/architecture/test_no_external_inference.py`)
covers model calls on user data; this ADR records a narrow, deliberate exception to it.

## Decision

1. **Only public text leaves.** Chunks owned by `global` are embedded by Qdrant. User documents,
   memories and every query stay on the local model. The adapter refuses a non-global chunk
   (`GlobalCorpus._point` raises), and the payload never carries `content` or `heading_path`
   (FSA-018 still holds: Qdrant sees the text for inference but does not store it).
2. **Separate collection.** Global chunks go to their own collection
   (`AURA_KNOWLEDGE_GLOBAL_INDEX_NAME`, default `aura_knowledge_global`, with the usual identity
   suffix) holding a named dense vector and a `lexical` sparse vector with Qdrant's IDF modifier.
   The shared collection keeps user points only, so a user's search cost no longer grows with the
   public corpus.
3. **Same model, same space.** Cloud mode is refused at start-up unless `AURA_EMBEDDING_MODEL`
   is the cloud model and the dimension matches, because queries are still embedded locally and
   must land in the same vector space. The backfill script's `check` step measures this
   (cosine ≥ 0.98 on sampled chunks) before any switch.
4. **Lexical search moves with it.** Sparse vectors come from AURA's own Arabic-aware tokenizer
   (`retrieval.sparse_terms`), not `qdrant/bm25`, so global lexical matching behaves as before.
   The in-process BM25 index stops holding global chunks in cloud mode (less gateway RAM).
5. **Retrieval** runs the user's dense + lexical search and the global search side by side, merges
   global dense hits into the dense ranking by cosine, and adds global sparse hits as their own
   ranking in RRF. Isolation is unchanged: the global search always filters on `owner_id = global`.
   A Qdrant outage on the global side returns no global hits and never fails the turn.
6. **Fallback.** If hosted inference fails during ingest, the batch is embedded locally and written
   with vectors to the same collection (`local_fallbacks` in health, metric counter).

## Gate

`AURA_GLOBAL_CORPUS_INFERENCE=cloud` is its own explicit opt-in. `AURA_ALLOW_HOSTED_INFERENCE`
(ADR-030) neither implies nor covers it. Validation refuses cloud mode when the vector backend is
not Qdrant, the Qdrant URL is on this host (no Cloud Inference there), or the model or dimension
differs from the cloud model.

## Rollout and rollback

1. Owner confirms the Qdrant cluster's Inference tab lists multilingual-e5-small and that
   `AURA_EMBEDDING_MODEL` on the gateway is the same model.
2. `python scripts/global_corpus_backfill.py check`, then `backfill`, then `verify`.
3. Set `AURA_GLOBAL_CORPUS_INFERENCE=cloud` and redeploy. The reconciler skips the `global` owner
   in the shared collection from then on.
4. After a week, `python scripts/global_corpus_backfill.py cleanup --confirm` removes the old global
   points from the shared collection.

Rollback: set the mode back to `local`. Until `cleanup` runs, the old points are still there; after
it, the reconciler re-embeds the missing global chunks locally on its next pass.

## Consequences

- Gateway CPU and RAM for public re-indexing drop; user data handling is unchanged.
- Qdrant Cloud becomes a processor of public corpus text (not stored). This is the only text that
  leaves AURA's infrastructure for inference without ADR-030/033.
- Two collections to watch instead of one; health shows `knowledge.global_inference` and, in cloud
  mode, the global collection's status.
