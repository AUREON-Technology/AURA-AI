# Railway volume for datasets and learning logs (KAN-79)

Status: **prepared, not executed.** The check script is tested locally
(`aura_backend/tests/unit/test_check_data_volume.py`); no volume has been attached to a Railway
service by this change, and nothing here is proven until the evidence block at the bottom is
filled from a real redeploy.

## Why

The learning pipeline writes under two directories (`aura_backend/aura_core/config/settings.py`):

| Setting | Default | Holds |
|---|---|---|
| `AURA_LEARNING_DATASET_DIR` | `/var/lib/aura/datasets` | training datasets, learning logs |
| `AURA_DATA_DIR` | `/var/lib/aura/data` | drive ingest, other runtime data |

On Railway the container filesystem is replaced at every deploy, so both are empty after each one
unless a volume is mounted over them.

Since 2026-12-31 the server also deletes, each time it starts, any training file in
`AURA_LEARNING_DATASET_DIR` that was made from people's rated chats: files with the store's own name
(32 hex characters, then `.jsonl` or `.meta.json`) whose metadata does not say `"source": "team"`.
Nothing else there is touched (`docs/plans/own-egyptian-model_plan.md`).

## 1. Create and attach (owner, Railway dashboard)

1. Service `gateway` (and any worker that writes datasets) -> **Volumes** -> *New Volume*.
2. Mount path `/var/lib/aura`. One volume covers both directories above. A volume attaches to one
   service only: if a worker also writes datasets, give that worker its own volume or move the
   writer to the service that owns it.
3. Ownership. Railway mounts volumes **root-owned**; the image runs as uid 10002 (Dockerfile note,
   `aura_backend/Dockerfile`), so the first check will report "not writable". Pick one:
   - set `RAILWAY_RUN_UID=0` on the service (Railway's documented switch; simplest), or
   - fix ownership once: `railway ssh -- chown -R 10002:10002 /var/lib/aura` (needs the process to
     be root for that one command).
4. Do not point `PROMETHEUS_MULTIPROC_DIR` at the volume (it must be container-local; the
   Dockerfile comment explains why).

## 2. Verify

```bash
railway ssh -- python /app/scripts/check_data_volume.py
```

Passes when, for each directory: it exists, it is a **separate mount** from `/`, a probe file can
be written/fsynced/read/removed, and at least 256 MB is free (`--min-free-mb`). On failure the
report names the cause (e.g. ownership with the `RAILWAY_RUN_UID=0` hint).

Then prove it survives a deploy:

```bash
railway ssh -- python /app/scripts/check_data_volume.py --write-marker
# redeploy the service (dashboard "Redeploy", or push)
railway ssh -- python /app/scripts/check_data_volume.py --expect-marker
```

`--expect-marker` passes only if the marker exists **and** was written by a different container
start.

## 3. Backups

A volume is not a backup. Datasets are reproducible from the knowledge base; learning logs are
not. If the logs matter, add the volume path to the backup job (`docs/deployment/backups.md`).

## Evidence (fill in after running)

| Field | Value |
|---|---|
| Date / operator | |
| Service, volume name, size | |
| `check_data_volume.py` output (pass) | |
| `--write-marker` then redeploy then `--expect-marker` output | |
| Ownership fix used (`RAILWAY_RUN_UID=0` / chown) | |
