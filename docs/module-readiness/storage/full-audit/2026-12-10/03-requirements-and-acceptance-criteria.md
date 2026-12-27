# Storage module: requirements and acceptance criteria

**Date:** 2026-12-10 · **Base:** `main` at `a4db16dd`.
**MUST** = required for the release the owner described on 2026-12-10. **SHOULD** = required before general availability unless the owner accepts the risk in writing.
**Source** names the owner decision (`../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md`), an ADR, `CLAUDE.md`, or a finding (ST-) when the requirement follows from a defect rather than a new decision.
Every acceptance criterion is meant to be checked by a test, a committed report or a recorded command output. "Proven" needs that evidence; built or locally tested is not proven.

## 1. Retention

### 1.1 Retention table

| Data class | Store / table | Period | How it ends | Enforced today? | Source |
|---|---|---|---|---|---|
| Chat messages, conversations | `messages`, `conversations` (and synced `*_enc`) | Until the user deletes them | User delete (tombstone) or erasure | Yes, by user action and erasure | R17 |
| Memories | `aura_memories`, `memories` | Until the user deletes them | User delete or erasure | Yes, by user action and erasure | R17 |
| Agent runs and steps | `aura_agent_runs`, `aura_agent_steps` | **90 days** | Beat purge; erasure removes all at once | **No** purge exists | R12 |
| Engineer runs (incl. `sandbox_transcript`) | `aura_engineer_runs` | **90 days** | Beat purge; erasure | **No** purge exists | R17 |
| Remote-control file diffs | `aura_remote_files` (`diff`, `content`) | **30 days** | Beat purge; erasure | **No** age purge (events/commands are pruned by ack seq only) | R17 |
| Dead-lettered outbox rows | `aura_event_outbox` (dead-letter state) | **30 days** | Beat purge | **No** (kept forever, `postgres_outbox.py:161,200`) | R17 |
| Processed outbox rows | `aura_event_outbox` | Deleted when processed | Drain | Yes in code; drain does not run in production (ST-002) | existing |
| Audit events | `aura_audit_events` | **365 days** | `purge_audit_and_telemetry_task` | Code yes; not running in production (ST-002) | existing |
| Turn telemetry | `aura_turn_telemetry` | **90 days** | `purge_audit_and_telemetry_task` | Code yes; not running in production | existing |
| Idempotency keys (with response bodies) | `aura_idempotency_keys` | Until `expires_at` (about a day) | `purge_idempotency_keys_task` hourly | Code yes; not running in production | existing |
| Unsynced conversation transcripts | Redis | 30 days | TTL | Yes (Redis TTL) | existing |
| LLM response cache | Redis | 1 hour | TTL | Yes | existing |
| Feedback after erasure | `aura_feedback` | Bare rating and timestamp kept; text and owner link deleted at erasure | Erasure step | **No** (feedback not erased) | D-3 |
| Feedback for live accounts | `aura_feedback` | **Not decided** | n/a | n/a | open (ST-025) |
| Notifications, shared conversations, push devices | `aura_notifications`, `aura_shared_conversations`, `aura_push_devices` | **Not decided** (erased at account erasure) | n/a | n/a | open (ST-025) |
| Backups (native and offsite) | Railway native backups; offsite bucket | **90 days**, same region | Retention setting / GFS prune | **No**: defaults keep 6 monthly sets (`backup.sh:37-42`) | R19 |
| Data under legal hold | any | Held until the hold is lifted | Manual procedure | **No** procedure | R18 |

### 1.2 Retention requirements

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| DATA-001 | SHOULD (deadline: running before 30 days after launch, the shortest window) | Every period in table 1.1 marked with a number is enforced by a scheduled purge, and each purge skips accounts under legal hold (DATA-008). | Stated periods must be true of stored data. | (a) One purge task per class with a unit test that seeds rows either side of the boundary and asserts only the expired ones go. (b) A real-Postgres test of each purge query (`tests/load`, `-m load`). (c) Each task is in the beat schedule (test reads `celery_app.py`). | R12, R17, existing audit/telemetry periods |
| DATA-002 | MUST | The purges and the outbox drain actually run in production. | Code that never runs enforces nothing (ST-002). | (a) A Celery worker with beat runs on Railway (owner step). (b) `/metrics` shows `aura_outbox_pending` near 0 and oldest age < 120 s for 24 h. (c) A dated query shows zero rows older than each window, recorded in `docs/reports/`. | ST-002; prerequisite for D-3, R12, R17 |
| DATA-003 | MUST | A retention policy document under `docs/production/` lists table 1.1 and names the owner of each open row. | The interview asked for R17 to R19 to be persisted. | File exists; a unit test checks that every purge task named in `celery_app.py` appears in it. | R17, R18, R19 |

