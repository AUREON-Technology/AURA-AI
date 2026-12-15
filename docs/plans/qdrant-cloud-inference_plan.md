# Plan: Qdrant Cloud Inference for the global knowledge corpus

Status: **built, not deployed** (2026-12-15, owner said "Build it"). Off by default
(`AURA_GLOBAL_CORPUS_INFERENCE=local`), so merging changes nothing live. Recorded in ADR-081.

## As built (where the code differs from the plan below)
- The adapter is its own file, `aura_core/adapters/qdrant_global.py` (`QdrantGlobalCorpus`), and the
  engine side is `aura_core/knowledge/global_corpus.py` (`GlobalCorpus`), not new methods on
  `qdrant_store.py`.
- The global collection uses a physical name from `global_identity()` (no alias); its logical name
  is `AURA_KNOWLEDGE_GLOBAL_INDEX_NAME` (default `aura_knowledge_global`).
- `search_global` sends the dense and sparse requests in one `query_batch_points` call and the
  engine fuses them with the user's rankings by RRF (global dense hits join the dense ranking by
  cosine; global sparse hits are their own ranking), instead of server-side RRF.
- `verify` checks that the global collection holds exactly the active global chunks and that each
  sampled chunk finds itself in its top 5 (self recall ≥ 0.9), instead of `evaluate_promotion`.
- In cloud mode the reconciler skips the `global` owner in the shared collection. After a rollback to
  `local`, the reconciler re-embeds missing global chunks locally on its own, so no manual re-ingest
  is needed.
- Cloud mode is its own opt-in: it is a deliberate exception to the "no inference leaves our
  infrastructure" rule, for public corpus text only, and `AURA_ALLOW_HOSTED_INFERENCE` does not
  cover it (ADR-081).

## Goal
On 2026-12-15 the owner received Qdrant's newsletter saying every Qdrant-hosted embedding model is now
free on every Managed Cloud cluster, with embedding and search in one request. The owner asked to
"plan it for the corpus": let the **global (public) knowledge corpus** use Qdrant Cloud Inference,
while users' private documents, memories and queries stay on AURA's local embedder.

What it buys AURA:
- **Ingest work off the Railway worker.** A knowledge refresh ("Run now") no longer runs the
  embedding model on AURA-AI's CPU for every global chunk; Qdrant embeds the text it receives.
- **Global keyword index out of process memory.** The in-process BM25 index (`BM25Index`) holds the
  global corpus in every gateway worker and rebuilds it on start. Moving the global group to sparse
  vectors in Qdrant removes that memory and start-up time as the corpus grows.
- **Server-side hybrid search for the global corpus** (dense + sparse fused in one Qdrant request).

What it does **not** buy (correcting the first read of the newsletter): the local embedding model
stays loaded. AURA embeds every query once per turn and shares that vector with memory recall, the
semantic cache and per-user documents (`aura_core/llm/turn_embeddings.py`, KAN-111), so the model
cannot leave AURA-AI's memory.

## What the code does today (main @ `8e6f02f`, 2026-12-15)
- **One collection for everyone.** Global and per-user chunks share the alias `aura_knowledge`
  (`KnowledgeSettings.index_alias`). A point's `owner_id` payload is a user id or the sentinel
  `GLOBAL_OWNER = "global"` (`aura_core/ports/storage.py`); the owner filter is applied inside the
  Qdrant query (`aura_core/adapters/qdrant_store.py::_owner_filter`).
- **Index identity** = logical name + schema version + embedding model id + dimension
  (`IndexIdentity.physical_name`, ADR-007). Promotion is an atomic alias repoint
  (`aura_core/knowledge/index_manager.py`).
- **Dense embeddings** are made in-process by `SentenceTransformerProvider`
  (`aura_core/llm/embeddings.py`). Deploy docs name `intfloat/multilingual-e5-small`, 384 dims
  (`deploy/.env.example`, `docs/deployment/control-plane.md`). AURA adds the E5 prefixes itself
  (`query: ` / `passage: `, `settings.py::_embedding_prefix`). **The live Railway value of
  `AURA_EMBEDDING_MODEL` was not readable from this session, so the live model is unconfirmed**;
  step 1 below confirms it.
- **Lexical half** is an in-process `BM25Index` grouped by owner key, with AURA's Arabic folding and
  light stemming (`aura_core/knowledge/retrieval.py::tokenize`, `aura_core/text/arabic.py`), rebuilt
  from the document store on start (`KnowledgeEngine._converge_lexical`). Dense and lexical hits are
  fused by RRF in `KnowledgeEngine.retrieve`.
- **FSA-018**: an off-host Qdrant never receives readable content in payloads
  (`vector_payload_content_enabled`); retrieval rebuilds text from the owner-scoped document store.
