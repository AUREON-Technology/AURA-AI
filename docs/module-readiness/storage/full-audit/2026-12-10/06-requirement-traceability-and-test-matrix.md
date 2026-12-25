# Storage module: requirement traceability and test matrix

**Date:** 2026-12-10 · **Base:** `main` at `a4db16dd`.
**Status words:** **PASS** (run or code evidence for every acceptance criterion), **PARTIAL** (some criteria met with evidence), **GAP** (not built or contradicted), **UNVERIFIABLE** (depends on live state or a run this audit could not do). Nothing is PASS on CI evidence alone unless the criterion is a CI result; nothing was run against a live target or a local real Postgres.
**Verification today** names what was run in this audit (RUN), read (READ), or reported from CI run 48448757247 as the findings state it (CI).

## 1. Requirements

| Req | Expected | Current evidence | Status | Gap | Verification today |
|---|---|---|---|---|---|
| DATA-001 | Decided retention periods enforced by purges | Audit 365 d / telemetry 90 d / idempotency purge tasks exist in `celery_app.py`; none for agent runs, Engineer runs, remote diffs, dead-letter outbox | GAP | ST-016 | `test_audit_retention.py` 9, `test_run_retention_now.py` 2 passed (RUN) for the existing purges only |
| DATA-002 | Purges and drain run in production | No worker/beat on Railway (DOC, 2026-12-03) | GAP (live: UNVERIFIABLE) | ST-002 | none |
| DATA-003 | Retention policy document | None under `docs/production/` | GAP | ST-019 | READ |
| DATA-004 | Erasure covers every owner-keyed table; schema-inventory test | ~25 explicit steps; feedback, idempotency, outbox missing; no inventory test | GAP | ST-003 | `test_erasure.py` 5, `test_cloud_erasure.py` 4 passed (RUN); Postgres erasure test covers knowledge only |
| DATA-005 | Feedback per D-3 | Feedback not erased (`admin_platform.py:460-466`) | GAP | ST-003 | READ |
| DATA-006 | Idempotency keys and outbox payloads erased at erasure | Left to purges that do not run | GAP | ST-003, ST-002 | READ |
| DATA-007 | Files-root directory erased | No erasure step references the files root | GAP | ST-022 | grep (READ) |
| DATA-008 | Export mirrors erasure | 7 sections; many classes missing | GAP | ST-008 | `test_export_api.py` 25 passed (RUN; covers existing sections) |
| DATA-009 | Accurate encryption wording | `export.py:288` says "end-to-end encrypted" | GAP | ST-008 | READ |
| DATA-010 | Legal-hold procedure | None (grep for hold: no match) | GAP | ST-020 | grep (READ) |
| DATA-011 | Plan quotas on files root, memories, Engineer workspaces, run history | Only knowledge `storage_bytes`, messages, seats | GAP | ST-021 | READ |
| DATA-012 | Caps on schedules/triggers; team billing | Entities do not exist | GAP | ST-023 | READ |
| DATA-013 | New entities migrated with lifecycle coverage | No tables | GAP | ST-023 | READ |
| DATA-014 | Team agent survives author erasure | No team ownership | GAP | ST-023 | READ |
| DATA-015 | Client wipe covers Desktop* tables | 13 tables wiped; Desktop* not | PARTIAL | ST-011 | READ (client not run) |
| FR-001 | Erasure guarantees kept (retryable, 409, revocation, honest `not_erased`) | Built and tested | PASS (local tests; Postgres per CI) | — | `test_erasure.py`, `test_account_delete_team_owner.py` passed (RUN); CI `postgres`, `legacy` green (CI) |
| FR-002 | Export rate-limited, owner-scoped | Built | PASS for existing sections | — | `test_export_api.py` (RUN); IDOR suite 86 passed (RUN) |
| FR-003 | Clear quota-exceeded messages | Only for existing quotas | PARTIAL | ST-021 | READ |
| FR-004 | Client disk-full handling | None found | GAP | ST-012 | grep (READ) |
| SEC-001 | R4 scope sealed with per-user keys | Memories, personal-OS fields, cloud sessions, synced `*_enc` sealed; R4 columns clear | GAP | ST-007 | `test_field_crypto.py` 37, `test_user_data_keys.py` 13 passed (RUN; existing scope) |
| SEC-002 | Global knowledge protection decided | Not addressed | GAP | ST-007 | READ |
| SEC-003 | Crypto-shred on erasure | Data keys cascade-deleted with `users` (`0019:32-33`) | PARTIAL (covers existing sealed columns; not the R4 ones) | ST-007 | `test_user_data_keys.py`, `test_data_key_endpoint.py` 7 passed (RUN) |
| SEC-004 | No duplicate ADR number; R4 ADR Accepted | Two 073 ADRs; field-encryption ADR Proposed | GAP | ST-014 | `ls docs/architecture` (RUN) |
| SEC-005 | Owner-scoped `DocumentStore.get` | Callers check; port does not | PARTIAL | ST-010 | IDOR suite 86 passed (RUN) |
| SEC-006 | Owner confirms clear text outside R4 | Not decided | GAP (decision) | ST-026 | READ |
| NFR-001 | Railway native backups enabled | Unknown | UNVERIFIABLE | ST-001 | none |
| NFR-002 | Offsite job running on Railway | "not yet created on Railway" (DOC) | GAP (live: UNVERIFIABLE) | ST-001 | CI `backup-scripts` green (CI); `test_backup_secret_scope.py` 4 passed (RUN) |
| NFR-003 | Committed Railway restore drill, RPO ≤ 24 h, RTO ≤ 4 h | None; last drill 2026-08-23 local/VPS | GAP | ST-001 | `test_restore_drill_report.py` 4 passed (RUN; renderer only) |
| NFR-004 | No backup older than 90 days | Defaults keep 6 monthly sets (`backup.sh:37-42`) | GAP | ST-018 | READ |
| NFR-005 | Privacy notice states 90 days | External pages, content not in repo | UNVERIFIABLE | ST-019 | none |
| NFR-006 | DR doc says RPO 24 h / RTO 4 h | Doc says RTO ≤ 1 h for Postgres (`:61`) | GAP | ST-024 | READ |
| NFR-007 | Files root and datasets persistent and backed up, or disabled | Not in backup set; Railway location unknown | GAP (live: UNVERIFIABLE) | ST-022, ST-017 | READ |
| NFR-008 | `lock_timeout` / `statement_timeout` in migrations | None in `env.py` | GAP | ST-005 | READ |
| NFR-009 | Snapshot before migrate on Railway | No backup call in `railway-predeploy.sh:72` | GAP | ST-005 | READ |
| NFR-010 | Every migration has downgrade and real-Postgres round trip | All but `0016` (documented); round trip in CI | PASS (local guard RUN; round trip per CI) | — | `test_migration_downgrade_guard.py` 27, `test_no_runtime_ddl.py` 5 passed (RUN); CI `postgres` green (CI) |
| NFR-011 | Single head, unique revision ids across fares merge | `main` single head `0050`; fares reuses `0050` | GAP (promotion only) | ST-004 | `alembic heads` (RUN); `git show origin/fares:…0050…` (RUN) |
| NFR-012 | Railway connection budget recorded and tested | Compose only | GAP (live: UNVERIFIABLE) | ST-006 | `test_postgres_connection_budget.py` 5 passed (RUN; compose only) |
| NFR-013 | Pool and DB-size alerts | None for Railway | GAP | ST-013 | READ |
| NFR-014 | Outbox atomic with business write, or documented | Separate connection | GAP | ST-009 | `test_event_outbox.py` passed (RUN; lease/dead-letter behaviour, not atomicity) |

