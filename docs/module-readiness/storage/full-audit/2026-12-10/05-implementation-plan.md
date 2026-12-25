# Storage module: implementation plan

**Date:** 2026-12-10 · **Base:** `main` at `a4db16dd` · **Mode:** DISCOVER output; nothing here has been built.
Work packages (WP-ST-nn) are grouped as **Release blockers**, **Before GA**, **After launch**, and one separate track for promoting `fares`. **OWNER STEP** marks work only the product owner can do (Railway dashboard, buckets, keys, published legal text).

Rules that apply to every package (from `CLAUDE.md`):
- A schema change is a new Alembic migration with a working `downgrade()`. Verify it on a real Postgres built by `alembic upgrade head` (`tests/postgres_migrations.py`), including `tests/load/test_migration_roundtrip_postgres.py`. A green default `pytest` does not prove a Postgres adapter.
- The default `pytest` suite must stay free of Docker, network and models; real-Postgres checks go in `tests/load` (`-m load`).
- Both suites (`pytest` and the legacy `unittest`) must pass. While CI runner availability is uncertain, run them locally and say so.
- "Built" and "tested" are not "proven": the release evidence for backups is the committed drill report.

## Release blockers

### WP-ST-01: Production backups and restore drill (OWNER STEP)

- **Gaps / requirements:** ST-001; NFR-001, NFR-002, NFR-003. Decisions D-6, D-7, R19.
- **Steps:**
  1. **OWNER STEP:** enable Railway native volume backups for the production Postgres; set retention ≤ 90 days; record date, schedule and retention in `docs/status/BACKEND_STATUS.md`.
  2. **OWNER STEP:** create the offsite bucket (same region, R19) and the Railway backup service from `deploy/backup/railway.Dockerfile` per `docs/deployment/backups.md` sections 1 and 2; hold the two age keys off Railway.
  3. Set the retention variables from WP-ST-05 before the first run.
  4. **OWNER STEP:** run `restore-drill.sh` into a fresh database twice: once from a native backup, once from the offsite set (each key). Record with `DRILL_RECORD`, render with `restore_drill_report.py`, commit `docs/reports/RAILWAY_RESTORE_DRILL_<date>.md` with measured RPO and RTO.
- **Dependencies:** WP-ST-05 retention values; WP-ST-10 connection budget (the backup job adds a connection).
- **Acceptance:** drill report committed with RPO ≤ 24 h and RTO ≤ 4 h for both sources; `AuraBackupStale` green for 7 days.
- **Test strategy:** existing `test_restore_drill_report.py`, `test_backup_secret_scope.py`, CI `backup-scripts`; the drill itself is the proof.
- **Blocks production:** **yes** (the only P0).

### WP-ST-02: Celery worker with beat on Railway (OWNER STEP)

- **Gaps / requirements:** ST-002; DATA-002.
- **Steps:**
  1. **OWNER STEP:** create one Railway service running the Celery worker with embedded beat, single replica (`docs/deployment/control-plane.md:30-46`), sharing the gateway's env (database, Redis broker, keys).
  2. Watch `/metrics` for 24 h: `aura_outbox_pending` near 0, oldest age < 120 s.
  3. After the first daily purge, record a dated query showing no audit rows older than 365 days, telemetry older than 90 days, or expired idempotency keys; commit to `docs/reports/`.
- **Dependencies:** WP-ST-10 (connection budget), WP-ST-06 (legal hold) must be in place before any purge for a held account could run; if a hold exists before WP-ST-06 ships, pause the purge tasks.
- **Acceptance:** DATA-002.
- **Blocks production:** **yes** (audit trail for tool calls, retention claims, erasure claim about idempotency keys).

### WP-ST-03: Erasure completeness and the schema-inventory test

- **Gaps / requirements:** ST-003; DATA-004, DATA-005, DATA-006, FR-001. Decision D-3.
- **Changes:** `api/admin_platform.py` `_erase_core`: (a) feedback step per D-3: null `prompt`, `response`, `comment` and the owner link, and any column that re-links (conversation or message id), keep rating and timestamp; (b) delete the owner's `aura_idempotency_keys`; (c) delete outbox rows whose payload carries the owner; (d) update `NOT_ERASED`. New `delete_for_owner` / de-identify methods on the feedback, idempotency and outbox ports with in-memory and Postgres adapters.
- **Migration:** if `aura_feedback.owner_id` is `NOT NULL`, a migration makes it nullable (with `downgrade()` that refuses or restores only when no NULLs exist, documented).
- **Schema-inventory test:** a `tests/load` test on an Alembic-built Postgres lists every table with an owner column from `information_schema` and fails if a table has neither an erasure step nor an entry in an exemptions list with a reason (payments, pseudonymised audit, D-3 feedback). A unit-level twin checks the step list against a committed table list so the default suite also catches a new table.
- **Acceptance:** DATA-004 to DATA-006; existing erasure tests green.
- **Test strategy:** unit (in-memory), Postgres load test seeding every owner-keyed table, legacy suite.
- **Blocks production:** **yes**.

### WP-ST-04: Export mirrors erasure; correct the encryption claim

