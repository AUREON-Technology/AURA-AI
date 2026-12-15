# AURA — Architecture Evaluation

**Date:** 2026-12-10 · **Baseline:** `a4db16dd` (`main`, merge of #485) · **Method:** code read across
all apps, repository metrics, deployment docs. **No live probe was run.** Statements about what
runs on Railway come from the deployment docs, the newest dated 2026-12-03
(`docs/deployment/control-plane.md`). Treat them as CODE-READ or DOCUMENTED, never PROVEN.

This report follows on from `AURA_FULL_SYSTEM_REVIEW.md` (2026-09-25). That review's
headline was "sound architecture, broken delivery pipeline". Since then CI runners have come back
and the VPS path has been retired. The design problems have changed too: they are now about what
the architecture has grown into, not only about getting changes to production.

---

## 1. Verdict

The core design is still right. The boundaries it relies on are enforced in code, not only
in documents. **What is wrong is around the core and in its accretion:**

1. **Production has no background execution plane.** Celery workers and beat exist only in
   compose. On Railway nothing drains the outbox, runs the retention and idempotency purges,
   consolidates memory, refreshes knowledge or reaps workspaces, and nothing alerts on it.
2. **The system is single-replica by construction, but nothing says so.** Task execution, LLM
   admission, the BM25 index and the legacy auth throttles all live per process. (Corrected
   2026-12-10: the LLM cap is divided across workers, and the sub-task cap is fleet-wide; see §4.2.)
   The gateway runs 4 workers, and each one loads its own ML models.
3. **The three central files are a god kernel, a god router and a god container.** Each is
   3.5–4.5k lines, and they are the three most-changed files in the repo.
4. **The strangler migration (ADR-002) has stalled at the most important seam.** All
   authentication, 62 routes and the Alembic schema authority still run through the legacy tree.
5. **Some invariants are eroding where the fitness tests do not look:** the kernel is bypassed,
   there is a package cycle, and engines import `httpx` inside functions.
6. **Deploys have no gate.** There are three backend deploy paths, `main` is unprotected, and no
   backup runs on Railway.

**Overall:** a production-capable architecture, operated as a single-instance system that has
no scheduler and no deploy gate. Fixing item 1 and the deploy path matters more than any
refactor.

---

## 2. System as it stands

```
 Flutter (Android/iOS/web/desktop) ──┐        aura_hostd (user machine, Dart)
 aura_admin (Next.js, console.*) ────┤          ▲  WS /api/v3/host/agent (capability-versioned)
                                     ▼          │
                     ┌──────────────────────────────────────────────┐
  Railway            │ AURA-AI gateway  (1 service, 4 uvicorn wkrs) │
                     │  aura_service.py → v3 (293 routes) + legacy  │
                     │  (62 routes, all auth) → AIKernel            │
                     │  in-process: Whisper, embedder, reranker,    │
                     │  Piper, Tesseract, task queue, admission     │
                     │  holds Railway/HF/CF/Grafana tokens (ADR-037)│
                     └──┬────────┬─────────┬──────────┬─────────────┘
                        ▼        ▼         ▼          ▼
                  Postgres    Redis    Qdrant Cloud  Inference: Groq hosted1 (internal ceiling)
                  (49 migr.)  (cache,  (vectors)              HF Space vLLM L4 (sensitive tier)
                              relay,                          Claude (gated, Engineer)
                              broker — no consumer)
  AURA-Web (nginx: /app/ Flutter web + desktop installer)   — static, no proxy
  NOT deployed: Celery worker/beat · backup cron · sandbox broker (TS)
```

| Measure | Value |
| --- | --- |
| `aura_core` | 612 files, ~189k lines; backend tests 756 files, ~173k lines |
| Legacy backend tree (`services/`, `api/`, `infrastructure/`, …) | ~11.5k lines, on the live path |
| Flutter `lib` | ~85k hand-written lines (plus ~33k generated l10n); 292 test files |
| `aura_hostd` / `aura_admin` / sandbox broker | 9.2k / 6.1k / 3.8k lines |
| Settings surface | ~394 distinct `AURA_*` keys read by `config/settings.py` (108 booleans) |
| Change rate | 2,335 commits in 90 days, 8 authors; 63% of commits authored by Claude |
| ADRs | 71 files; 51 still marked *Proposed* (most of them built); numbers 061 and 073 are each used twice |
| Gap register | 68 entries: 32 open, 28 built-not-proven, 4 in progress, **1 proven**; baseline still 2026-09-24 |

---

## 3. Scorecard

| Attribute | Rating | Why |
| --- | --- | --- |
| Modularity / layering | **Strong** | AST fitness tests (24 files) enforce domain/ports purity, lazy vendor imports, and no `aura_core → legacy` imports. The dependency direction holds. |
| Internal cohesion | **Weak** | Kernel class: 3,910 lines, 125 methods, 39 injected collaborators (36 optional). `build_router`: one 3,609-line closure with 73 routes. `Container.__init__`: 807 lines. |
| Testability | **Strong** | Real in-memory adapters mean the default suite needs no infrastructure. |
| Security architecture | **Strong design, concentrated risk** | Trust channels, taint, confirmation binding and daemon-side containment are good. But the gateway can redeploy itself, and per-process auth throttles are weak under multiple workers. |
| Scalability | **Weak** | Single replica in practice. Per-process state is listed in §4.2. Memory grows with ×4 model copies. |
| Reliability / operability | **Poor** | No scheduler, no running backup, one sensitive-capable inference provider, ungated pre-deploy migration. |
| Deployability | **Poor** | Unprotected `main`; Railway's git trigger plus two workflows deploy the backend, and two workflows deploy AURA-Web. |
| Evolvability | **Fair, falling** | The hotspot files are where every feature lands, and the settings surface grows with each ADR. |
| Client/server contracts | **Fair** | A hand-written spot check found no drift, but nothing is generated. Only sync has a contract test. |
| Documentation honesty | **Strong, but stale** | The evidence scale is excellent. ADR statuses, status files and deploy docs lag behind the code. |

---

## 4. Findings

Ordered by consequence. File paths are relative to `aura_backend/` unless stated.

### 4.1 No background execution plane in production (Critical)

- `railway.json` defines only the gateway. `docs/deployment/railway-retention-and-beat.md:3-9`
  says "prepared, not executed". Workers and beat exist only in
  `deploy/docker-compose.prod.yml:1129-1223`.
- What `celery_app.py:174-261` schedules therefore never runs: outbox drain, retention and
  idempotency purges, insights, briefings, memory consolidation, knowledge refresh, OSV sync,
  model monitor and workspace reaping. `BACKEND_STATUS.md` records outbox events left pending
  for about 7.8 days.
- The ADR-072 cloud janitor and cloud-session retention are not Celery tasks. They are one-shot
  scripts (`scripts/cloud_sandbox_janitor.py`, `scripts/cloud_session_retention.py`) built for
  Railway cron services, and no cron service exists for them either.
- `.delay()` calls (`api/learning.py:64`, `services/drive.py:166`) put messages on a Redis
  queue that nothing consumes. Callers see success.
- **Why it matters:** retention and erasure purges are a data-protection promise, and they
  fail silently. The durable outbox, the system's at-least-once guarantee, is in practice
  at-most-never.

### 4.2 Single-replica by construction, not by decision (High)

| Per-process only | Where |
| --- | --- |
| ADR-043 agent task *execution* (records are in Redis, execution is not). The queue's fleet limits are shared only with `AURA_AGENT_TASKS_SHARED_LIMITS` (KAN-195, default off) | `tasks/queue.py:22` |
| ADR-040 background sub-task execution (their global cap is fleet-wide by default, KAN-193 `agent_tasks_global_shared`) | `agents/tasks.py:15-21` |
| LLM admission queueing. The cap itself is divided by `AURA_LLM_ADMISSION_PROCESSES` (default `AURA_WORKERS`, audit FSA-025), so one replica's workers sum to the declared cap. The static split strands slots on idle workers, over-books when the cap is below the worker count, and does not count replicas | `llm/admission.py:27-31`; `llm/registry.py:125` |
| Per-user tool share, extraction daily cap, sandbox test slots, dev-server ports, sandbox boot lock | ADR-061; `tools/extract.py:72`; `tools/open_exec.py:64`; `adapters/railway_sandbox.py:349` |
| BM25 lexical index, rebuilt per worker at boot | `knowledge/engine.py:237,990`; `container.py:3049` |
| Ingest dedup locks | `knowledge/engine.py:253` |
| Legacy auth throttles (no Redis path at all) | `api/v2/auth.py:339` ("Per worker"), `api/me.py:71` |

The gateway runs **4 workers**. The caps that are neither divided nor shared (per-user tool share,
extraction cap, sandbox slots, legacy throttles) are effectively multiplied by 4 today, and a running
task is lost when its worker restarts. *Correction (2026-12-10):* an earlier version of this table
also listed the LLM admission cap and the sub-task cap as multiplied. They are not: FSA-025 divides
the first across workers, and KAN-193 makes the second fleet-wide. Each worker also loads Whisper, the embedder and the
reranker. Some state is shared correctly (rate limiter, host-agent relay, stop-all events,
session lease, control-reconciler lease), so the pattern exists but has not been applied
everywhere.

### 4.3 God kernel, god router, god container (High, rising)

| File | Lines | 90-day commits |
| --- | --- | --- |
| `aura_core/container.py` | 3,538 | 153 |
| `aura_core/api/v3.py` | 4,207 | 138 |
| `aura_core/kernel/kernel.py` | 4,552 | 121 |

These are the three most-changed backend files. Each new capability has to touch all three: a
dependency on the kernel, a branch in the container, and a route in the closure.
`KernelDependencies` has 39 fields, 36 of them optional, so the kernel has a combinatorial
number of configurations and no test can cover them all. `_stream_untracked` (`kernel.py:1131`)
alone is 510 lines. The design says "every stage is a class behind an interface"
(`00-overview.md` §2). That is true for the engines but no longer true for their orchestration.

### 4.4 The strangler migration stalled at auth and schema (High)

- `aura_service.py:88,118,143-163` mounts 10 legacy routers re-prefixed to `/api/v3`. Auth comes
  from `services.jwt_auth` and `services.rbac`. `test_v3_only_surface` passes only because of
  the prefix.
- `alembic/env.py:11-13` binds the schema authority to the legacy `config` and SQLAlchemy `Base`.
- Postgres is reached through **two stacks**: asyncpg in `aura_core` (~39 adapters) and
  SQLAlchemy in the legacy tree. That means two pools per process, multiplied by 4 workers.
  `users`, `goals`, `insights` and `github_identities` are written through both.
  `test_single_access_path_per_table` pins only 3 tables.
- There are two settings systems: `config/settings.py` and the legacy `config.py`.

### 4.5 Invariants eroding outside the fitness tests (Medium)

- **Kernel bypass.** "`AIKernel` is the only execution path", but `v3.py:1288` (`complete_code`),
  `memory/session.py`, `memory/checkpoint.py` and `rag/expansion.py` call the router directly.
  These calls skip whatever safety, telemetry and sensitivity handling the kernel applies.
- **Package cycle:** `evaluation` ↔ `tools` (`evaluation/agent_runs.py:41`,
  `tools/eval_tools.py:23`). No test checks for cycles.
- **Engine I/O without a port:** `llm/providers/base.py:125` and `tools/builtin.py:846,940` import
  `httpx` inside functions. The rule bans only module-level vendor imports.

### 4.6 Deploy and recovery path (High)

- Production deploys come from Railway's git trigger, from `control-plane-deploy.yml` (which only
  posts a notice unless `CONTROL_PLANE_DEPLOY_REQUIRED` is set) and from `assurance-release`
  promote. `main` has no branch protection and no CODEOWNERS file.