**Totals:** PASS 3 (FR-001, FR-002, NFR-010) · PARTIAL 4 · GAP 30 · UNVERIFIABLE 2 (NFR-001, NFR-005), with several GAP rows also depending on live state.

## 2. Baseline mapping (2026-11-25 design-docs comparison, A1 to A19)

Rows from `docs/module-readiness/storage/design-docs-comparison/2026-11-25/00-executive-summary.md`, re-checked against `main` at `a4db16dd` where they still matter.

| Row | 2026-11-25 status | Status on `main` today | Now tracked as |
|---|---|---|---|
| A1 Object storage (S3) | Missing | Still missing (`v3.py:1385-1410`) | ST-015, WP-ST-19 |
| A2 Direct upload pipeline | Missing | Still missing | ST-015 |
| A3 `assets`, `message_assets` | Missing | Still missing (fares schema-only, unmerged) | ST-015 |
| A4 Projects/files/file_versions | Missing | Still missing; R14 adds a per-user files root, not versioned files | ST-015, ST-022 |
| A5 `sync_operations`, preserve both drafts | Different (LWW) | Unchanged: LWW on a bounded client clock, `FOR UPDATE` (`sync.py:561-566`) | Not a gap for personal-OS rows; revisit with A4 |
| A6 Two credentialed databases | Missing | Unchanged; one database. D-DB-1 recorded only on fares | Not tracked as a release gap |
| A7 Row-level security | Missing | Unchanged; D-OWN-1 (fares register) chose app-enforced ownership | ST-010 (residual) |
| A8 Claim/evidence model | Missing as modelled | Unchanged | Knowledge module scope |
| A9 Source snapshots | Partial | Unchanged | Knowledge module scope |
| A10 Unified retrieval order | Partial | Not re-checked | Knowledge module scope |
| A11 Response provenance | Partial | Not re-checked | Knowledge module scope |
| A12 Memory revisions, consent | Partial | Unchanged; R17 sets "until the user deletes"; R20 adds a quota | ST-021 |
| A13 Three vector collections | Missing/different | Unchanged (`owner_id` payload only) | Not tracked as a release gap |
| A14 Outbox event types | Partial | Outbox exists but is not drained in production | ST-002, ST-009 |
| A15 Reconciler / GC | Missing | Still nothing to reconcile | ST-015 |
| A16 Quotas | Partial | Unchanged; R20 widens the requirement | ST-021, ST-022 |
| A17 Restore tests | Partial | Still no live-target proof; D-6 makes it the release evidence | ST-001 |
| A18 IaC, staging | Missing | Unchanged | Not in Storage scope |
| A19 Devices table | Present in another form | Not re-checked | Not in Storage scope |

