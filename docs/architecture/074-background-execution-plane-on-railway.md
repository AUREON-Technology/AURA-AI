# ADR-074 — Background execution plane on Railway

**Status:** Proposed 2026-12-10. Action items 1-3 **built and TESTED locally** (not CI-run, not deployed); the services do not exist, so nothing here is proven · **Amends:** nothing · **Reads with:** ADR-008 (02:00 knowledge refresh), ADR-013 (workspace reaper), ADR-072 (cloud janitor and cloud-session retention), `docs/deployment/railway-retention-and-beat.md` (KAN-83 runbook), `docs/deployment/railway-sandboxes.md` · **Source:** `docs/reports/AURA_ARCHITECTURE_EVALUATION_2026-12-10.md` §4.1, §7.

## Problem

Production runs one Railway service, the gateway (`aura_backend/railway.json`). Every scheduled
or queued job AURA has is a Celery task (`aura_backend/tasks.py`, schedule in
`celery_app.py:174-261`), and the Celery workers and beat exist only in
`deploy/docker-compose.prod.yml:1129-1258`. The runbook for running them on Railway says
"prepared, not executed… Nothing has run on Railway". On Railway, then:

| Never runs | Beat entry / queue | Consequence |
| --- | --- | --- |
| Outbox drain | `drain-event-outbox`, 60 s, `realtime` | Durable events are not delivered (7.8 days pending, `docs/status/BACKEND_STATUS.md`) |
| Audit and telemetry purge | `purge-audit-and-telemetry`, 03:20 UTC, `realtime` | Retention promise (`AURA_AUDIT_RETENTION_DAYS`, `AURA_TELEMETRY_RETENTION_DAYS`) not kept (audit FSA-016) |
| Idempotency-key purge | `purge-idempotency-keys`, hourly, `realtime` | Table grows without bound |
| Insights, daily briefings | hourly, `realtime` | Features silently inert |
| Workspace reaper | `reap-agent-workspaces`, 30 min, `realtime` | Docker workspaces only (ADR-013); inert on Railway today |
| Memory consolidation, knowledge refresh, OSV sync, model monitor | `learning` | Memory and knowledge never maintained |
| Fine-tune drain | `training` | Only meaningful with a training worker |
| `.delay()` from request paths | `api/learning.py:64`, `services/drive.py:166` | Messages pile up in Redis; the caller sees success |

Two jobs that ADR-072 added were deliberately built differently: `scripts/cloud_sandbox_janitor.py`
and `scripts/cloud_session_retention.py` are idempotent one-shot scripts meant for **Railway cron
services** every 5 minutes (`container.py:2740-2741`, `docs/deployment/railway-sandboxes.md:46`).
They are not Celery tasks, and they have no cron service either.

Nothing alerts on any of this. The failure is silent by construction: no job fails, because
no job runs.

## Decision

Production gets a **background execution plane**. It is made of separate Railway services
built from the gateway image, never run inside the gateway process:

1. **`beat`.** `celery -A celery_app beat --loglevel=info --schedule=/app/celerybeat-schedule`.
   It runs as **exactly one replica**, because two beats send every task twice. The constraint is
   enforced, not only documented: beat writes a heartbeat key to Redis (`SET NX` with a TTL,
   refreshed every tick), and a second beat that finds a live key from another instance exits
   non-zero.
2. **`worker-realtime`.** `celery -A tasks worker -Q realtime -c 4 --max-tasks-per-child=200`.
   It carries the outbox, both purges, insights, briefings and the reaper.
3. **`worker-ingestion`.** `-Q ingestion,learning -c 2`. This is a **separate, later step**, taken
   once (2) is proven, because it needs Qdrant and an embedding provider and is the heavier of
   the two. Until then, every `learning` beat entry is removed from the Railway schedule. This
   stops messages accumulating with no consumer. The mechanism is a setting read by
   `celery_app.py` (e.g. `AURA_BEAT_QUEUES=realtime`), not a hand edit.
4. **The `training` queue is not deployed.** The existing `expires` on `drain-finetune-queue`
   already stops it piling up.
5. **The ADR-072 janitor and retention scripts stay Railway cron services**, as designed. Celery
   is not used for them: they are idempotent, converge under overlap, and already exist in that
   shape.
6. **Every job reports that it ran.**
   - Each task records `last_success_at` per job name in the cache port.
   - `/health/ready` gains a `background` block that lists each enabled job, its age, and
     `stale: true` past 3× its interval.
   - Alerts fire on outbox age and on a stale `drain-event-outbox` or `purge-audit-and-telemetry`.
   - A missing plane then shows up as an alert, not as a quiet absence.
7. **Deploys move together.**
   - The worker and beat services deploy from the same commit as the gateway, through the same
     gated path (evaluation R2).
   - They never run a pre-deploy command: only the gateway migrates.
   - They have no healthcheck path.
   - Their restart policy is *On failure*.

What does not change: `test_celery_workers_run_no_user_tools` still holds. Workers never reach
the kernel, tools, task queue or a paired desktop (`tasks._worker_settings` turns the host-agent
relay off). Workers keep `AURA_VOICE_STT_WARM_ON_STARTUP=false`.

## Options considered

### A. Celery worker(s) and beat as Railway services (chosen)

| Dimension | Assessment |
| --- | --- |
| Complexity | Low. The tasks, schedule, healthchecks (`scripts/celery_healthcheck.py`) and runbook exist |
| Cost | Two small always-on services, plus a third later |
| Scalability | Workers scale by replica; beat cannot (single replica, enforced) |
| Team familiarity | High. Already run on the VPS stack |