- AURA-Web is deployed by two workflows. Its git trigger has come back once and overwritten the
  live site (`docs/deployment/web-app.md:99-104`).
- The pre-deploy `alembic upgrade head` runs against the live database with nothing gating it.
- The backup cron service (`deploy/backup/railway.Dockerfile`) has not been created
  (`backups.md:17`), so Postgres, Redis and Qdrant have no AURA-run backup.

### 4.7 Blast radius and provider concentration (Medium)

- The gateway holds encrypted Railway, HF, Cloudflare and Grafana tokens and can redeploy itself
  (ADR-037, an accepted trade-off). A gateway compromise therefore becomes a platform compromise.
- The HF Space is the only provider that may take `sensitive` content. When it is down, memory,
  RAG, tool and Engineer turns have no eligible provider (it was 503 on 2026-11-18).
- Everything runs in one Railway project, one region and one DNS provider.

### 4.8 Hand-maintained contracts (Medium, a cost more than a defect)

- Flutter has ~54 hand-written client and repository classes, with no OpenAPI, freezed or
  json_serializable. `sync_client.dart:61-68` rebuilds the auth headers outside `AuraApiClient`,
  and there are two `account_client.dart` files.
- The console has 36 hand-written types (`src/lib/types.ts`), and its e2e tests run against a
  2,715-line hand-written mock gateway.
