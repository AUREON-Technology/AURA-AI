# Retention purges and Celery Beat on Railway (KAN-83)

Status: **being set up (2026-12-16).** Three services run the background plane on Railway:
`aura-worker` (`realtime`), `aura-learning-worker` (`learning`) and `aura-beat`. Their settings
are recorded in `deploy/railway/services.json` (Railway does not read that file; the dashboard
holds the live values) and pinned by `tests/unit/test_deploy_robustness.py`
(`TestRailwayBackgroundServices`). Until they deploy, no scheduled task runs on Railway (the
gateway schedules nothing). `aura_backend/scripts/run_retention_now.py` still proves the purges
by hand.

## What the schedule does

From `aura_backend/celery_app.py`, all queued on `realtime`:

| Entry | When | Effect |
|---|---|---|
| `purge-audit-and-telemetry` | daily 03:20 UTC | delete audit events and turn telemetry older than `AURA_AUDIT_RETENTION_DAYS` (365) / `AURA_TELEMETRY_RETENTION_DAYS` (90); `0` keeps the table |
| `purge-idempotency-keys` | hourly | delete expired `Idempotency-Key` rows (bounds table size only) |

## 1. Prove it once by hand (no new service needed)

```bash
railway ssh -- python /app/scripts/run_retention_now.py
```

One JSON line: effective retention and the rows removed (counts only). Run it twice; the second
run must report 0 purged.

## 2. The Beat and worker services

Beat only schedules; workers consume. All three use the gateway's repository, root directory
(`aura_backend`) and Dockerfile, with their own start command:

| Service | Start command | Notes |
|---|---|---|
| `aura-beat` | `celery -A celery_app beat --loglevel=info --schedule=/var/lib/aura/celerybeat-schedule` | **exactly one replica**: two Beats send every task twice. The schedule file is under `/var/lib/aura`, not `/app` as in compose: the image runs as the `aura` user, which cannot write `/app` (compose runs these as root). |
| `aura-worker` | `celery -A tasks worker -Q realtime -c 2 --loglevel=info --max-tasks-per-child=200` | same as compose's `worker-realtime` |
| `aura-learning-worker` | `celery -A tasks worker -Q learning -c 2 --loglevel=info --max-tasks-per-child=50` | `learning` only. Compose's `worker-ingestion` also takes `ingestion`, but `ingest_pdf_task` reads a file the gateway staged on its own disk, which another Railway service cannot see. |

Variables: every gateway variable as a `${{AURA-AI.NAME}}` reference (not a copy, so a rotated
secret reaches the workers too), except `PORT`. That includes `AURA_REDIS_URL` (the broker; the
same Redis the gateway uses, KAN-77), `AURA_DATABASE_URL` and `AURA_DATA_ENCRYPTION_KEYS`. No
health check path (they serve nothing), restart *On failure*, no pre-deploy command (only the
gateway migrates), draining 120 s on the workers.

**No `railway.json` under `aura_backend/`.** Railway's builder reads a `railway.json` or
`railway.toml` at a service's root directory, or at the repository root, even when no config
path is set, and its values override the service settings. The gateway's file would have given
each worker the `/health/live` gate (which a worker never passes) and the migration step. Its
values were moved into AURA-AI's service settings on 2026-12-16 and the file deleted; the test
`test_no_config_file_a_background_service_would_inherit` keeps it from coming back.

ADR-074 settings (built; see `aura_backend/beat_guard.py` and `aura_core/observability/background_jobs.py`):

| Variable | Set on | Value | Why |
|---|---|---|---|
| `AURA_BEAT_QUEUES` | `aura-beat` | `realtime,learning` | Schedule only the queues a Railway worker consumes. Without it, beat also sends `training` messages that pile up in Redis unread. An unknown name stops beat at startup. |
| `AURA_BACKGROUND_JOBS_EXPECTED` | gateway | `true` | Turns on the `AuraBackgroundBeatAbsent` / `AuraBackgroundJobStale` alerts. Set it **in the same change that creates the services**: before then the alerts would fire for a plane that does not exist; after, leaving it off silences them. |
| `AURA_BEAT_SINGLETON_GUARD` | `beat` | leave unset (on) | Beat takes the `background:beat:lock` key in Redis at startup and exits non-zero if another beat keeps it. `false` turns the guard off and logs a warning. |
| `AURA_BEAT_LOCK_TTL_S` | `beat` | leave unset (90) | Lock TTL; beat refreshes every third of it. A redeployed beat waits up to TTL + 30 s for its predecessor's key to lapse. |