- **Gaps / requirements:** ST-008; DATA-008, DATA-009, FR-002. Decision R21.
- **Changes:** first, replace `export.py:288` wording with an accurate statement (server-side encryption with per-user keys held by the service), approved by the owner; this can ship alone. Then add sections for agent and Engineer runs (including team-agent runs the user started), feedback ratings, personal-OS records, cloud and remote-control sessions, shared chats, push devices, Engineer consent, files-root listing; or list each in `not_included` with a reason. Page or stream large sections.
- **Acceptance:** coverage test derives the erasure step list and export sections and fails on any gap; IDOR test per new section; grep test for "end-to-end".
- **Dependencies:** WP-ST-03 (erasure list is the reference), WP-ST-07, WP-ST-08 for their new data.
- **Blocks production:** **yes** (wording fix); the full mirror is a release blocker because R21 was decided without deferral.

### WP-ST-05: Backup retention, retention policy, privacy notice, DR document

- **Gaps / requirements:** ST-018, ST-019, ST-024; NFR-004, NFR-005, NFR-006, DATA-003. Decisions R17, R18, R19, D-7.
- **Changes:** set retention so no copy is older than 90 days (for example 7 daily, 4 weekly, 2 monthly; offsite the same) in `backup.sh` defaults or the Railway env, with a test that computes the oldest kept set from the defaults; write the retention policy under `docs/production/` (table 1.1 of `03-…`); update `DISASTER_RECOVERY.md` to RPO 24 h / RTO 4 h at launch and 1 h RPO later; update the fares register's D-DR-1.
- **OWNER STEP:** publish the privacy-notice text stating that erased data leaves backups within 90 days, at the pages `legal_links.dart` points to; set native backup retention ≤ 90 days (WP-ST-01).
- **Acceptance:** NFR-004 test; documents committed; owner confirms the notice is live.
- **Blocks production:** **yes** (the notice and the 90-day claim must be true at launch).

### WP-ST-06: Legal-hold procedure

- **Gaps / requirements:** ST-020; DATA-010. Decision R18 (interim until D-ARCH-3).
- **Changes:** runbook in `docs/production/` (who may place a hold, how, how to lift, what is logged). Smallest mechanism: a hold list (table, with migration and downgrade, or operator setting) read by every purge task and by `erase_account`, which then refuses with a clear reason; place and lift write audit events. Interim before code ships: pause the purge tasks and refuse erasure for the held account by hand, as the runbook says.
- **Acceptance:** DATA-010 tests (purge skips, erasure refuses, audit events written).
- **Dependencies:** must ship with or before WP-ST-12 purges; coordinate with WP-ST-02.
- **Blocks production:** **yes** (R18 is "at launch").

### WP-ST-07: Per-user files root lifecycle (storage half of R14)

- **Gaps / requirements:** ST-022; DATA-007, part of DATA-008, NFR-007. Decisions R14, R21. The startup refusal for a shared root belongs to the Tools report's work package.
- **Changes:** erasure step removing the user's directory (`PerUserWorkspace.directory_for`); export listing; decide and record where the root lives on Railway (persistent volume) and whether it is in the backup set; if not backed up, say so in the retention policy.
- **OWNER STEP:** attach a Railway volume for the files root if it is to persist.
- **Acceptance:** DATA-007 test with a temp root; NFR-007 recorded.
- **Blocks production:** **yes**, because R14 makes the per-user root the production mode.

### WP-ST-08: Storage for schedules, triggers and team-owned agents

- **Gaps / requirements:** ST-023; DATA-012, DATA-013, DATA-014. Decisions R9, R9a-c, R13a, R21.
- **Changes:** migrations (each with `downgrade()`) for schedules, triggers, and team ownership of agents (`workspace_id` FK `ON DELETE CASCADE` to `aura_workspaces`, author link nullable and cleared at erasure); index for the scheduler's due-time query; per-plan caps for active schedules/triggers; team-agent usage charged to the team workspace; erasure, export, retention and quota entries.
- **Dependencies:** the Agents report's work package for behaviour; WP-ST-03's inventory test then covers the new tables.
- **Acceptance:** DATA-012 to DATA-014; real-Postgres round trip; EXPLAIN shows the due-time index used.
- **Blocks production:** **yes** for a release that ships R9 and R13 (the owner put both in this release).

## Before GA

### WP-ST-09: Migration safety on Railway

- **Gaps / requirements:** ST-005; NFR-008, NFR-009, NFR-010.
- **Changes:** `alembic/env.py` sets `lock_timeout` (for example 5 s) and `statement_timeout`, with a bounded retry; pre-deploy takes a snapshot or runs `backup.sh` before `upgrade head` (if Railway exposes no API for it, the owner takes a manual snapshot before migration-bearing deploys, and the runbook says so); `CREATE INDEX CONCURRENTLY` in an autocommit block for large tables.
- **Constraint:** the pre-deploy command is set in the Railway dashboard as `sh /app/scripts/railway-predeploy.sh`; changes go inside that script, never `&&`, `||` or `;` in the dashboard field (CLAUDE.md).
- **Acceptance:** unit test pins the settings; load test shows a blocked migration fails within the timeout; deploy log shows the snapshot before `=== MIGRATION OK ===`.
- **Blocks production:** no.