- Global content is written through `KnowledgeEngine.ingest(owner_id=None)` from three places:
  `learning/knowledge_refresh.py` (source refresh), `api/knowledge.py` (admin uploads) and
  `adaptation/knowledge.py` (connector elements).
- `qdrant-client==1.19.0` is locked (`aura_backend/requirements.lock`).

## What Qdrant hosts (Qdrant docs, read 2026-12-15)
| Kind | Model | Dims |
|---|---|---|
| Dense | `intfloat/multilingual-e5-small` | 384 |
| Dense | `mixedbread-ai/mxbai-embed-large-v1` | 1024 |
| Dense | `sentence-transformers/all-minilm-l6-v2` | 384 |
| Sparse | `prithivida/splade_pp_en_v1` (English only) | - |
| Sparse | `qdrant/bm25` (runs inside the cluster) | - |
| Multivector | `answerdotai/answerai-colbert-small-v1` | 96 |

- `multilingual-e5-small` is the model AURA already uses, so **no model change and no re-embed of
  user data**. Qdrant adds the E5 `query:`/`passage:` prefixes itself, so AURA must send raw text.
- That model, MiniLM and ColBERT run in Qdrant's **US** region for every cluster. Only public corpus
  text goes there under this plan.
- Free-tier clusters get only a subset of the models (the docs don't say which); clusters created
  before 2025-07-07 need Inference switched on, which restarts the cluster.
- miniCOIL is not in the hosted list. `qdrant/bm25` takes one `language` per vector (stemmer and
  stopwords), which fits a mixed Arabic and English corpus poorly.
- The input text is not stored by Qdrant unless AURA puts it in the payload.

Sources: qdrant.tech/documentation/cloud/inference, /documentation/inference/cloud-inference,
/documentation/inference/inference-bm25, /documentation/embeddings/qdrant-cloud-inference.

## Decisions (owner approved by asking to build, 2026-12-15)
1. **Scope: global corpus only.** Points whose owner is a user are never sent as text. Enforced in
   the adapter, not just by callers (a guard that raises if any `owner_id != "global"`).
2. **Dense: `intfloat/multilingual-e5-small` via Cloud Inference for global ingest.** Queries keep
   the local vector (already computed each turn), so no user query text leaves AURA.
3. **Sparse: AURA's own tokenizer, stored as Qdrant sparse vectors with the `idf` modifier**, not
   hosted `qdrant/bm25`. Reasons: keeps today's Arabic folding and stemming exactly, keeps query
   text off Qdrant (FSA-018 spirit), and one tokenizer serves Arabic and English together. Token
   ids are a stable 32-bit hash of the token. Hosted `qdrant/bm25` stays an option if a later
   evaluation shows it scores better.
4. **A separate global collection** (`aura_knowledge_global` alias), not named vectors in the shared
   one. Cloud Inference and the sparse vector then touch only public points, and the shared
   collection's schema is unchanged.
5. **No readable text in the global collection's payload** (FSA-018 stays as is). Retrieval keeps
   resolving text from the document store. Allowing public text in payload is out of scope.
6. **A setting with fallback**: `AURA_GLOBAL_CORPUS_INFERENCE=local|cloud`, default `local`.

## Backend (`aura_backend/aura_core`)
**Settings** (`config/settings.py`, `KnowledgeSettings`)
- `global_corpus_inference: str = "local"` (`AURA_GLOBAL_CORPUS_INFERENCE`), `local|cloud`.
- `global_index_alias: str = "aura_knowledge_global"` (`AURA_KNOWLEDGE_GLOBAL_INDEX_ALIAS`).
- `cloud_inference_model: str = "intfloat/multilingual-e5-small"`.
- Validation: `cloud` requires `vector_backend=qdrant`, a non-local `AURA_QDRANT_URL`, and the
  local embedder to be the same model and dimension (else startup fails naming the variable).

**Port** (`ports/storage.py`)
- New optional capability `GlobalCorpusIndex` (Protocol): `ensure_global_index`, `upsert_global(
  identity, chunks_text_and_payload, sparse)`, `search_global(identity, dense_vector, sparse_query,
  limit, filters)` returning dense and sparse rankings, `delete_global(point_ids)`, `count_global`.
  The in-memory store gets a fake implementation for tests.

**Adapter** (`adapters/qdrant_store.py`)
- Second client built with `cloud_inference=True` (lazy, like today's).
- `ensure_global_index`: named vectors `dense` (384, cosine) + sparse `lexical` (`modifier=IDF`);
  payload indexes as today. Never recreates (same rule as `ensure_index`).
- `upsert_global`: `PointStruct(vector={"dense": Document(text, model), "lexical": SparseVector})`.
  **Guard**: raises `ValidationError` if any payload `owner_id` is not `GLOBAL_OWNER`.
- On a Cloud Inference error (model not enabled, quota, timeout) the call raises a typed
  `InferenceUnavailableError`; the engine then embeds that batch locally and upserts plain vectors
  into the same collection (same model, compatible vectors), logs a warning and counts a metric.
- `search_global`: one `query_points` with two `Prefetch` (dense vector from the local query
  embedding; sparse vector from AURA's tokenizer) fused with RRF server side.

**Knowledge engine** (`knowledge/engine.py`, `knowledge/retrieval.py`)
- `sparse_vector(text)` in `retrieval.py`: `tokenize()` + term counts → indices/values (shared by
  documents and queries).
- `_embed_and_write`: when `cloud` and the chunks are global, call `upsert_global` (no local
  embedding); user chunks unchanged.
- `retrieve`: when `cloud` and `include_global`, run four searches concurrently: user dense (owner
  filter without global), user lexical (in-process, user group only), and the global fused search;
  RRF over the three rankings, then the existing rerank, floor and MMR.
- Global group dropped from the in-process `BM25Index` when `cloud` (skip in `_converge_lexical`
  and `_lexical_search`), which is the memory saving.
- Retire, delete, reconcile, `erase_owner` (never touches global) and counts learn the second
  collection: `_retire_chunks`, `delete_document`, `_remove_points`, `KnowledgeReconciler`,
  `IndexManager.status`.

**Index manager** (`knowledge/index_manager.py`)
- `global_identity()`: logical name `aura_knowledge_global`, embedding id
  `qdrant-cloud/intfloat/multilingual-e5-small`, 384, so it never collides with the shared
  collection's name. Alias set on first build.

**Backfill and cleanup** (`scripts/global_corpus_backfill.py`, run with `railway ssh`)
- `check`: embeds 40 sample global chunks (Arabic and English) both locally and through Cloud
  Inference; passes only if every pair has cosine ≥ 0.98, and prints the cluster version and
  whether both models answer. This proves decision 2 before anything moves.
- `backfill`: reads every active global chunk from the document store (`iter_all_chunks`) and
  upserts into the global collection in batches of 64; idempotent; prints counts.
- `verify`: global point count equals active global chunk count; runs the retrieval evaluation set
  (`IndexManager.evaluate_promotion`) against both paths; recall must not drop.
- `cleanup --confirm`: deletes `owner_id=global` points from the shared collection. Run only after
  a week on `cloud`, since those points are the rollback.

**ADR**: `docs/architecture/081-global-corpus-cloud-inference.md` records decisions 1-6.

## Contract
No API, client or console change. `/health/ready` gains `knowledge.global_inference: local|cloud`
and the global point count; additive.

## Rollout
1. **Owner, on Qdrant Cloud:** open the cluster's Inference tab; confirm Inference is on and
   `intfloat/multilingual-e5-small` is listed (on a free-tier cluster it may not be). If the cluster
   predates July 2025, enabling Inference restarts it, so pick a quiet time. Turning on MFA for the
   Qdrant login is advised but separate.
2. **Owner, on Railway AURA-AI:** confirm `AURA_EMBEDDING_MODEL=intfloat/multilingual-e5-small`. If
   it is another model, the global corpus needs a one-time re-index and this plan needs a decision.
3. Merge the build (setting stays `local`; nothing changes live).
4. `python scripts/global_corpus_backfill.py check`, then `backfill`, then `verify`.
5. Owner sets `AURA_GLOBAL_CORPUS_INFERENCE=cloud`; redeploy. Press Run now once; confirm the
   refresh report and a few Arabic and English questions.
6. After a week: `cleanup --confirm`.

**Rollback:** set `AURA_GLOBAL_CORPUS_INFERENCE=local` and redeploy. Reads go back to the shared
collection, which still has the global points until step 6. Global documents ingested while on
`cloud` exist only in the global collection; after rollback the reconciler re-embeds them locally.

## Tests
- Settings: defaults, validation errors for `cloud` with memory backend or mismatched model.
- Adapter (mocked `AsyncQdrantClient`): `upsert_global` sends `Document` only for global points and
  raises on a user point; sparse vector shape; collection created with `dense` + `lexical`/IDF;
  never recreated; inference error maps to `InferenceUnavailableError`.
- Engine: user ingest never calls `upsert_global`; global ingest in `cloud` never calls the local
  embedder (and does on fallback); retrieval merges user and global hits and still honours the
  owner filter (another user's document never appears); global group absent from `BM25Index`.
- `sparse_vector`: Arabic folding and stemming give the same ids for document and query forms.
- Architecture tests (`tests/architecture`) stay green (adapter-only import of `qdrant_client`).
- Live: the `check` and `verify` steps above; no unit test can prove the hosted model matches.

## Out of scope
- Users' documents, memories and queries (stay local, by decision 1).
- Hosted `qdrant/bm25`, SPLADE or ColBERT re-ranking (possible later evaluations).
- Readable public text in the global payload.
- PiPNN indexing, disk scale-down and the Qdrant Cloud MCP/CLI from the same newsletter.
