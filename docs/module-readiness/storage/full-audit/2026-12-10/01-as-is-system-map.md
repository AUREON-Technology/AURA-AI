# Storage module: as-is system map

**Date:** 2026-12-10 · **Base:** `main` at `a4db16dd` · Paths are relative to `aura_backend/` unless they start with `aura_client/`, `deploy/` or `docs/`.
Evidence levels: **READ** (source read), **RUN** (command run in this audit), **CI** (GitHub Actions log read), **DOC** (repo status docs, not re-verified live). Nothing here was observed on a live target.

## 1. Data stores

| Store | What lives there | Evidence |
|---|---|---|
| PostgreSQL (one database, one credential) | All relational data: v2 synced tables, `aura_*` platform tables, knowledge documents and chunks, graph, outbox, audit, billing | `alembic/versions/0001`…`0050` (READ); single DB per 2026-11-25 report A6, still true (READ) |
| Qdrant (Qdrant Cloud for Railway) | Versioned vector indexes (ADR-007); each point carries `owner_id` or the `GLOBAL_OWNER` sentinel | `aura_core/adapters/qdrant_store.py:398-415` (`_owner_filter`; no "all owners" mode) (READ) |
| Redis | Cache, relay bus, rate limits, refresh tokens, Celery broker, episodic transcripts with a 30-day TTL | `adapters/redis_cache.py`, `redis_relay_bus.py`; `api/admin_platform.py:460-466` (READ) |
| Local disk: learning datasets | `FileDatasetStore(settings.learning.dataset_dir)` | `aura_core/container.py:673` (READ). Whether enabled on Railway: UNVERIFIABLE |
| Local disk: tool files root | `AURA_TOOLS_FILES_ROOT`; optional one directory per user (`AURA_TOOLS_FILES_PER_USER`, default off) | `aura_core/config/settings.py:1262-1310`; `aura_core/tools/per_user_workspace.py:1-11, 92-93` (READ). Location and persistence on Railway: UNVERIFIABLE |
| Object/blob storage | **None.** Uploads are read whole into memory and stored as document text | `aura_core/api/v3.py:1385-1410` (`await file.read()`) (READ) |
| Client: Drift/SQLite | 21 tables: synced (Tasks, CalendarEvents, FinanceRecords, HealthRecords, Messages, Conversations, UserMemories, Projects, Goals), queues (OutboxEntries, PendingDeletes, SyncMetadata), device-local (OfflineModelWeights, TelemetryLogs, Desktop*) | `aura_client/lib/core/database/database.dart:376` (READ) |
| Client: secrets | `FlutterSecureStorage` via `core/security/aura_secure_storage.dart`, `core/auth/refresh_token_store.dart`, `encryption_service.dart` | READ (grep) |

## 2. Tables by domain (head `0050`)