**Pros:**
- It reuses tested code.
- A job crash cannot touch API latency or memory.
- The fitness test already bounds what workers can do.

**Cons:**
- Two more services share the deploy path.
- The beat singleton is a constraint to enforce.
- Each prefork child builds a full container (`tasks._ensure_worker_container`), so its memory
  must be measured, not assumed.

### B. Scheduler inside the gateway, with Postgres leases

| Dimension | Assessment |
| --- | --- |
| Complexity | Medium. Port 16 tasks onto `asyncio` with lease rows, and keep both paths working |
| Cost | None in services |
| Scalability | Scales with gateway workers, but competes with them for CPU and memory |
| Team familiarity | Medium. The outbox and control-reconciler leases use the pattern |

**Pros:** no new services, and jobs deploy with the gateway by definition.

**Cons:**
- It rewrites a working subsystem.
- It puts batch work into the request path, on 4 workers that each already load ML models.
- A lease bug duplicates a purge.
- The compose stack would still run Celery, so the two targets diverge.

### C. One Railway cron service per job

| Dimension | Assessment |
| --- | --- |
| Complexity | Medium. One entrypoint per job, plus a replacement for `.delay()` |
| Cost | Per-run billing; cheap |
| Scalability | Fine for periodic jobs; it has no answer for queued work |
| Team familiarity | Medium. ADR-072's janitor uses it |

**Pros:**
- Isolated runs.
- No long-lived worker.
- It is already the pattern for idempotent sweeps.

**Cons:**
- It covers the schedule only, not queued tasks.
- A 60 s outbox drain becomes a cron at Railway's minimum interval.
- Schedules live in the Railway dashboard, not in git.

## Trade-off analysis

The real choice is between A and C. B only moves the problem into the process that can least
afford it.

C suits idempotent sweeps whose latency does not matter, which is why ADR-072 used it, and this
ADR keeps it there. It does not suit the outbox: the 60 s drain interval *is* a durable trigger's
delivery latency (`celery_app.py`). It also does not suit `.delay()` work, which needs a consumer,
not a clock.

A suits both, with code that already exists. Its cost is operational: two services and a
singleton to guard. Both are made explicit and checked by decisions 1 and 6.

## Consequences

**What becomes easier:**
- Retention, outbox delivery and maintenance become observable, and their absence raises an
  alert.
- The data-protection promise in the retention settings becomes testable in production.

**What becomes harder:**
- Every deploy now moves three services, which raises the cost of the missing deploy gate.
- The beat singleton must survive Railway restarts and redeploys. Decision 1's heartbeat key has
  a TTL short enough that a redeploy is not refused by a stale key.

**What to revisit:**
- Worker memory under `-c 4` with a full container per child.
- Whether `worker-ingestion` is worth its cost, or whether knowledge refresh moves to the HF
  plane.
- Whether the reaper is needed at all on a Railway-only deployment.

## Exit criteria (PROVEN)

A committed report under `docs/reports/` showing all of the following:

1. `run_retention_now.py` was run twice by hand on Railway, and the second run purged 0 rows
   (the runbook's section 1).
2. Beat and worker log lines from one scheduled `purge-audit-and-telemetry` and from at least
   one `drain-event-outbox` run.
3. Outbox pending count at 0 or draining, read from `/health/ready` or the metric.
4. A second beat started deliberately, and the log showing it exiting non-zero.
5. Worker resident memory per prefork child, measured.
6. The fields in the runbook's evidence table filled in.

Until that report exists, this ADR is **built, not proven** at best, whatever the dashboard
shows.

## Action items

1. [x] Add `AURA_BEAT_QUEUES` filtering to `celery_app.py`, plus a test that `learning` entries
       drop out when it is `realtime`. *(Built: `celery_app.filter_schedule_by_queues`; an unknown
       queue name raises. Tests: `tests/unit/test_beat_schedule.py::TestBeatQueueFilter`.)*
2. [x] Add the beat singleton heartbeat (`SET NX` with TTL) and its refusal path, with a
       `FrozenClock` test. *(Built: `aura_core/observability/background_jobs.BeatLock` over the
       cache port's `compare_and_set`, driven by `beat_guard.GuardedPersistentScheduler`, which
       `celery_app` sets as `beat_scheduler`. Refusal and loss raise `RuntimeError` subclasses,
       because Celery's beat service swallows `SystemExit`. Tests: `tests/unit/test_background_jobs.py`,
       `tests/unit/test_beat_guard.py`.)*
3. [x] Record `last_success_at` per task and add the `background` block to `/health/ready`, plus
       alert rules for outbox age and stale purges in the Grafana rule file. *(Built: the worker's
       `task_success` hook records a task only when its own result is not `status: error`; the gateway
       reads lock, manifest and records into `/health/ready` and four `aura_background_*` gauges;
       `AuraBackgroundBeatAbsent` and `AuraBackgroundJobStale` in both rule files, gated on the new
       `AURA_BACKGROUND_JOBS_EXPECTED`. The outbox-age rule, `AuraOutboxBacklog`, already existed.
       Tests: `tests/unit/test_background_readiness.py`.)*
4. [ ] Owner: create the `beat` and `worker-realtime` services (runbook section 2), and the two
       ADR-072 cron services.
5. [ ] Run the exit criteria and commit the report. Then update
       `railway-retention-and-beat.md` from "prepared" to the evidence.
6. [ ] Separate decision: `worker-ingestion` on Railway.