`aura-learning-worker` carries the nightly knowledge refresh, memory consolidation and vector
reconciliation; it needs Qdrant and the embedding provider, which the referenced variables give
it. `training` (fine-tune queue drain) and `ingestion` stay off Railway for now.

## 3. Verify the schedule is live

After the next 03:20 UTC (or temporarily set the entry's schedule through a one-off deploy of a
changed `celery_app.py` -- do not edit it in production):

- Beat log shows `Scheduler: Sending due task purge-audit-and-telemetry`;
- worker log shows `Task tasks.purge_audit_and_telemetry_task[...] succeeded` with a result dict;
- `run_retention_now.py` now reports `audit_purged: 0` (nothing left for it);
- `/health/ready` shows `background.beat.alive: true`, both purges in `background.jobs` with a
  `last_success_at`, and `background.stale` empty;
- a second beat started deliberately logs `BeatLockRefused` and exits non-zero after about two
  minutes (ADR-074 exit criterion 4). Stop it again.

## Sync tombstones and quotas (KAN-230)

A delete in the app reaches the user's other devices as a tombstone row (`deleted_at` set, content
blanked); nothing pruned them, so the synced tables only grew. `scripts/sync_tombstone_gc.py`
(and `tasks.purge_sync_tombstones_task`, scheduled daily at 03:40 UTC where a beat runs) deletes tombstones
older than `AURA_SYNC_TOMBSTONE_MAX_AGE_DAYS` (default **90**: the longest a device may stay offline and
still sync incrementally; `0` keeps them). Once `aura-beat` and `aura-worker` run, this is scheduled; before that, or to check it, run
it by hand:

```bash
railway ssh                                    # into the gateway service
python scripts/sync_tombstone_gc.py --dry-run  # counts per table, deletes nothing
python scripts/sync_tombstone_gc.py            # purge; prints counts as JSON
```

It needs migration `0058` (`aura_sync_state`). The purge records a **watermark** (the highest `sync_txid`
it removed) in the same transaction as the delete. A device whose cursor is at or below it may have missed a
delete, so `GET /api/v3/sync` answers `resync_required: true` with no rows; the app drops its synced rows
(keeping unsynced work) and pulls everything again. An older app stores the empty cursor and pulls in full,
which still repairs it, only without removing the stale rows. Other limits in the same change:

| Setting | Default | Effect |
|---|---|---|
| `MAX_PULL_LIMIT` (code) | 5000 | A pull without `limit` is now the first page of a paged pull (`has_more`, `next_page`), never the whole account |
| `AURA_SYNC_MAX_ROWS_PER_USER` | 250000 | A push that would add a row beyond it gets a non-retryable per-mutation `error` ("sync row quota reached"). Edits and deletes are never refused |
| `AURA_SYNC_MAX_CIPHERTEXT_BYTES_PER_USER` | 536870912 (512 MiB) | The same for the `*_enc` bytes a person holds |

`0` turns a quota off; a value that is not a non-negative integer is ignored (the default stays), so a typo
cannot disable a limit. Usage is measured per person at most every 30 seconds and counted conservatively in
between, so a quota can be overshot by one window's pushes, no more.
**Not proven live:** nothing has run against the Railway database; the evidence is
`tests/load/test_sync_retention_postgres.py` (real Postgres 16, 9 tests) and `aura_client/test/sync_resync_required_test.dart`.

## Evidence (fill in)

| Field | Value |
|---|---|
| Date / operator | |
| First manual run output | |
| Second manual run output (all 0) | |
| Beat service id, replica count (must be 1) | |
| Beat + worker log lines from a scheduled run | |
| Retention settings in effect | |