| Domain | Tables | Owner / tenancy column | Delete behaviour |
|---|---|---|---|
| Identity | `users`, `github_identities` | `users.id`, `auth_subject` | Hard delete; children `ON DELETE CASCADE` (`0001:29`, `0005`) |
| v2 synced personal data | `tasks`, `calendar_events`, `finance_records`, `health_records`, `memories`, `insights`, `projects`, `goals`, `messages`, `conversations` | `user_id UUID FK users.id ON DELETE CASCADE` | Soft delete for sync (`deleted_at` tombstone, content blanked); hard delete through the `users` cascade at erasure (`0001`, `0003:40`, `0035:51`) |
| Data keys | `aura_user_data_keys` | `owner_id FK users(auth_subject) ON DELETE CASCADE` (`0019:32-33`) | Crypto-shred by cascade |
| Knowledge | `aura_documents`, `aura_chunks`, `aura_knowledge_sources`, `aura_corpus_revisions`, `aura_prompt_pins`, `aura_graph_*` (7 tables) | `owner_id TEXT` (NULL = global), no FK | Document delete = tombstone; erasure = hard delete (`knowledge/engine.py:696-724`, `postgres_store.py:589-603`) |
| Memory | `aura_memories` | `owner_id TEXT`, no FK | Hard delete via `forget_owner` |
| Agents / Engineer | `aura_agent_runs`, `aura_agent_steps`, `aura_engineer_runs`, `aura_agent_workspaces`, `aura_engineer_consents`, `aura_custom_agents`, `aura_tool_approvals` | `user_id` / `owner_id TEXT`, no FK to `users` | Explicit erasure steps (`api/admin_platform.py:544-596`). No age-based purge |
| Cloud / remote control | `aura_cloud_sandboxes`, `aura_cloud_sessions`, `aura_cloud_consents`, `aura_sandbox_usage`, `aura_remote_*` (8 tables) | `owner_id TEXT`, no FK | Explicit erasure steps; remote events/commands pruned by acknowledged sequence (`postgres_remote_control.py:271,318`); cloud retention purges (`tests/unit/test_cloud_retention.py`, 38 passed, RUN) |
| Workspaces / billing | `aura_workspaces`, `aura_workspace_members`, `aura_workspace_invites`, `aura_workspace_entitlements`, `aura_usage_counters`, `aura_subscriptions`, `aura_payments`, `aura_billing_contacts`, `aura_store_bindings`, `aura_store_events`, `aura_shared_conversations` | `workspace_id FK aura_workspaces ON DELETE CASCADE`; personal workspace `personal_owner FK users ON DELETE CASCADE` (`0020:34`) | Cascade; payments survive erasure with `workspace_id SET NULL` (`0030:35`) |
| Notifications / settings | `aura_notifications`, `aura_notification_settings`, `aura_push_devices`, `aura_user_model_settings`, `aura_user_token_limits` | `owner_id TEXT` | Explicit erasure steps |
| Platform / operations | `aura_audit_events`, `aura_turn_telemetry`, `aura_feedback`, `aura_event_outbox`, `aura_idempotency_keys`, `aura_approvals`, `aura_experiments*`, `aura_finetune_jobs`, `aura_model_versions`, `aura_service_keys`, `aura_control_*`, `aura_osv_*`, `aura_adaptation_*`, `aura_connectors`, `aura_connector_credentials` | Mixed (`actor`, `owner_id`, `created_by`, none) | Audit: actor pseudonymised on erasure. Telemetry: purged by owner reference. **Feedback, idempotency keys, outbox rows: not erased** (`admin_platform.py:460-466`) |

Hot-path indexes: `(user_id, updated_at)` and `(user_id, sync_txid)` on every synced table (`0001:60-99`, `0035:60-61`, `0014`); `(user_id, created_at DESC)` on agent runs (`0008:64`); `(created_at, id)` on Engineer runs (`0050`); partial `aura_user_data_keys (owner_id) WHERE status='primary'` (`0019:45`).

Not yet modelled (decided 2026-12-10, no schema on `main`): agent schedules and event triggers (R9, R9a-c); team-owned agents (R13a).

## 3. Tenancy and isolation

- Ownership is application-enforced: every storage port takes the owner (`ports/storage.py`). No Postgres row-level security (D-OWN-1 on the fares register chose app-enforced ownership).
- Qdrant filter has no cross-tenant mode (`qdrant_store.py:398-415`).
- `DocumentStore.get(document_id)` is **not owner-scoped**; every caller checks `owner_id` itself (`v3.py:1526-1531, 1586-1588`; `knowledge/engine.py:401-411, 657-662`; `cag/engine.py:428-436`) (READ). `tests/security/test_idor.py` with the team-owner deletion test: 86 passed (RUN).
- Most `aura_*` owner columns have no FK to `users`, so erasure must name each table explicitly (section 6).

## 4. Schema authority and migrations

- Alembic only. `tests/architecture/test_no_runtime_ddl.py` 5/5 passed (RUN). `alembic heads` → `0050 (head)` (RUN).
- Every revision has a working `downgrade()` except `0016` (deliberate `pass`, documented in the file: dropping the baseline would delete documents and memories). `test_migration_downgrade_guard.py` 27 passed (RUN).
- Railway applies migrations in the pre-deploy step: `scripts/railway-predeploy.sh:72` runs `timeout "$timeout_s" alembic upgrade head` with no backup call; `alembic/env.py` sets no `lock_timeout` or `statement_timeout`; `0050` uses a plain `CREATE INDEX` (documented in the file). `deploy/scripts/pre-migration-backup.sh` exists but is VPS-only (READ).
- Real-Postgres migration round trip and erasure tests: not run here; the findings report CI run 48448757247 on `a4db16dd` as green for `postgres` and `legacy` (CI).

## 5. Pool, sync, idempotency, outbox