### WP-ST-10: Connection budget and database alerts

- **Gaps / requirements:** ST-006, ST-013; NFR-012, NFR-013.
- **Changes:** **OWNER STEP:** record `SHOW max_connections` for the Railway plan. Then set pool sizes in Railway env; extend the budget test to Railway settings including two overlapping deployments, Celery and the backup job; add pool-saturation and DB-size alert rules.
- **Blocks production:** no, but do it before WP-ST-02 adds a worker if the margin is unknown.

### WP-ST-11: Field encryption widened (R4) and ADR housekeeping

- **Gaps / requirements:** ST-007, ST-014, ST-026; SEC-001 to SEC-004, SEC-006.
- **Changes:** set the field-encryption ADR to Accepted with R4's scope and renumber one of the two 073 ADRs; decide global-knowledge protection (SEC-002); seal shared conversations, feedback text, user-owned document and chunk content, Engineer transcripts with per-user keys; migration encrypting existing rows in batches (with `downgrade()` that decrypts); confirm crypto-shred at erasure; owner decision on remote diffs and agent instructions (ST-026).
- **Test strategy:** Postgres raw-column test for the envelope; retrieval and BM25 rebuild tests; batch migration on a seeded copy with timing.
- **Blocks production:** no (R4 has no release date); raise if the owner says otherwise.

### WP-ST-12: Retention purge jobs (R12, R17)

- **Gaps / requirements:** ST-016; DATA-001.
- **Changes:** purge tasks for agent runs and steps (90 d), Engineer runs (90 d), remote-control file diffs (30 d), dead-lettered outbox rows (30 d); each skips held accounts (WP-ST-06); indexes on the age column where missing (migration with downgrade).
- **Dependencies:** WP-ST-02 (to run), WP-ST-06 (holds).
- **Deadline:** running before 30 days after launch, or the 30-day statements become untrue.
- **Blocks production:** no, with that deadline.

### WP-ST-13: Plan quotas (R20)

- **Gaps / requirements:** ST-021; DATA-011, FR-003.
- **Changes:** quotas for files-root bytes, memories, Engineer workspaces, run history in `plans/service.py`, enforced at write with a typed error (run history: delete the oldest finished runs instead, owner decision 2026-12-25); usage endpoint; client messages.
- **Blocks production:** no.

## After launch

| WP | Gaps | Summary | Blocks production |
|---|---|---|---|
| WP-ST-15 | ST-009 | Outbox enqueue in the caller's transaction, or documented; fault-injection test (NFR-014) | no |
| WP-ST-16 | ST-011, ST-012 | Client: wipe Desktop* tables on sign-out; `SQLITE_FULL` handling (DATA-015, FR-004); run the client suite with real counts | no |
| WP-ST-17 | ST-010 | Owner-scoped `DocumentStore.get`; architecture test (SEC-005) | no |
| WP-ST-18 | ST-017 | Confirm whether learning datasets are enabled on Railway; move to Postgres or a volume (NFR-007) | no |
| WP-ST-19 | ST-015 | Object storage and upload pipeline: needs a product decision on scope (D-OBJ-1 is only on fares) | no |
| WP-ST-20 | ST-025 | Owner decides retention for live feedback, notifications, shared conversations, push devices; add to the policy and purges | no |

## Separate track: promoting `fares` (WP-ST-14)

- **Gap / requirement:** ST-004; NFR-011. Decisions SD-1, SD-3, SD-4; D-ARCH-3 deferred.
- **Steps:**
  1. Rebase `fares` onto current `main`.
  2. Renumber fares' migrations after main's head (`0051`+, or later if `main` has moved), updating every `down_revision`; add a test that revision ids are unique across `alembic/versions`.
  3. Fix the two legacy test errors from CI job 146265020758: build the schema with Alembic (`relation "aura_archives" does not exist`) and destroy data keys explicitly before deleting `users` (`aura_user_data_keys_owner_id_fkey`).
  4. Keep archive-only deletion out of `main` until D-ARCH-3 (SD-3); ship by readiness (SD-1).
  5. Dry run on a production-shaped copy (SD-4): `alembic upgrade head` from main's head, lock timings, rollback through each `downgrade()`; commit the report to `docs/reports/`.
- **Acceptance:** single `alembic heads`; green `postgres`, `legacy` and `assurance-gate` on the merge commit; dry-run report committed.
- **Blocks production:** no for `main` as it stands; **yes** for any release that includes fares' storage work.

## Order and dependencies

1. Owner steps first: WP-ST-01 (with WP-ST-05's retention values) and WP-ST-02 (after WP-ST-10's `max_connections` check).
2. In parallel, code: WP-ST-03, then WP-ST-04 (wording fix can go first), WP-ST-06, WP-ST-07, WP-ST-05 documents.
3. WP-ST-08 alongside the Agents work for R9/R13.
4. Before GA: WP-ST-12 (needs 02 and 06), WP-ST-09, WP-ST-11, WP-ST-13.
5. WP-ST-14 only when the owner wants fares' storage work shipped.