## 2. Erasure and export completeness

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| DATA-004 | MUST | Account erasure removes every row keyed to the person in every owner-keyed table, except documented exemptions (payments with `workspace_id SET NULL`; pseudonymised audit; D-3 feedback rating). | "forgotten: true" must be true. | (a) **Schema-inventory test:** reads every table with an owner column (`user_id`, `owner_id`, `actor`, `created_by`, `personal_owner`) from `information_schema` on an Alembic-built Postgres, and fails if any table has neither an erasure step nor an entry in an exemptions list with a reason. (b) Postgres load test: seed every owner-keyed table, erase, assert zero rows remain except the exemptions. | D-3, R21, ST-003 |
| DATA-005 | MUST | Erasure of `aura_feedback` deletes the prompt, response and comment text and the owner link; keeps only the rating and timestamp. | Owner decision D-3. | Test: after erasure, feedback rows for that owner have `owner_id` NULL (or removed), text columns NULL, rating and timestamp unchanged; no other column can re-link the row to the person (conversation id, message id). | D-3 |
| DATA-006 | MUST | Erasure deletes the person's `aura_idempotency_keys` rows and any `aura_event_outbox` rows whose payload carries their data, at erasure time, not by waiting for purges. | Response bodies and payloads hold personal data; the purge is not a substitute. | Test seeds both, erases, asserts none remain. `NOT_ERASED` no longer lists idempotency keys or feedback, or lists only what is still true. | ST-003, D-3 |
| DATA-007 | MUST | Erasure removes the person's directory under the per-user tool files root and any shared-root content attributable to them. | R14 makes the files root per user; it is user data. | Test with a temp root: create files, erase, directory gone. Erasure result reports it. | R14, R21 |
| DATA-008 | MUST | Data export mirrors erasure: every class erasure removes is exported (including runs of team agents the user started, feedback ratings, personal-OS records, cloud and remote-control sessions, shared chats, push devices, Engineer consent, files-root listing), or is listed in `not_included` with a reason. | Owner decision R21 (portability). | A test derives the erasure step list and the export section list from code and fails on any class in the first and missing from the second and from `not_included`. | R21 |
| DATA-009 | MUST | The export and any user-facing text describe encryption accurately: server-side encryption with per-user keys held by the service, not "end-to-end". | The current text is false (`export.py:288`). | Grep test over `aura_core/api` and client strings for "end-to-end" in data-protection statements; wording approved by the owner. | R21, ADR-032 |
| FR-001 | MUST | Self-service deletion and operator erasure keep their existing guarantees: retryable on partial failure, sole-owner refusal (409), session/device revocation, honest `not_erased`. | Regression guard while erasure is extended. | Existing `test_erasure.py`, `test_cloud_erasure.py`, `test_account_delete_team_owner.py` stay green. | existing |
| FR-002 | SHOULD | `GET /me/export` stays rate-limited and owner-scoped as sections are added; large sections stream or page. | Export size grows with R21. | IDOR test per new section; size test with a seeded large account. | R21 |

## 3. Legal hold

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| DATA-010 | MUST | A documented manual operator procedure places and lifts a legal hold on a named account. While held, purges skip the account and erasure is refused with a clear reason. Placing and lifting are audit-logged. | R18; once purges run (DATA-002), held data would otherwise be deleted. | (a) Runbook in `docs/production/` (who may place a hold, how, how to lift, what is logged). (b) If implemented as a hold flag: tests that purge and erasure skip/refuse a held account and that both actions write audit events. (c) If the interim is "pause all purges", the runbook says so and the owner accepts that erasure requests for held accounts are refused by hand. | R18; D-ARCH-3 still open |

