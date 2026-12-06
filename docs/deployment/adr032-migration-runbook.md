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
| 3 | `rebuild_index.py` | rebuild, gate and promote the knowledge index (previous index kept for rollback) |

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
