# Retention purges and Celery Beat on Railway (KAN-83)

Status: **prepared, not executed.** The purge code, its schedule and its tests already exist
(`tasks.purge_audit_and_telemetry_task`, `tasks.purge_idempotency_keys_task`,
`tests/unit/test_audit_retention.py`). What was missing is a way to run them on Railway and prove
they ran. This change adds `aura_backend/scripts/run_retention_now.py` (tested in
`tests/unit/test_run_retention_now.py`) and this runbook. **Nothing has run on Railway**: the
Beat service below is for the owner to create, and until it exists no scheduled task runs there
at all (the gateway does not schedule anything).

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

## 2. Add the Beat and realtime worker services (owner, dashboard)

Beat only schedules; a worker must consume `realtime`. Both use the same image as the gateway
(same repository and Dockerfile) with their own start command. Mirror `deploy/docker-compose.prod.yml`:

| Service | Start command | Notes |
|---|---|---|
| `beat` | `celery -A celery_app beat --loglevel=info --schedule=/app/celerybeat-schedule` | **exactly one replica**: two Beats send every task twice |
| `worker-realtime` | `celery -A tasks worker -Q realtime -c 4 --loglevel=info --max-tasks-per-child=200` | |

Variables: copy the gateway's `AURA_*` set, at least `AURA_REDIS_URL` (the broker; the same Redis
the gateway must use, KAN-77), `AURA_DATABASE_URL`, `AURA_DATA_ENCRYPTION_KEYS`, the retention
days. Leave the healthcheck path empty (they serve nothing); set the restart policy to *On
failure*. Do not set a pre-deploy command on these (only the gateway migrates).

ADR-074 settings (built; see `aura_backend/beat_guard.py` and `aura_core/observability/background_jobs.py`):

| Variable | Set on | Value | Why |
|---|---|---|---|
| `AURA_BEAT_QUEUES` | `beat` | `realtime` | Schedule only the queues a worker consumes. Without it, beat also sends `learning` and `training` messages that pile up in Redis unread. An unknown name stops beat at startup. Remove it (or add `learning`) once `worker-ingestion` exists. |
| `AURA_BACKGROUND_JOBS_EXPECTED` | gateway | `true` | Turns on the `AuraBackgroundBeatAbsent` / `AuraBackgroundJobStale` alerts. Set it **in the same change that creates the services**: before then the alerts would fire for a plane that does not exist; after, leaving it off silences them. |
| `AURA_BEAT_SINGLETON_GUARD` | `beat` | leave unset (on) | Beat takes the `background:beat:lock` key in Redis at startup and exits non-zero if another beat keeps it. `false` turns the guard off and logs a warning. |
| `AURA_BEAT_LOCK_TTL_S` | `beat` | leave unset (90) | Lock TTL; beat refreshes every third of it. A redeployed beat waits up to TTL + 30 s for its predecessor's key to lapse. |

`worker-ingestion` (`-Q ingestion,learning`) is a separate decision: it carries the nightly
knowledge refresh and memory consolidation and needs Qdrant and an embedding provider.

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
still sync incrementally; `0` keeps them). **Railway has no beat today, so run the script from a Railway
cron service (daily) or by hand:**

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