- **Pool:** one shared `PostgresPool` per process, lazy `_get_pool()` behind an `asyncio.Lock`, `command_timeout_s=60`, idle lifetime 300 s (`postgres_store.py:89-116`; every adapter gets `pool=self._postgres_pool()`, `container.py:1437`). Connection budget is tested for the compose stacks only (`tests/unit/test_postgres_connection_budget.py:24,77-103`). Railway defaults: 25 per worker x `AURA_WORKERS=4` (`settings.py:1654-1696`); Railway `max_connections` not recorded.
- **Sync (`api/v2/sync.py`):** transaction-id cursor (`sync_txid`, snapshot xmin), keyset paging, client mutation UUID makes retries idempotent, last-writer-wins on a bounded client clock, `SELECT … FOR UPDATE` for read-then-write (`:561-566`), tombstones win (`:583-586`), server-owned columns stripped (`:107-110`), push capped at 500 mutations, pull at 5000 rows.
- **Idempotency:** `aura_idempotency_keys` (PK `user_id, operation, idem_key`; stores `response_body BYTEA` and `expires_at`) with an hourly purge task (`postgres_idempotency.py:241-246`; `celery_app.py` beat entry `purge-idempotency-keys`, 3600 s).
- **Outbox:** `aura_event_outbox` with `FOR UPDATE SKIP LOCKED`, per-entry lease renewal, attempts and dead-letter, `stats()` metric (`postgres_outbox.py`). Durable event types `DocumentIngested`, `ToolCallsRecorded` (`triggers/specs.py:131`); draining replays tool-call audit records into the audit sink (`domain/events.py:188-194`). Enqueue happens on its own connection after the caller's write (`adapters/runtime.py:192-196`), so it is not atomic with the business write. Processed rows are deleted; dead-lettered rows are kept indefinitely (`postgres_outbox.py:161,200`).
- **Scheduled jobs:** `celery_app.py` beat schedule includes `drain_event_outbox_task` (60 s), `purge_idempotency_keys_task` (hourly), `purge_audit_and_telemetry_task` (03:20 daily), `reap_agent_workspaces_task`. **Production runs no worker or beat** (DOC: `docs/status/BACKEND_STATUS.md`, update 2026-12-03, `aura_outbox_pending 3`, oldest age 674,750 s, "Not fixed").

## 6. Encryption boundary

| Data | Protection | Evidence |
|---|---|---|
| `aura_memories.content`, `aura_personal_os_records.fields`, cloud sessions | Fernet field cipher (`aura-enc:v1:` envelope) | `field_crypto.py`; `test_field_crypto.py` 37 passed (RUN) |
| Synced `*_enc` columns | Per-user AES-GCM data keys, wrapped by the server keys (ADR-032) | `aura_user_data_keys`; `test_user_data_keys.py` 13 passed (RUN) |
| Third-party tokens, connector credentials | Separate key (`secrets_crypto.py`, `credential_vault.py`) | READ; `test_secrets_crypto.py` 6 passed (RUN) |
| Startup guard | Production refuses to start without a key | `container.py:3515-3531` (READ) |
| **Clear text today** | `aura_documents.content`, `aura_chunks.content`, `aura_shared_conversations.messages`, `aura_feedback` (prompt, response, comment), `aura_remote_files.diff/content`, `aura_engineer_runs.sandbox_transcript`, custom agent instructions | ADR-004 `:61-79`; `073-field-encryption-…md` ("Proposed… nothing in this ADR is built"); `0044_remote_control.py:111-121`; adapters without a cipher: `postgres_feedback.py`, `postgres_sharing.py`, `postgres_remote_control.py`, `postgres_custom_agents.py` (READ) |
| Model | Server-readable, not end-to-end | `docs/architecture/004-memory-taxonomy.md:61-101` (READ) |

Lexical (BM25) retrieval runs in process (`knowledge/engine.py:240`), not in Postgres full-text search, so sealing chunk text would not break a database index; it adds decryption cost to index rebuilds.

## 7. Erasure and export

