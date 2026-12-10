# Storage module: gap and risk register

**Date:** 2026-12-10 · **Base:** `main` at `a4db16dd`. Severity: **P0** blocks release, **P1** must be fixed for this release, **P2** before general availability, **P3** low.
Evidence levels: READ, RUN, CI, DOC (see `01-as-is-system-map.md`). "UNVERIFIABLE" marks live state this audit could not see. Decisions are from `../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md`.
**Counts: P0 1 · P1 9 · P2 7 · P3 9 = 26**, plus 1 accepted risk. ST-001 to ST-017 come from the findings baseline, updated for today's decisions; ST-018 to ST-026 are new (decided-but-unbuilt behaviour and documentation gaps).

## P0

### ST-001: No proven backup of production data

- **Decision:** D-6 (Railway native backups and the encrypted offsite job; committed restore drill is the release evidence), D-7 (RPO 24 h / RTO 4 h), R19 (90 days, same region).
- **Evidence (DOC/READ):** `docs/status/BACKEND_STATUS.md` (Railway backup service "not yet created on Railway"); `docs/deployment/backups.md:17-30` ("Built and tested locally, not run on Railway"); `docs/deployment/launch-readiness.md` item 4; `docs/production/DISASTER_RECOVERY.md:51` (RPO/RTO "Never measured"); GAP-028 open; `docs/reports/` holds only `phase-a2-restore-drill.md` (2026-08-23, local/VPS). Whether Railway-native volume backups are enabled: **UNVERIFIABLE**.
- **Impact:** loss or corruption of the Railway Postgres, or a bad migration in pre-deploy, may be unrecoverable.
- **Root cause:** owner steps in `backups.md` sections 1 and 2 not done.
- **Correction:** owner enables Railway native backups; creates the Railway backup service (`deploy/backup/railway.Dockerfile`) and offsite bucket in the same region; runs `restore-drill.sh` against both the native backup and the offsite set; commits `docs/reports/RAILWAY_RESTORE_DRILL_<date>.md`. WP-ST-01.
- **Verification:** committed drill report with measured RPO ≤ 24 h and RTO ≤ 4 h; `AuraBackupStale` heartbeat green. Even if native backups turn out to be on, this stays P0 until the drill report exists, because D-6 made the drill the release evidence.

## P1

### ST-002: Production runs no Celery worker or beat

- **Decision:** not a decision; owner deployment step (interview, "Not decided here"). D-3, R12, R17 depend on it.
- **Evidence:** `BACKEND_STATUS.md` update 2026-12-03 (`aura_outbox_pending 3`, oldest age 674,750 s, "Not fixed") (DOC); beat schedule in `celery_app.py` (`drain_event_outbox_task` 60 s, `purge_idempotency_keys_task` hourly, `purge_audit_and_telemetry_task` daily) (READ); `triggers/specs.py:131`; `domain/events.py:188-194`; `docs/deployment/control-plane.md:30-46`. Current backlog: UNVERIFIABLE.
- **Impact:** tool-call audit records ride the outbox and never reach `aura_audit_events`; `DocumentIngested` reactions never run; audit (365 d) and telemetry (90 d) purges never run; idempotency keys with stored response bodies are never purged, so `NOT_ERASED`'s "expire within a day" is false; none of the R12/R17 purges can run once written.
- **Root cause:** worker/beat service never created on Railway.
- **Correction:** owner creates one worker with embedded beat, single replica (`control-plane.md:33`). WP-ST-02.
- **Verification:** `/metrics` `aura_outbox_pending` near 0 and oldest age < 120 s for 24 h; a dated query showing no rows older than each retention window, committed to `docs/reports/`.

### ST-003: Erasure does not reach every table holding a person's data

