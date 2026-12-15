# Storage module: production-readiness executive summary (DISCOVER)

**Date:** 2026-12-10 · **Base:** `main` at `a4db16dd` (worktree `Anas/module-readiness-tools-c2745a`) · **Mode:** DISCOVER (read-only; no application code, test, config or existing doc changed).
**Requested as:** `/module-readiness Tools Agents Storage UI/UX`, one fresh audit per module (decision D-1). This is the Storage report set.
**Decisions applied:** [`../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md`](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md) (owner decisions taken 2026-12-10).

## Verdict

**NO-SHIP.** One P0 is open: **ST-001, no proven backup of production data.** The repo's own status says the Railway backup service was "not yet created on Railway", and no restore drill has run against Railway data. The owner decided (D-6, D-7) that the release evidence is a committed restore drill that meets RPO 24 h / RTO 4 h. That report does not exist. Whether Railway-native volume backups are on today is **UNVERIFIABLE** from the repo; even if they are, the drill is still owed.

The P1 release blockers behind it: production runs no Celery worker or beat, so outbox, audit/telemetry purges and idempotency-key purges never run (ST-002); erasure does not reach feedback, idempotency responses or outbox payloads, and nothing tests erasure against the full table list (ST-003); backup retention defaults keep sets for about six months, which contradicts the 90-day promise (ST-018); no privacy-notice text or retention policy carries the 90-day statement (ST-019); no legal-hold procedure exists (ST-020); the per-user files root is outside erasure, export and backup (ST-022); the export says synced chat is "end-to-end encrypted", which is false (ST-008); schedules, triggers and team-owned agents (R9, R13a, decided for this release) have no storage design (ST-023). ST-004 blocks only the promotion of `fares`, not `main` as it stands.

## Scope

The Storage module as it exists on `main`: PostgreSQL (one database, Alembic head `0050`), Qdrant, Redis, local disk (`FileDatasetStore`), the tool files root, the Flutter client's Drift/SQLite store and secure storage; schema authority and migrations; v2 sync; idempotency; event outbox; field encryption and per-user data keys; account erasure and data export; backups and disaster recovery; retention purges; quotas. Also the `fares` branch, which holds unmerged storage work.

Out of scope: tool, agent and UI behaviour (separate reports in the same run), live infrastructure.

## What was run, and what was not