## 3. Tests to add (by work package)

| Test | Kind | Proves | WP |
|---|---|---|---|
| Schema-inventory erasure test | `tests/load` (real Postgres) plus unit twin | DATA-004 | WP-ST-03 |
| Seed-every-table erasure test | `tests/load` | DATA-004 to DATA-007 | WP-ST-03, 07 |
| Feedback de-identification test | unit + Postgres | DATA-005 | WP-ST-03 |
| Export-mirrors-erasure test | unit | DATA-008 | WP-ST-04 |
| "end-to-end" wording grep test | unit | DATA-009 | WP-ST-04 |
| Backup retention ≤ 90 days | unit over `backup.sh` defaults / env | NFR-004 | WP-ST-05 |
| Retention policy lists every purge | unit | DATA-003 | WP-ST-05 |
| Legal hold: purge skips, erasure refuses, audit written | unit + Postgres | DATA-010 | WP-ST-06 |
| Files-root erasure with a temp root | unit | DATA-007 | WP-ST-07 |
| Team agent survives author erasure | unit + Postgres | DATA-014 | WP-ST-08 |
| Migration `lock_timeout` pinned; blocked migration fails fast | unit + `tests/load` | NFR-008 | WP-ST-09 |
| Railway connection budget | unit | NFR-012 | WP-ST-10 |
| Raw-column envelope for R4 columns | `tests/load` | SEC-001 | WP-ST-11 |
| Purge boundary tests per class | unit + `tests/load` | DATA-001 | WP-ST-12 |
| Quota refusal per class (run history: oldest finished runs deleted, no refusal) | unit | DATA-011 | WP-ST-13 |
| Unique Alembic revision ids | unit | NFR-011 | WP-ST-14 |
| Client sign-out empties Desktop* tables | Flutter unit | DATA-015 | WP-ST-16 |

Evidence that only the owner can produce: the Railway restore drill report (NFR-003), the native-backup record (NFR-001), the live privacy notice (NFR-005), the worker/beat metrics and post-purge query (DATA-002).