- `/openapi.json` is disabled in production, and many routes return untyped `JSONResponse` dicts,
  so the schema would not describe them anyway. Only `/sync` has a two-sided contract test
  (`sync_payload_contract.json`).
- The spot check of `/sync`, `/agents/tasks` and approvals found **no current drift**.

### 4.9 Governance drift (Low, but compounding)

- 51 of 71 ADRs are still *Proposed*, including ADRs whose code is merged and live.
- Duplicate ADR numbers: `061-*` ×2 and `073-*` ×2.
- `00-overview.md` §4 maps ADR numbers to the wrong files from 039 on.
- `docs/status/` was last fully refreshed in November. The gap register baseline is 2026-09-24.
- `architecture.md` and `control-plane.md` still cite the removed `deploy-backend.yml` and
  `vps-update.sh`. The canonical env-var list is still the VPS compose file (~311 names).

---

## 5. Strengths to keep

- **Enforced hexagonal core.** No `aura_core` file imports legacy code, and no engine imports
  an adapter at any scope.
- **Model `tool_calls` never execute.** Planning and execution run tools behind capability
  grants and taint checks.
- **Production refuses in-memory backends** (`settings.py:3596-3613`). That closes a class of
  silent misconfiguration.
- **Desktop trust is enforced on the user's machine.** `aura_hostd` resolves symlinks before
  the root check, binds each approval to an operation hash, and versions its protocol by
  declared capability. The server cannot widen what the daemon allows.