Evidence levels used in every file: **READ** (source read), **RUN** (command run in this audit), **CI** (a GitHub Actions log read, not re-run), **DOC** (the repo's own status docs, not re-verified live).

| Check | Result |
|---|---|
| `python -m alembic heads` | `0050 (head)`, single head (RUN) |
| 4 local pytest batches: architecture/storage adapters; erasure, export, retention, crypto, backup scripts; sync, outbox, idempotency, migrations; IDOR and team-owner deletion | **594 passed, 0 failed, 2 skipped** (the 2 skips need `AURA_TEST_POSTGRES_URL`) (RUN) |
| `git rev-list` main vs `origin/fares` | fares 18 ahead, 196 behind, merge-base `4b2ae4ea` (RUN) |
| Backend CI run 48448757247 on `a4db16dd` | The findings report it showed `postgres`, `legacy`, `test` x3, `coverage`, `docker-build`, `pip-audit`, `backup-scripts` all success. Cited only as that report states it; not re-run here (CI) |
| fares PR #451 CI job 146265020758 | load step 274 passed; legacy step `Ran 46 tests … FAILED (errors=2)`; merged into `fares` anyway (CI) |

**Not run:** any test against a real Postgres on this machine (no Docker/Postgres here; every `tests/load/*_postgres.py`), the legacy `unittest` tree, the client suite, the full backend suite. **Nothing was run against Railway, Qdrant Cloud, Redis or any live target.** Live state (backup service, native backups, outbox backlog, `max_connections`, DB size, Redis persistence) is UNVERIFIABLE; the status lines cited are dated 2026-12-03 and may be stale.

## Counts by severity (after applying today's decisions)

| Severity | Count | IDs |
|---|---|---|
| P0 | 1 | ST-001 |
| P1 | 9 | ST-002, ST-003, ST-004 (promotion path only), ST-008, ST-018, ST-019, ST-020, ST-022, ST-023 |
| P2 | 7 | ST-005, ST-006, ST-007, ST-009, ST-015, ST-016, ST-021 |
| P3 | 9 | ST-010, ST-011, ST-012, ST-013, ST-014, ST-017, ST-024, ST-025, ST-026 |

Total: **26 findings** (P0 1 · P1 9 · P2 7 · P3 9), plus 1 accepted risk (AR-ST-1, region loss, R19).

Changes from the findings baseline (P0 1 · P1 3 · P2 7 · P3 6): ST-008 raised P2 to P1 (false security claim in a user-facing response; R21 decided the fix). New: ST-018 to ST-026 (decided-but-unbuilt behaviour and documentation gaps).

## The `fares` branch vs `main`

- `origin/fares` @ `965c8ec2` is **not merged** (18 ahead, 196 behind). None of its migrations 0050 to 0055 is on `main`. The 2026-12-06 NO-SHIP findings F-01 to F-05 therefore **do not apply to main**: main still hard-deletes on erasure and has no `messages_conversation_fkey`.
- **Duplicate revision id "0050" (ST-004).** fares `0050_archive_organizations_identity` and main `0050_engineer_runs_created_index` both declare `revision = "0050"`, `down_revision = "0049"`. A production database stamped with main's `0050` would be treated as already past fares' `0050`, so the archive and FK rewrite would never run (inferred from Alembic's revision map; not executed). The fares chain must be renumbered after main's head before any merge.
- F-01 (P0 messages FK) is fixed on fares by `0055_messages_ensure_conversation` (#451), but #451 merged with `postgres`, `legacy` and `assurance-gate` red: two legacy erasure tests fail (`relation "aura_archives" does not exist`; `aura_user_data_keys_owner_id_fkey` blocks `DELETE FROM users`).
- SD-1 (ship fares split by readiness) still applies; nothing has landed under it. SD-3 holds archive-only deletion out of main until legal settles D-ARCH-3. SD-4 (green CI plus production-shaped dry run) is not met.

## Decisions that apply to Storage

From the 2026-12-10 interview: **D-3** (erasure keeps the bare feedback rating and timestamp, deletes text and owner link), **D-6** (Railway native backups and the encrypted offsite job; committed restore drill is release evidence), **D-7** (RPO 24 h / RTO 4 h at launch; 1 h RPO later), **R4** (accept the field-encryption ADR and widen it to knowledge documents and Engineer transcripts, per-user keys), **R9** and **R13a** (schedules/triggers and team-owned agents: new persisted entities), **R12** (agent runs 90 days), **R14** (per-user files root), **R17** (retention set), **R18** (manual legal-hold procedure), **R19** (backups 90 days, same region; region loss accepted; privacy notice must say erased data leaves backups within 90 days), **R20** (plan quotas on files root, memories, Engineer workspaces, run history), **R21** (export mirrors erasure; fix the "end-to-end encrypted" claim).

Still open: D-ARCH-3 (legal), SD-6, D-ID-1, D-FIN-1; the fares register's D-ENG-1 should be reconciled with R17 (Engineer runs 90 days). Two ADRs share number 073 (ST-014); in these reports "ADR-073 (field encryption)" means `docs/architecture/073-field-encryption-for-shared-conversations-and-feedback.md`.

## Top release blockers (owner steps marked)

1. **ST-001** (owner): enable Railway native backups; create the Railway backup service and offsite bucket; run the restore drill; commit `docs/reports/RAILWAY_RESTORE_DRILL_<date>.md` showing RPO ≤ 24 h, RTO ≤ 4 h.
2. **ST-002** (owner deploy step plus verification): deploy one Celery worker with beat on Railway; show the outbox drains.
3. **ST-003 / ST-022**: erasure covers feedback (per D-3), idempotency keys, outbox payloads and the per-user files root; schema-inventory test.
4. **ST-018 / ST-019**: backup retention set to 90 days everywhere; privacy notice and retention policy state it.
5. **ST-020**: legal-hold procedure written and usable before purges start running.
6. **ST-008**: remove the false "end-to-end encrypted" text from the export.

## Files in this set

- `01-as-is-system-map.md`: stores, tables by domain, tenancy, encryption boundary, sync, erasure/export, outbox, backups, client storage.
- `03-requirements-and-acceptance-criteria.md`: DATA-, SEC-, NFR-, FR- requirements with retention table.
- `04-gap-and-risk-register.md`: ST-001 to ST-026 and the accepted risk.
- `05-implementation-plan.md`: WP-ST-01 onwards, grouped by release blockers, before GA, after launch.
- `06-requirement-traceability-and-test-matrix.md`: requirement to evidence to status, plus the A1 to A19 baseline.

`07-production-readiness-report.md` is intentionally not part of this set.

## Update after this report was written (2026-12-10)

No storage question was left open by this report. Later follow-ups F-1..F-10 in [the decision log](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md) do not change storage requirements, except that unhiding Tasks (F-8) means task rows linked to projects must stay covered by erasure, export (R21) and quotas (R20). Verdict unchanged: NO-SHIP.
