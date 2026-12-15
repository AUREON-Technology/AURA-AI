# Traceability: baseline requirements A1-A19 -> `main` vs `fares`

Status: PASS, GAP, PARTIAL, UNVERIFIABLE. "Schema-only" means a table or constraint exists and no application code uses it. Baseline text: `design-docs-comparison/2026-11-25`.

| Req | Requirement (short) | `main` | `fares` | Status on `fares` | Evidence |
|---|---|---|---|---|---|
| A1 | S3-compatible object storage, private buckets, opaque keys | none | `aura_assets`, `aura_files`, `aura_file_versions` tables; D-OBJ-1 approved; no adapter | GAP | no boto3/presign code; register "Schema only" |
| A2 | Secure direct upload (prepare, presign, verify, commit) | text upload only | `aura_upload_sessions` table only | GAP | table has 0 code refs |
| A3 | assets / message_assets | none | tables only | GAP | 0 code refs |
| A4 | projects / files / immutable file_versions | none | `aura_code_projects`, `aura_files`, `aura_file_versions` (immutable trigger), no code | GAP | 0 code refs; trigger in 0052 |
| A5 | sync_operations, base_revision, preserve both drafts | LWW by client timestamp | `aura_sync_operations`, `aura_sync_watermarks` (monotonic trigger), no code | GAP | 0 code refs. **Existing message sync regresses (F-01)** |
| A6 | Private vs knowledge isolation | one DB, app-level | one DB, restricted knowledge role via grant function, RESTRICTIVE RLS policies (D-DB-1) | PARTIAL | 0053; `test_unified_schema_postgres.py` passes in CI; role not created, pool not wired (F-07) |
| A7 | Row-level security | none | RLS on the 3 mixed tables, permissive for existing roles | PARTIAL | 0053; per-user RLS not adopted (D-OWN-1) |
| A8 | Claim/evidence model | none | `aura_claims`, `aura_claim_evidence` (public-only trigger), `aura_knowledge_versions`, `aura_review_events`, jobs; no code | GAP | 0 code refs |
| A9 | source_snapshots | partial | `aura_source_snapshots` table; no code | GAP | 0 code refs |
| A10 | Retrieval order private -> global -> live web | partial | unchanged; retrieval-order tests not built | GAP | PR body "NOT built" |
| A11 | Response provenance metadata | partial, unverified | unchanged | UNVERIFIABLE | not traced |
| A12 | Dynamic memory with consent_state and revisions | partial | `aura_memories.item_id/revision/consent_state/archived_at` columns and constraints; no code reads `consent_state` | PARTIAL (schema-only) | F-06 |
| A13 | Three vector collections, code-aware search | different | unchanged | GAP | not in diff |
| A14 | Outbox events for files/claims/commands | partial | `aura_change_events`, audit archive links (0054); new event types not emitted | GAP | no producer |
| A15 | Reconciler / GC for uploads and orphans | none | prune/tombstone jobs not built | GAP | decision D-DEF-1 text |
| A16 | Quotas (GB, uploads, etc.) | partial | sharing capacity check added (atomic, advisory lock in Postgres) | PARTIAL | sharing contract tests; other quotas unchanged |
| A17 | Restore drill, RPO/RTO | sandbox drill only | none run (D-DR-1) | UNVERIFIABLE | PR body |
| A18 | IaC, dev/staging/prod split | none | unchanged | GAP | out of scope of the diff |
| A19 | Registered devices table | other form | `aura_devices` table; no code | GAP (schema-only) | 0 code refs |

## Built-and-verified items beyond the baseline

| Capability | Evidence | Result |
|---|---|---|
| Workspace/account archive; archived login refused (403 `account_deleted`) | `tests/load/test_account_archive_postgres.py`, `test_account_self_deletion.py` | passes locally per author; its Postgres load file is not among the 37 CI failures |
| Sharing (unshare revokes, re-share reuses row, atomic capacity) | `test_shared_conversations_contract.py`, `test_sharing_service.py`, load contract tests | passes in the 3 CI shards |
| X-24 service-principal idempotency | `tests/load/test_idempotency_service_principal_postgres.py` | passes |
| Migration round-trip and data guards | `test_migration_data_guards_postgres.py`, `test_unified_schema_postgres.py` | in CI `postgres` job, not among failures |

## CI facts used (#447 head `a9e24080`)

Passed: test shards 0, 1, 2; actionlint; pip-audit; backup-scripts; secret-scan; tracked-artifacts; api-security and console assurance; evaluation gate. Failed: `legacy` (2 tests), `postgres` (37 tests). Not finished when read: `coverage`, `docker-build`, stack assurance. No CI on `fares` head `5705cb01`.
