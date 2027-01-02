# Postgres and Qdrant drift: the vector reconciler (KAN-231)

Postgres is canonical for memory and knowledge; Qdrant holds *derived* points. They are written one
after the other with no transaction, so they drift:

| Drift | How it happens | Effect |
|---|---|---|
| **missing** point | `MemoryEngine.remember` stores the row, then upserts the point, and the upsert failed; a knowledge ingest was interrupted; a Qdrant snapshot restore went back in time | The text exists but recall/retrieval cannot find it, silently |
| **orphan** point | A superseded memory's point is left in the index on purpose; `KnowledgeEngine._remove_points` logs and swallows a failed vector delete; an erased account's vector delete failed | Dead weight that scoring pays for; for an erased account, leftover vectors |

## Measure and repair

```bash
railway ssh                                          # or: docker compose ... exec gateway
python scripts/reconcile_vectors.py --measure-only   # report per store, change nothing; exit 3 above 5% drift
python scripts/reconcile_vectors.py                  # re-embed what is missing, delete what is not wanted
python scripts/reconcile_vectors.py --store memory
```

Or `POST /api/v3/admin/index/reconcile?store=all|memory|knowledge&repair=true|false&background=true`
(admin; `background=true` answers `202` and an operation to poll, as for `/admin/index/rebuild`).

Per owner it compares the ids Postgres says should be indexed (memories recall can return: not
superseded, not expired; knowledge: `active_chunk_ids`) with the ids the index holds, so the report
names the worst owners. It never changes Postgres. It writes to the index the running embedder reads
(knowledge: the *published* index; if that index is missing or built by another embedder the store is
`skipped: index_not_ready`, because that is a rebuild, not drift).

**An ingest in flight.** A knowledge ingest upserts its points *before* it commits its rows, so for a
moment they look like orphans. A knowledge orphan is therefore deleted only if it is still unwanted after
`--orphan-grace` seconds (default 120). If one is deleted anyway the next run finds its chunks missing and
puts them back: the worst case is a delay, never a loss. Run it off-peak, not mid-bulk-import.

## After a Qdrant restore (do this every time)

1. Restore Postgres first, then Qdrant (snapshot recovery, `docs/deployment/backups.md` section 6).
2. `python scripts/reconcile_vectors.py --measure-only`: the points written since the snapshot are the
   `missing` ones. Read `missing` and `orphans` per owner.
3. `python scripts/reconcile_vectors.py`: it re-embeds them (embedding cost: one embed per missing point).
4. Run `--measure-only` again: both must be 0 (`in_step`).

If Qdrant was lost entirely (no snapshot), rebuild instead: `python scripts/rebuild_index.py --all`
(`docs/production/DISASTER_RECOVERY.md` section 7).

## Monitoring

| Signal | Meaning |
|---|---|
| `aura_vector_drift_ratio{store}` | (missing + orphans) / (expected + orphans) as measured by the last run **before** repairing. Alert `AuraVectorDrift` fires above **0.05** for 5 minutes (the constant `DRIFT_ALERT_THRESHOLD`; a test pins the alert to it) |
| `aura_vector_drift_points{store,kind}` | The counts behind it |
| `aura_vector_reconcile_repaired_total{store,kind}` | Points re-embedded (`missing`) / deleted (`orphan`) |
| `aura_vector_reconcile_last_success_timestamp_seconds{store}` | `AuraVectorReconcileStale` fires after 3 days without a success |

Because the gauge is measured before repair, it also reads high for drift that run has just fixed: that is
the evidence, and it clears at the next run. **Scheduling:** Celery beat runs `tasks.reconcile_vectors_task`
daily at 03:50 UTC where a beat exists. **Railway has no beat today**: run `scripts/reconcile_vectors.py` from a
Railway cron service (daily) or the alerts above never get a value (the stale alert is silent until the
first success, like the other cron alerts).

The same task then reads again the documents the **knowledge graph** is missing (ADR-005, "What is lost is read again")
and adds its counts to the result under `knowledge_graph`: `documents`, `missing`, `outdated`, `read_again`, `repaired`,
`failures`. A document without any fact the extractor knows counts as `missing` every night; that is not a fault.

## Evidence

`tests/unit/test_vector_reconciler.py` (12 tests): half the points of a collection dropped, then reconciled
until Postgres and the index hold the same ids (memory and knowledge), the drift gauge reads 0.5 and then 0,
superseded and forgotten rows leave no point, a failing embedder is counted and Postgres untouched, an
in-flight ingest's point survives the grace, and the alert file reads the gauge at the documented threshold.
`tests/unit/test_qdrant_scan_points.py` runs the real adapter against qdrant-client's in-process engine.
**Not proven:** nothing ran against a real Qdrant server or Qdrant Cloud; scroll over a large production
collection (millions of points) was not timed.
