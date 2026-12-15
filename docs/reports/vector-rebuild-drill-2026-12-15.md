# Qdrant-loss rebuild drill - 2026-12-15

Result: **PASS**. Embedder `intfloat/multilingual-e5-small#doc-prefix-707ad539` (dimension 384); Postgres is real, Qdrant is the real adapter over qdrant-client's in-process engine started empty; no content is printed.

| Check | Result | Detail |
|---|---|---|
| before the loss: every knowledge probe retrieves its document | pass | 30/30 |
| before the loss: every memory probe is recalled | pass | 25/25 |
| after the loss: retrieval and recall find nothing (the failure being drilled) | pass | knowledge 0, memory 0 |
| after the loss: Postgres is untouched | pass | 400 memories |
| knowledge rebuilt from Postgres and promoted | pass | 360/360 chunks, failures 0, gate [] |
| memory re-embedded from Postgres and published | pass | 400/400 |
| after the rebuild: every knowledge probe retrieves its document | pass | 30/30 |
| after the rebuild: every memory probe is recalled | pass | 25/25 |
| after the rebuild: Postgres and Qdrant are in step (reconciler finds no drift) | pass | [0.0, 0.0] |

## Measured

| Figure | Value |
|---|---|
| cpu_count | 4 |
| embedder | intfloat/multilingual-e5-small#doc-prefix-707ad539 |
| embedding_dimension | 384 |
| seed_s | 37.23 |
| documents | 120 |
| chunks | 360 |
| memories | 400 |
| knowledge_rebuild_s | 15.588 |
| knowledge_texts_embedded | 360 |
| knowledge_chars_embedded | 402180 |
| knowledge_chunks_per_s | 23.1 |
| memory_rebuild_s | 1.888 |
| memory_texts_embedded | 400 |
| memory_chars_embedded | 25122 |
| memories_per_s | 211.8 |
| estimated_tokens | 106826 |
| estimated_cost_usd | 0.002137 |
| rebuild_total_s | 17.476 |

## Reading the numbers

- Embedding price assumed: **0.02 USD per million tokens** (`--embedding-price-per-million-tokens`; 0 for a self-hosted embedder, whose cost is CPU time).
- **Production RTO** for the vector tier = `(chunks + memories) / texts-per-second of the production embedder` + the fixed steps. This run's rate is for the embedder named above; with the hash embedder it is far faster than `multilingual-e5-small` on CPU. Re-run with `AURA_EMBEDDING_PROVIDER=sentence-transformers AURA_EMBEDDING_MODEL=intfloat/multilingual-e5-small` on the real host to get the figure to quote.
- **RPO for the vector tier is 0 for content**: nothing in Qdrant is unique. Only the index is lost, and it is rebuilt from the Postgres rows (the Postgres RPO is the backup interval).