- **Decision:** D-3 (feedback: keep bare rating and timestamp, delete text and owner link); R21 (export mirrors erasure).
- **Evidence (READ):** `api/admin_platform.py:460-466` `NOT_ERASED` lists "feedback records" and "idempotency keys (expire within a day)"; `_erase_core` `:469-601` has no step for `aura_feedback`, `aura_idempotency_keys` or `aura_event_outbox`; `0016_runtime_tables_baseline.py` (`aura_feedback` with `prompt`, `response`, `comment`, `owner_id`); `0006_idempotency_keys.py:32-47` (`response_body BYTEA`). `tests/unit/test_erasure.py` (5 tests, RUN) is store-by-store; no test derives the table list from the schema.
- **Impact:** personal content survives a result that says the account is forgotten; idempotency response bodies persist indefinitely on Railway (ST-002).
- **Root cause:** erasure built store by store; feedback deferred while the field-encryption ADR was Proposed.
- **Correction:** feedback step per D-3 (null text fields and owner link; keep rating and timestamp; also clear any column that re-links, such as conversation or message id); delete idempotency keys and owner-bearing outbox rows at erasure; schema-inventory test over `information_schema` with an exemptions list; update `NOT_ERASED`. WP-ST-03.
- **Verification:** DATA-004 to DATA-006 tests, including a Postgres load test that seeds every owner-keyed table, erases, and finds only documented exemptions.

### ST-004: `fares` cannot be merged as is (promotion path only; `main` unaffected)