## 4. Encryption scope

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| SEC-001 | SHOULD (R4 sets no release date) | Seal with the per-user data keys: `aura_shared_conversations.messages`, `aura_feedback` text fields, `aura_documents.content` and `aura_chunks.content` for user-owned documents, and `aura_engineer_runs.sandbox_transcript`. | R4 accepts and widens the field-encryption ADR. | Postgres test reads raw columns and asserts the encryption envelope for every listed column; retrieval and BM25 rebuild still pass; migration encrypts existing rows and has a working `downgrade()`. | R4, ADR-073 (field encryption) |
| SEC-002 | SHOULD | The ADR states how global knowledge (`owner_id` NULL) is protected, since no per-user key exists for it. | R4 says "per-user keys"; global rows have no user. | ADR text decides: platform key, or clear text with reason. Test matches the decision. | R4 (gap in the decision) |
| SEC-003 | SHOULD | Erasure crypto-shreds sealed data: destroying a user's data key makes every sealed column for that user unreadable, including in backups. | Backups keep data for 90 days (R19); a destroyed key limits what a restored backup reveals. | Test: seal, erase (key destroyed), attempt decrypt from a pre-erasure copy, fail. | R4, R19, ADR-032 |
| SEC-004 | SHOULD | Resolve the duplicate ADR number 073; set the field-encryption ADR to Accepted with R4's scope. | Ambiguous references (ST-014). | `ls docs/architecture` shows no duplicate three-digit prefix (test or CI check). | R4, interview documentation finding |
| SEC-005 | SHOULD | `DocumentStore.get` takes the owner, as `get_by_hash` does. | Removes reliance on every caller checking. | Architecture test forbids unscoped `documents.get` outside the store; IDOR suite green. | ST-010 |
| SEC-006 | SHOULD | Owner confirms that data outside R4 stays clear text: `aura_remote_files.diff/content` (30-day retention), custom agent instructions. | R4 did not list them. | Decision recorded; if sealed, same test as SEC-001. | ST-026 |

## 5. Quotas

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| DATA-011 | SHOULD (R20 sets no release date) | Plan quotas exist and are enforced on: per-user tool files root (bytes), memories (count or bytes), Engineer workspaces (count and/or disk), run history (count or retained runs), in addition to the existing knowledge `storage_bytes`. | R20. | Per-quota unit tests: at limit the write is refused with a typed error and no partial write, except run history, where the oldest finished runs are deleted and a new run is never refused (owner decision 2026-12-25; figures in DATA-AG-04 of the Agents requirements); usage is visible to the user (`GET /me/usage` or equivalent); plan values live in `plans/service.py` with the other limits. | R20 |
| DATA-012 | MUST | Per-plan caps on active schedules and triggers, and team-agent usage billed to the team workspace. | R9b, R13a. | Tests: creating one schedule over the cap is refused; a team agent's run increments the team workspace's counters, not the member's. | R9b, R13a |
| FR-003 | SHOULD | A user over quota gets a clear, localized message naming the quota and how to free space or upgrade. | Avoid silent failures. | Client test for each quota error code. | R20 |

## 6. New persisted entities

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| DATA-013 | MUST | Schedules and triggers (R9) and team-owned agents (R13a) are new Alembic-managed tables, each with an owner or `workspace_id` column, FK behaviour chosen on purpose, indexes for the scheduler's due-time query, a working `downgrade()`, and a row in the erasure, export, retention and quota decisions. | New personal/team data must join the same lifecycle. | Schema-inventory test (DATA-004) covers them automatically; migration round trip on real Postgres; scheduler query uses an index (EXPLAIN in a load test). | R9, R9a-c, R13a, CLAUDE.md |
| DATA-014 | MUST | A team-owned agent survives its author's erasure: the agent stays with the team, the author link is cleared (nullable, `ON DELETE SET NULL` or erasure step), and runs the author started are erased with the author and exported to them. | R13a ("survives its author leaving"), R21. | Test: author erased; agent still listed for the team with no author identity; author's runs gone; team admin's runs untouched. | R13a, R21 |