- **The sync protocol** uses an xid cursor, last-write-wins with server-returned rows, natural-key
  merges and a two-sided contract test.
- **Honest evidence culture** (PROVEN, TESTED, BUILT, OPEN). It is the reason the gaps in this
  report were visible at all.

---

## 6. Recommendations

### Now (days to two weeks): operate what exists

1. **R1 — Deploy the background plane**
   ([ADR-074](../architecture/074-background-execution-plane-on-railway.md)). Run one worker service and one
   singleton beat service from the gateway image. Alert on outbox age and on time since the
   last beat heartbeat. Exit: `/health/ready` or a metric shows the last successful run of each
   purge job.
2. **R2 — One deploy path with a gate.**
   - Remove the Railway git trigger from `AURA-AI`, as was already done for `AURA-Web`.
   - Set `CONTROL_PLANE_DEPLOY_REQUIRED`.
   - Protect `main` with the backend, client and assurance checks required.
   - Create the backup cron service and run one restore drill.
3. **R3 — Close the fitness-test holes** (cheap and mechanical):
   - an import-cycle test over `aura_core` packages
   - an allowlist of callers of `ProviderRouter.complete/stream` outside `kernel/`
   - a ban on `httpx`, `requests` and `socket` in engine packages at any scope, providers
     excepted

   *Built 2026-12-10 as ratchets* in `aura_backend/tests/architecture/test_engine_boundaries.py`.
   Each test lists today's cases with a reason, fails on a new one, and fails on an entry that no
   longer matches. Today's cases:
   - one load-time cycle, `evaluation` ↔ `tools`;
   - one four-package dependency knot, which no further package may join;
   - 14 router callers outside the kernel, one of them the documented `POST /complete` bypass;
   - 12 engine modules with network imports (`llm/providers/` excluded).

   Each check was proven to fail on a planted violation.
4. **R4 — Write the replica constraint down.** Until R6 lands, record "one gateway replica" as an
   explicit constraint (in an ADR and a startup check), so nobody scales it out and silently
   multiplies caps.

   *Built 2026-12-10* as [ADR-075](../architecture/075-single-gateway-replica.md). A second
   replica is detected through a lease in Redis, not refused, because a rolling deploy runs two
   briefly. It appears in `/health/ready`'s `replicas` block and in
   `aura_gateway_replica_conflict`, and `AuraGatewayMultipleReplicas` fires after 15 minutes.
   ADR-075's exit criteria are R6.

### Next (one to two months): pay down the hotspots

5. **R5 — Decompose by seam, not by rewrite.**
   - Split `build_router` into per-area modules; 34 such modules already exist under `api/`.
   - Move `Container` builders into `wiring/<subsystem>.py`, one function per subsystem.
   - Group `KernelDependencies` into a handful of typed bundles (retrieval, tools/execution,
     workspace/host, telemetry) so optional collaborators come as groups.
   - Use the 90-day churn list to choose the order.
6. **R6 — Externalize scaling state.**
   - Redis-backed LLM admission.
   - A durable task queue: a Postgres table with `SKIP LOCKED` and leases, the pattern the
     outbox already uses.
   - Move the legacy auth throttles onto the cache port.
   - Rebuild the BM25 index on a version bump instead of per worker.
   - Then decide on worker count against memory, and consider moving Whisper and the embedder
     out of the gateway process.
