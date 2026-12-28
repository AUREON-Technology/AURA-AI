# Cloud session retention and erasure (ADR-072 decision 4, WP-07)

**Status: built, not proven.** Tested against the in-memory stores, the stand-in sandbox broker and a
throwaway Postgres (`list_refs`). Not run against Railway, not against real data. **Off and dry-run by
default.**

## What it does

| Trigger | Removes | Vendor objects |
|---|---|---|
| **30-day purge** (`scripts/cloud_session_retention.py`, or `POST /api/v3/admin/cloud-retention/run`) | sessions whose `last_activity_at` is **at or before** now − 30 days, archived ones included, with their chat, telemetry and turn logs | the workspace for that repository, unless the person has another session left for it |
| **Person deletes a session** (`DELETE /api/v3/cloud/sessions/{id}`) | the record, its chat and turn logs | same rule; the answer says `workspace: removed / kept / none / skipped / failed` |
| **Account erasure** (`POST /api/v3/account/delete`, operator `forget`) | every session of the person (`cloud_sessions` step), after the sandbox step | all sandboxes and checkpoints (`cloud_sandboxes` step, WP-05); a refusal keeps the account |
| **Orphan sweeper** (`CloudSandboxJanitor`, WP-05) | sandboxes/checkpoints at the vendor that no record names, older than the grace period, only names the runner makes | — |

Activity (`CloudSessionStore.update`) moves `last_activity_at`, so it restarts the 30 days. A session
whose turn still holds the run claim is skipped.

## Switches (all default to *not deleting*)

| Variable | Default | Meaning |
|---|---|---|
| `AURA_CLOUD_RETENTION_ENABLED` | `false` | master switch for the scheduled job |
| `AURA_CLOUD_RETENTION_DRY_RUN` | `true` | report only |
| `AURA_CLOUD_RETENTION_DAYS` | `30` | 1–365 |
| `AURA_CLOUD_RETENTION_BATCH_LIMIT` | `200` | per pass; a backlog drains over several passes (`more: true`) |

The job deletes only with `ENABLED=true` **and** `DRY_RUN=false`. The HTTP trigger and the script's
`--dry-run` can only be *more* cautious than these. **Roll-out:** run a dry run, read `candidates`,
then flip both switches. Deleting a session yourself and erasure always remove the records, whatever
these say.

## Failure semantics

* Turn logs or chat cannot be deleted → the **record is kept** (it is the retry's pointer), the pass
  counts `failed`, the script exits 1. The next pass retries.
* The vendor refuses to delete the workspace → local deletion **stands**, the pass counts
  `workspace_failed`, and the workspace manager keeps its own record so the janitor's 72-hour reaper
  and orphan sweep retry. Nothing is swallowed: the count, a warning log and the exit code say so.
* Erasure is stricter: any failing step makes `erase_account` answer `forgotten: false` and keep the
  account row, so the same call can be repeated.

## Where it runs

With the sandbox clean-up: `scripts/cloud_sandbox_janitor.py`, the Railway cron service that runs every 5 minutes
(`docs/deployment/railway-sandboxes.md`), makes this pass too once `AURA_CLOUD_RETENTION_ENABLED=true`. With nothing due it is
one query. It runs even when cloud sandboxes are switched off, so records made before then still go.
`python scripts/cloud_session_retention.py` makes this pass alone, for a dry run or a backlog.

Alert when that job stops reporting or exits 1 twice in a row. `GET /api/v3/admin/cloud-retention` reports only passes made
inside the gateway's own process (`POST .../run`), not the cron's. **Until the job is scheduled and the switches flipped, no data
is purged and the 30-day promise of the notice is not kept.**

## Known limits

* Turn logs live in the cache (48 h TTL by default) and are found through a per-session run index
  added here; runs opened before it existed expire by TTL instead.
* The cache swallows delete errors; `purge_session` re-reads and raises if a run is still readable.
* The chat and telemetry are removed under the **cloud session id** (a server-made uuid). When WP-06
  starts chats for a session, it must use that id (or this must be told the chat's id).
* A permanently failing session stays at the head of an oldest-first batch; it is counted every pass.