- **Decision:** SD-1 (ship fares split by readiness), SD-3 (archive-only deletion held for legal), SD-4 (green CI plus production-shaped dry run); D-ARCH-3 deferred, R18 is the interim.
- **Evidence:** (a) revision-id collision: `git show origin/fares:aura_backend/alembic/versions/0050_archive_organizations_identity.py` lines 41-42 vs `0050_engineer_runs_created_index.py:27-28`, both `revision = "0050"`, `down_revision = "0049"` (RUN/READ); (b) #451 merged into `fares` with `postgres`, `legacy`, `assurance-gate` red; CI job 146265020758: load 274 passed, legacy `Ran 46 tests … FAILED (errors=2)` (`relation "aura_archives" does not exist`; `aura_user_data_keys_owner_id_fkey` blocks `DELETE FROM users`) (CI); (c) D-ARCH-3 deferred; (d) no dry run. F-01 (messages FK) is fixed on fares by `0055`.
- **Impact:** a database stamped with main's `0050` would be treated as past fares' `0050`, so the archive/FK rewrite would silently never run (inferred from Alembic's revision map; not executed); merging would also change erasure into indefinite archive without a legal decision.
- **Root cause:** parallel branch numbering; erasure semantics changed without updating legacy tests.
- **Correction:** renumber fares' chain after main's head (`0051`+, and after any revision `main` adds meanwhile); rebase; fix the two legacy tests (Alembic-built schema; explicit key destruction on erase); keep archive-only deletion out until D-ARCH-3; dry run on a production-shaped copy. WP-ST-14.
- **Verification:** single `alembic heads` after merge; unique-revision-id test; green `postgres` and `legacy` on the merge commit; dry-run report with lock timings in `docs/reports/`.

### ST-008: Export incomplete, and it makes a false encryption claim (raised from P2)

- **Decision:** R21 (export mirrors erasure, including team-agent runs the user started and feedback ratings; replace the false "end-to-end encrypted" claim).
- **Evidence (READ):** `aura_core/api/export.py:266-299` (7 sections); `:288` `"synced chat history (end-to-end encrypted; export it from the app)"`; ADR-004 `:69-74`; ADR-032 (server holds wrapped data keys).
- **Impact:** a user-facing statement about security is untrue; portability is partial (agent/Engineer runs, feedback, personal-OS records, cloud and remote-control sessions, shared chats, push devices, Engineer consent, files root are missing).
- **Root cause:** export built incrementally; wording predates ADR-032.
- **Correction:** correct the wording now (small change); add sections or `not_included` reasons; coverage test against the erasure step list. WP-ST-04.
- **Verification:** DATA-008 and DATA-009 tests.

### ST-018: Backup retention defaults exceed 90 days (new)

- **Decision:** R19 (90 days; privacy notice must say erased data leaves backups within 90 days).
- **Evidence (READ):** `deploy/scripts/backup.sh:37-42`: `KEEP_DAILY=7`, `KEEP_WEEKLY=4`, `KEEP_MONTHLY=6`; offsite values default to the same. Six monthly sets reach back about six months. `deploy/backup/railway.Dockerfile` sets no retention variables (grep). Railway native backup retention: UNVERIFIABLE.
- **Impact:** with defaults, erased data stays in backups for about six months; the 90-day statement R19 requires would be false.
- **Root cause:** GFS defaults chosen before R19.
- **Correction:** set retention so no copy is older than 90 days (for example `KEEP_MONTHLY=2` with 7 daily and 4 weekly, same offsite) in the script defaults or the Railway env, and native retention ≤ 90 days; pin it with a test. WP-ST-05.
- **Verification:** NFR-004 test; drill report lists the oldest retained set date.

### ST-019: No privacy-notice text or retention policy carries the decided periods (new)

- **Decision:** R19 (notice must state 90 days), R17, R18; the interview asks for a retention policy document under `docs/production/`.
- **Evidence:** no retention policy document under `docs/production/` (READ); the client links to external legal pages (`aura_client/lib/core/config/legal_links.dart`), whose content is not in the repo: **UNVERIFIABLE** whether they mention backups.
- **Impact:** users are not told how long erased data persists; the owner's decisions exist only in an interview record.
- **Root cause:** decisions taken today.
- **Correction:** write `docs/production/` retention policy (table 1.1 in `03-…`); owner updates the published privacy notice. WP-ST-05 (doc), owner step (notice).
- **Verification:** DATA-003, NFR-005.

### ST-020: No legal-hold procedure (new)

- **Decision:** R18 (documented manual operator procedure: pause purges and erasure for a named account, audit-logged) until legal settles D-ARCH-3.
- **Evidence:** no runbook or hold flag found in `docs/production/`, `api/admin_platform.py` or `celery_app.py` (READ, grep for "hold").
- **Impact:** once ST-002 is fixed, purges would delete data under a hold; erasure cannot be paused for a dispute.
- **Root cause:** not designed.
- **Correction:** runbook plus the smallest mechanism that satisfies "named account": a hold list that purges and erasure consult, with audit events on place/lift. Interim before code: pause the purge tasks entirely and refuse erasure by hand, stated in the runbook. WP-ST-06.
- **Verification:** DATA-010.

### ST-022: Per-user files root is outside erasure, export, backup and quota (new)

- **Decision:** R14 (split per user; shared root in production refuses to start unless acknowledged), R20 (quota on files root), R21.
- **Evidence (READ):** `aura_core/tools/per_user_workspace.py:1-11, 92-93` (one directory per user, opt-in `AURA_TOOLS_FILES_PER_USER`, default off, `settings.py:1262-1310`); no `files_root` reference in `api/admin_platform.py` or `aura_core/api/export.py` (grep); `backup.sh` covers Postgres, Redis, Qdrant only. Where the root lives on Railway and whether it is a persistent volume: **UNVERIFIABLE**.
- **Impact:** user files survive erasure, are not exportable, are not backed up, and are unbounded; on an ephemeral container filesystem they vanish on redeploy.
- **Root cause:** the files root was designed as a tool sandbox, not as user data.
- **Correction:** erasure step (DATA-007), export listing (DATA-008), quota (DATA-011), persistent volume plus backup coverage or an explicit "not backed up" statement (NFR-007). WP-ST-07 (shared with the Tools report's R14 package).
- **Verification:** DATA-007, DATA-011, NFR-007.

### ST-023: Schedules, triggers and team-owned agents have no storage design (new)

- **Decision:** R9, R9a-c (recurring and event-triggered runs in this release), R9b (per-plan cap on active schedules/triggers), R13, R13a (team-owned agents survive their author; billed to the team).
- **Evidence:** no tables for schedules, triggers or team ownership of agents on `main` (`alembic/versions` through `0050`, READ); `aura_custom_agents` is keyed by `owner_id TEXT` with no workspace column (READ via the findings' table map).
- **Impact:** without a deliberate design, these entities will miss erasure, export, retention and quota, or delete a team agent when its author is erased.
- **Root cause:** scope decided today.
- **Correction:** migrations (with downgrade) for schedules, triggers, team ownership; workspace FK with cascade on workspace deletion; author link cleared on erasure; due-time index; covered by the schema-inventory test. WP-ST-08 (storage half of the Agents report's work package).
- **Verification:** DATA-012 to DATA-014.

## P2

### ST-005: Migration safety on Railway

- **Evidence (READ):** `scripts/railway-predeploy.sh:72` (`timeout "$timeout_s" alembic upgrade head`, no backup); `alembic/env.py` (no `lock_timeout`/`statement_timeout`); `0050` plain `CREATE INDEX` (documented); `deploy/scripts/pre-migration-backup.sh` is VPS-only.
- **Impact:** a migration waiting for a lock queues every writer for up to the 200 s step timeout; no restore point for a bad migration.
- **Root cause:** Railway path added after the VPS path.
- **Correction:** `lock_timeout` and `statement_timeout` in `env.py` with a retry; snapshot or `backup.sh` before `upgrade head` (D-6 makes native snapshots available); `CONCURRENTLY` for large tables. WP-ST-09.
- **Verification:** NFR-008, NFR-009.

### ST-006: Railway connection budget not recorded (live state UNVERIFIABLE)

- **Evidence (READ):** `tests/unit/test_postgres_connection_budget.py:24,77-103` (compose only); `settings.py:1654-1696` (25 per worker x 4 workers = 100); `docs/deployment/control-plane.md:117-122`; old and new deployments overlap for `drainingSeconds: 180`.
- **Impact:** connection refusals under load or during a deploy, made worse once a Celery worker (ST-002) and backup job (ST-001) connect.
- **Correction:** record `max_connections`; set pool sizes on Railway; extend the budget test. WP-ST-10.
- **Verification:** NFR-012.

### ST-007: User content in clear text in Postgres

- **Decision:** R4 (accept the field-encryption ADR and widen it to shared conversations, feedback, knowledge documents and Engineer transcripts, with per-user keys).
- **Evidence (READ):** ADR-004 `:61-79`; `073-field-encryption-…md` ("Proposed… nothing in this ADR is built"); adapters with no cipher (`postgres_feedback.py`, `postgres_sharing.py`); `0016` (`aura_engineer_runs.sandbox_transcript`); `aura_documents.content`, `aura_chunks.content`.
- **Impact:** a database dump exposes this content (age-encrypted backups mitigate the backup path).
- **Open design points:** global knowledge (`owner_id` NULL) has no per-user key (SEC-002); BM25 is rebuilt in process (`knowledge/engine.py:240`), so sealing chunk text costs decryption at rebuild, not an index.
- **Correction:** ADR accepted with R4 scope; field cipher with per-user keys; migration that encrypts existing rows, with downgrade; Postgres raw-column tests. WP-ST-11.
- **Verification:** SEC-001 to SEC-003.

### ST-009: Outbox not transactional with the business write

- **Evidence (READ):** `adapters/runtime.py:192-196`; `postgres_outbox.py:63-77`.
- **Impact:** a crash between commit and enqueue loses the event and the tool-call audit it carries; duplicates possible on retry.
- **Correction:** enqueue in the caller's transaction where one exists, or document it. WP-ST-15.
- **Verification:** NFR-014.

### ST-015: No object storage or upload pipeline (scope)

- **Evidence (READ):** `v3.py:1385-1410`; 2026-11-25 report A1 to A5, A15; fares' 33 schema-only tables unmerged.
- **Impact:** the IDE-storage scope of the design documents is not delivered; large uploads are held in memory.
- **Correction:** product decision on scope and order (D-OBJ-1 is recorded only on fares). After launch.
- **Verification:** n/a until built.

### ST-016: Decided retention periods have no purge jobs (updated: decided, unbuilt)

- **Decision:** R12 (agent runs and steps 90 days), R17 (Engineer runs 90 days; remote-control diffs and dead-lettered outbox rows 30 days; messages and memories until the user deletes them).
- **Evidence (READ):** `celery_app.py` beat schedule has no task for these; `postgres_outbox.py:161,200` keeps dead-lettered rows; remote events/commands pruned only by ack sequence (`postgres_remote_control.py:271,318`).
- **Impact:** stated retention untrue; unbounded growth of personal data.
- **Correction:** four purge tasks with legal-hold skip (ST-020); needs ST-002 to run. WP-ST-12. The fares register's D-ENG-1 should be reconciled with R17.
- **Verification:** DATA-001, DATA-002.

### ST-021: Quotas only on knowledge storage (new)

- **Decision:** R20 (plan quotas on per-user files root, memories, Engineer workspaces, run history).
- **Evidence (READ):** `plans/service.py:238` (`storage_bytes` per workspace for knowledge; messages; Engineer gate; seats); no quota for the four R20 classes.
- **Impact:** one account can grow storage without limit.
- **Correction:** quotas in the plans service, enforced at write; usage visible. WP-ST-13.
- **Verification:** DATA-011, FR-003.

## P3

| ID | Finding | Evidence | Impact | Root cause | Correction | Verification |
|---|---|---|---|---|---|---|
| ST-010 | `DocumentStore.get(document_id)` is not owner-scoped; callers check (all checked do) | `v3.py:1526-1531, 1586-1588`; `knowledge/engine.py:401-411, 657-662`; `cag/engine.py:428-436`; IDOR suite 86 passed (RUN) | A future caller that forgets is an IDOR | Port signature | Add `owner_id` to `get` | SEC-005 |
| ST-011 | Client `wipeUserData` leaves Desktop* tables (repo paths, open tabs) | `aura_client/lib/core/database/database.dart:304-375, 525-546` | Next account on the same desktop sees the previous user's project paths | Tables added after the wipe list | Add them to the wipe | DATA-015 |
| ST-012 | No client handling for `SQLITE_FULL` | grep over `aura_client/lib` | Offline writes may fail silently | Not designed | Storage-full state; keep outbox | FR-004 |
| ST-013 | No Railway alerts for pool saturation or DB size | `deploy/monitoring/alerts/aura.yml` | Exhaustion found by failure | VPS-era monitoring | Add rules | NFR-013 |
| ST-014 | Two ADRs numbered 073 | `docs/architecture/073-field-encryption-for-shared-conversations-and-feedback.md`, `073-remote-control-pairing.md` | Ambiguous references (both module audits cited "ADR-073" for different things) | Parallel authoring | Renumber one; set the field-encryption ADR to Accepted (R4) | SEC-004 |
| ST-017 | Learning datasets on local disk; ephemeral on Railway and not backed up | `container.py:673`; whether enabled on Railway: UNVERIFIABLE | Lost on redeploy | Compose-era design | Confirm; move to Postgres or a volume | NFR-007 |
| ST-024 | DR document conflicts with D-7 (new) | `docs/production/DISASTER_RECOVERY.md:61` (Postgres RTO ≤ 1 h) vs D-7 (RTO 4 h); fares register D-DR-1 | Two targets quoted | Doc predates D-7 | Update both | NFR-006 |
| ST-025 | Retention not decided for live feedback rows, notifications, shared conversations, push devices (new) | R17 does not list them; no purge in `celery_app.py` | Indefinite retention while the account lives | Not in the interview | Owner decides; add to the retention policy | DATA-003 |
| ST-026 | Clear text outside R4: `aura_remote_files.diff/content`, custom agent instructions (new) | `0044_remote_control.py:111-121`; `postgres_remote_control.py`, `postgres_custom_agents.py` (no cipher) | A dump exposes code diffs and instructions; diffs limited to 30 days by R17 once purged | R4 scope | Owner confirms clear text is acceptable or widens R4 | SEC-006 |

## Accepted risk

| ID | Risk | Decision | Owner | Mitigation recorded | Residual |
|---|---|---|---|---|---|
| AR-ST-1 | The offsite backup copy is in the same region as production; a regional loss can take both | R19 | Product owner | Offsite copy still protects against provider-account or service loss; Railway native backups add a second copy | Region-wide outage or loss is not recoverable within RTO 4 h |