- **Erasure:** `erase_account` (`api/admin_platform.py:604-691`) runs about 25 steps in `_erase_core` (`:469-601`), keeps the `users` row if any step fails (so it can be retried), refuses a sole team owner (409), revokes sessions, devices and live tokens, then deletes `users` (cascade). It reports `NOT_ERASED` with every result (`:460-466`): feedback records; audit events (kept, actor pseudonymised, IP dropped); LLM response cache (1 h); idempotency keys ("expire within a day"); unsynced transcripts (30 days). Self-service `POST /api/v3/account/delete` reuses it (`api/account.py:38-66`). The idempotency claim is false on Railway because the purge never runs (section 5). The tool files root is not an erasure step (grep of `admin_platform.py` for `files_root`: no match).
- **Export:** `GET /me/export` returns 7 sections, rate-limited and owner-scoped, plus per-session export (`aura_core/api/export.py:134, 266-299`). Its `not_included` list says synced chat history is "end-to-end encrypted; export it from the app" (`export.py:288`), which ADR-032 ended (the server holds wrapped data keys). Not exported: agent/Engineer runs, feedback, personal-OS records, cloud and remote-control sessions, shared chats, push devices, Engineer consent, files root content.
- Tests: `test_erasure.py` 5, `test_cloud_erasure.py` 4, `test_export_api.py` 25 passed (RUN). No test derives the owner-keyed table list from the schema. The only real-Postgres erasure test (`test_erasure_postgres.py::test_erase_owner_removes_every_row_and_chunk_and_nothing_else`) covers knowledge only.

## 8. Backups and disaster recovery

- **Built:** `deploy/scripts/backup.sh` (age-encrypted to two keys, manifest, verify before prune, GFS retention, up to two offsite providers with a quorum), `restore.sh`, `restore-drill.sh`, `restore_drill_report.py`, Railway cron image `deploy/backup/railway.Dockerfile`, seven `AuraBackup*` alert rules. Local tests: `test_backup_secret_scope.py` 4, `test_restore_drill_report.py` 4 passed (RUN); CI job `backup-scripts` green (CI, as reported).
- **Retention defaults:** `KEEP_DAILY=7`, `KEEP_WEEKLY=4`, `KEEP_MONTHLY=6`, offsite inheriting the same (`backup.sh:37-42`). Six monthly sets reach back about six months.
- **Coverage:** Postgres, Redis, Qdrant. Not the tool files root, not learning datasets, not secrets.
- **Live status (DOC):** "Built and tested locally, not run on Railway" (`docs/deployment/backups.md:17-30`); Railway backup service "not yet created" (`docs/status/BACKEND_STATUS.md`); RPO/RTO "Never measured" (`docs/production/DISASTER_RECOVERY.md:51`); proposed Postgres RTO ≤ 1 h (`:61`), which D-7 replaces with 4 h. Only drill report in `docs/reports/`: `phase-a2-restore-drill.md` (2026-08-23, local/VPS). Railway-native volume backups: UNVERIFIABLE.
- Monitoring: no Postgres pool-saturation or database-size alert for Railway; `AuraDiskFilling` is node-exporter (VPS) (`deploy/monitoring/alerts/aura.yml`).

## 9. Quotas

Per-workspace `storage_bytes` (knowledge), message counts, Engineer gate and seats (`plans/service.py:238`). No quota on memories, tool files root, Engineer workspaces or run history (R20 asks for all four).

## 10. Client storage (Flutter)

- `wipeUserData()` (`aura_client/lib/core/database/database.dart:525-546`) clears 13 user tables and calls `forgetDataKeys()`; called on sign-out and on `account_deleted` (`auth_provider.dart:558,663`). It does not clear `DesktopWorkspaces`, `DesktopEditorState`, `DesktopLayoutState`, `DesktopAgentState` (`database.dart:304-375`).
- Outbox with a retryable flag (`core/sync/outbox_ack.dart`) and a sync alert banner.
- No `SQLITE_FULL` / disk-full handling found (grep over `aura_client/lib`).
- Client behaviour was not run (no Flutter run in this audit).

## 11. The `fares` branch

`origin/fares` @ `965c8ec2`: 18 commits ahead, 196 behind `main`, merge-base `4b2ae4ea` (2026-12-06) (RUN). Holds migrations 0050 to 0055 (archive and organizations, billing ledger, devices/files/sync, knowledge lifecycle, learning/outbox/audit links, messages-ensure-conversation) and 33 schema-only tables. Its `0050` collides with main's `0050` (both `revision "0050"`, `down_revision "0049"`). None of it is on `main`. Details in `04-gap-and-risk-register.md` ST-004.
