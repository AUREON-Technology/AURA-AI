# ADR-032 data migration and index rebuild on Railway (KAN-81)

Status: **prepared, not executed.** `aura_backend/scripts/adr032_migration_report.py` is tested
with stub steps (`tests/unit/test_adr032_migration_report.py`) and was run against the real
scripts only far enough to confirm it stops, correctly, when no data key is configured. No
production data has been touched. Design: `docs/architecture/032-personal-os-single-store.md`.

## What runs

| Step | Script | Effect |
|---|---|---|
| 1 | `reencrypt_fields.py` | seal legacy plaintext memories/records, move rows off a retired key, re-wrap each user's data key |
| 2 | `move_personal_os_records.py` | copy `aura_personal_os_records` into the synced tables (non-destructive; the old table is only read) |
| 3 | `rebuild_index.py --all` | rebuild, gate and promote the knowledge index (previous index kept for rollback), **and re-embed the memory index** (KAN-226) |

All three are idempotent and print counts and ids, never content. The orchestrator runs every
dry run first and starts the writing pass only if **all** of them exit 0.

## Before

1. Release at or after migration `0019` (`/health/ready` -> `schema.revision`).
2. `AURA_DATA_ENCRYPTION_KEYS` set on the gateway (new key first, old keys after it).
3. A fresh backup: `docs/deployment/backups.md` (run the cron once, or `pre-migration-backup.sh`).

## Run

```bash
railway ssh                                   # into the gateway service
python scripts/adr032_migration_report.py                           # dry runs; read the report
python scripts/adr032_migration_report.py --apply --out /tmp/adr032.md
cat /tmp/adr032.md                            # paste into docs/reports/ADR032_MIGRATION_<date>.md
```

Complete the "Sign-off" table at the end of the report by hand. Do not drop an old encryption key
until step 1 reports no rows left under it.

## Rollback

Step 1: re-run with the old key still configured. Step 2: nothing to undo (the source table is
unchanged; delete the copied rows only with an operator-written statement, since users may have
edited them). Step 3: `POST /api/v3/admin/index/rollback` or point the alias back (ADR-007).

## Evidence

The report file is the evidence. Commit it under `docs/reports/` with the date, then update the
status line of `docs/architecture/032-personal-os-single-store.md`.

## Memory re-embed after an embedder change (KAN-226)

Memory vectors live in a collection named after the embedding model and dimension, and Postgres
(`aura_memories`) is the source of truth. After `AURA_EMBEDDING_MODEL` changes (every production
deploy does this once, because `hash-embed-v1` is refused there), `recall` reads an empty
collection and returns nothing, **with no error**. Signals:

- `/health/ready` -> `memory_index.matches_embedder == false` (`needs_reembed`, `coverage`),
  `GET /api/v3/admin/memory/index`, gauge `aura_memory_index_mismatch`, alert `AuraMemoryIndexMismatch`.
- Fix: `railway ssh`, then `python scripts/rebuild_index.py --memory --dry-run` (shows status),
  then `python scripts/rebuild_index.py --memory`; or `POST /api/v3/admin/memory/reindex`
  (`?background=true` returns `202` and an operation to poll). Both scan every active memory, embed
  in batches, upsert into the new collection and publish it under the memory alias. Idempotent;
  superseded and expired memories are skipped; the old collection stays for rollback; nothing is
  published if any batch failed to embed (exit status 1), so the mismatch keeps showing.
- The reconciler (`docs/deployment/vector-reconciler.md`, KAN-231) repairs per-owner drift; this
  job repairs a whole-index change.