7. **R7 — Finish the strangler at auth and schema.**
   - Put `jwt_auth` and `rbac` behind `aura_core` ports.
   - Point `alembic/env.py` at neutral metadata.
   - Give each table one owner, and extend `test_single_access_path_per_table` to `users`,
     `goals`, `insights` and `github_identities`.
   - Remove the legacy `config.py`.

   *Slice 1 built 2026-12-10:* `tests/architecture/test_shared_table_access_paths.py` is a ratchet
   inventory of the 18 non-owner paths (raw SQL and legacy ORM imports) to `users`, `goals`,
   `insights` and `github_identities`. Moving the legacy services behind ports shrinks it.

### Later

8. **R8 — Generated contracts.**
   - Export OpenAPI in CI (not served in production).
   - Replace `JSONResponse` dict routes with response models.
   - Generate Dart and TypeScript types, or at least snapshot-test the schema.

   *Slice 1 built 2026-12-10:* `docs/schemas/api-v3-operations.txt` is a committed one-line-per-
   operation summary of the 300 operations `build_app` serves, checked by
   `tests/unit/test_api_contract_snapshot.py`, so a contract change appears in the reviewed diff.
   A ratchet holds the 185 operations with an untyped success response at or below that number.
   Still open: response models for those routes, and generated client types.
9. **R9 — A second sensitive-capable provider** (or a CPU fallback with an explicit quality
   downgrade), so an HF Space outage degrades turns instead of failing them.
10. **R10 — Governance pass.**
    - Reconcile ADR statuses and renumber the duplicate ADRs.
    - Fix the ADR table in `00-overview.md`.
    - Refresh `docs/status/` and the gap-register baseline.
    - Make a Railway env-var reference canonical instead of the VPS compose file.

    *Partly built 2026-12-10.* The duplicate ADR numbers (061, 073 and now 074) keep their numbers,
    because about 85 files cite them, and are disambiguated in `00-overview.md` instead.
    `tests/architecture/test_adr_numbers.py` blocks new duplicates and mislabelled overview rows.
    The overview table's seven wrong labels are fixed, and the deploy docs' references to the
    removed VPS path and the wrong healthcheck path are corrected. Still open: ADR statuses,
    `docs/status/`, the gap-register baseline, and a Railway env-var reference.

---

## 7. Draft ADR — Background execution plane on Railway

> **Filed as [ADR-074](../architecture/074-background-execution-plane-on-railway.md)
> (Proposed).** The filed version supersedes this summary. It adds the beat singleton
> heartbeat, an `AURA_BEAT_QUEUES` filter so `learning` entries stay off Railway until an
> ingestion worker exists, job freshness in `/health/ready`, and PROVEN exit criteria. It keeps
> the ADR-072 sweeps on Railway cron (option C) as designed.

**Status:** Draft (not filed) · **Date:** 2026-12-10 · **Deciders:** owner

**Context.**
- All of AURA's scheduled and queued work is Celery tasks, and Railway runs none of them.
- Retention and erasure purges, outbox delivery and workspace reaping therefore never happen
  in production, and no alert reports it.
- `test_celery_workers_run_no_user_tools` already guarantees that workers cannot reach the
  kernel, tools or task queue.

**Options.**

| | A: Celery worker + beat as Railway services | B: In-gateway scheduler with Postgres leases | C: Railway cron service per job |
| --- | --- | --- | --- |
| Complexity | Low: the code and compose definitions exist | Medium: port 16 tasks onto asyncio and leases | Medium: one entrypoint per job, plus a new queue for `.delay()` |
| Cost | +2 small services | none | per-run billing; cheap |
| Fit with existing code | Direct | Rewrites a working subsystem | Covers beat only, not queued tasks |
| Failure isolation | Good: a job crash does not touch the API | Poor: jobs share gateway memory and CPU | Good |
| Risk | Beat must stay at one replica (needs a lock or a documented constraint) | Lease bugs mean duplicate purges | Schedules live in Railway, not git |

**Recommendation: A.** It reuses tested code, keeps jobs out of the request path, and the
fitness test already bounds what workers can do. Add a beat lock or heartbeat so a second beat
replica is detected.

**Consequences.**
- Retention, outbox and reaping become observable.
- Two more services to deploy, which must be in the same gated deploy path (R2).
- Worker memory must be sized: confirm workers do not load the gateway's ML models.

**Actions.**
1. Create the services.
2. Add alerts for outbox age and beat heartbeat.
3. Run each purge once by hand and record the output in `docs/reports/`.
4. Update `railway-retention-and-beat.md` from "prepared" to the actual evidence.

---

## 8. Limits of this evaluation

- No live probe was run. Railway, GitHub and HF settings were not inspected. Deploy-topology
  statements rest on docs dated up to 2026-12-03.
- No test suite was run for this report.
- Line numbers are as of `a4db16dd` and will drift.
- Contract drift was spot-checked on three endpoints only.