## 7. Backup and disaster recovery

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| NFR-001 | MUST | Railway native volume backups are enabled for the production Postgres. | D-6. | Owner records in `docs/status/BACKEND_STATUS.md` the date enabled, schedule and retention (≤ 90 days). | D-6, R19 |
| NFR-002 | MUST | The encrypted offsite backup job runs on Railway on a schedule, copies to an offsite bucket in the same region, and alerts when stale. | D-6, R19. | Backup service exists; `AuraBackupStale` heartbeat green for 7 days; latest manifest verified. | D-6, R19 |
| NFR-003 | MUST | A restore drill restores a Railway backup into a fresh database, runs `alembic upgrade head` and smoke checks, and measures RPO and RTO. The dated report is committed to `docs/reports/`. | Release evidence (D-6). | `docs/reports/RAILWAY_RESTORE_DRILL_<date>.md` shows measured RPO ≤ 24 h and RTO ≤ 4 h, from both the native backup and the offsite set, each with its decryption key. | D-6, D-7 |
| NFR-004 | MUST | Every backup copy (native and offsite) is deleted within 90 days. | R19 and the privacy statement depend on it. | `BACKUP_KEEP_*` / `BACKUP_OFFSITE_KEEP_*` set so the oldest set is ≤ 90 days (for example 7 daily, 4 weekly, 2 monthly); unit test over `backup.sh` defaults or the Railway env; native retention ≤ 90 days. | R19 |
| NFR-005 | MUST | The privacy notice says erased data leaves backups within 90 days. | R19. | Notice text reviewed by the owner and reachable from the client's legal links (`aura_client/lib/core/config/legal_links.dart`). | R19 |
| NFR-006 | MUST | `docs/production/DISASTER_RECOVERY.md` states RPO 24 h / RTO 4 h at launch and 1 h RPO as the later target. | D-7 resolves the conflict with `:61`. | Doc updated; fares register D-DR-1 updated. | D-7 |
| NFR-007 | SHOULD | The tool files root and any learning datasets are on a persistent volume and inside the backup set, or are confirmed disabled in production. | They hold user data outside Postgres. | Railway env and volume recorded; backup manifest lists them; drill restores them. | R14, ST-017, ST-022 |

## 8. Migration safety and database operations

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| NFR-008 | SHOULD | `alembic/env.py` sets `lock_timeout` (for example 5 s) and a `statement_timeout` for migrations; a migration that cannot get its lock fails fast instead of queueing every writer. | Pre-deploy migrations run against live traffic (ST-005). | Unit test pins both settings in `env.py`; a load test shows a blocked migration fails within the timeout. | ST-005, CLAUDE.md |
| NFR-009 | SHOULD (daily native backups already bound loss to RPO 24 h) | A backup or Railway snapshot is taken immediately before `alembic upgrade head` on Railway, and the pre-deploy log shows it. | A bad migration needs a restore point. | `railway-predeploy.sh` (or the owner's Railway setting) creates it; deploy log shows the snapshot id before `=== MIGRATION OK ===`. | D-6, ST-005 |
| NFR-010 | MUST | Every new migration has a working `downgrade()` and is verified on a real Postgres built with `alembic upgrade head` (round trip), per CLAUDE.md. Index creation on large tables uses `CREATE INDEX CONCURRENTLY` in an autocommit block. | CLAUDE.md migration rules. | `test_migration_downgrade_guard.py` and `tests/load/test_migration_roundtrip_postgres.py` green on the PR's CI run. | CLAUDE.md, CB-20 |
| NFR-011 | MUST (promotion of `fares`) | Single Alembic head after any `fares` merge; fares revisions renumbered after main's head; no revision id reused. | ST-004 collision. | `alembic heads` single; test that every revision id is unique across `alembic/versions`; production-shaped dry run report. | SD-1, SD-4, ST-004 |
| NFR-012 | SHOULD | The Railway connection budget is written down and tested: workers x pool + legacy pool + pre-deploy + backup + Celery, for two overlapping deployments, below the plan's `max_connections`. | ST-006. | `SHOW max_connections` recorded; budget test extended to Railway settings. | ST-006 |
| NFR-013 | SHOULD | Alerts for Postgres connection saturation and database size growth on Railway. | ST-013. | Rules in `deploy/monitoring/alerts/`; rule test fires on synthetic data. | ST-013 |
| NFR-014 | SHOULD | Outbox enqueue happens in the same transaction as the business write where one exists, or the gap is documented with its consequence. | ST-009. | Fault-injection test or ADR note. | ST-009 |

## 9. Client storage

| ID | Level | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| DATA-015 | SHOULD | Sign-out and `account_deleted` clear every account-scoped local table, including the Desktop* tables. | ST-011. | Client unit test: after sign-out every non-device table is empty. | ST-011 |
| FR-004 | SHOULD | A full local disk (`SQLITE_FULL`) is caught, shown as a storage-full state, and the outbox stays intact. | ST-012. | Unit test with a failing executor. | ST-012 |
