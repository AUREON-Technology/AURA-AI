# Storage System: `fares` vs `main`, and production readiness (DISCOVER + VERIFY of existing evidence)

**Date:** 2026-12-06 · **Mode:** DISCOVER (read-only for application code; this folder is the only thing written)
**Compared:** `origin/fares` @ `5705cb01` (includes #447 @ `a9e24080`) against `origin/main` @ `896b7302`
(merge-base `4b2ae4ea`; `fares` is 16 commits ahead, 27 behind; merge is clean; Alembic is single-headed 0054 vs 0049).
**Requirements baseline:** `docs/module-readiness/storage/design-docs-comparison/2026-11-25/00-executive-summary.md` (A1-A19,
from the two design PDFs). Decision register: `docs/architecture/unified-schema/decision-register.json` on `fares`.

## Verdict: NO-SHIP (promoting `fares` to `main`; and the storage system as a production capability)

`main` is not affected: #447 merged into `fares`, not `main`. Nothing here was verified on a live target.

| Class | Finding |
|---|---|
| **P0 regression** | Migration 0052 adds `messages_conversation_fkey` (RESTRICT). No trigger or app code creates the parent `conversations` row before a message is inserted. #447's CI `postgres` job failed **37 real-database tests** (chats, messages, sync). It passed on #446, so #447 caused it. |
| **P1** | 2 legacy-tree tests fail on #447 (erasure test builds its schema without `aura_archives`; the crypto-shred test relies on the cascade that became RESTRICT). |
| **P1** | Account/workspace deletion becomes archive-only (kept indefinitely). Legal decision D-ARCH-3 is unresolved; the user already put the PR on hold for it. |
| **P1** | No dry run of `alembic upgrade head` on a production-shaped copy (22 foreign keys rewritten); no restore drill, so RPO 24h / RTO 4h are unverified. |
| **P1** | 33 of the 34 new tables have no application code. The storage capability the PDFs centre on (object storage, uploads, file versions, assets, claims, sync operations) is schema only. |

## What `fares` delivers (evidence-backed)

- **Built and tested:** archive of workspaces and accounts; sharing (revoke, re-share with new 30-day expiry, atomic capacity check); X-24 service-principal idempotency proof; knowledge-writer role grant function with RLS (role is created by the platform owner, never in a migration). The 0053/role and archive Postgres tests pass in CI (the failures are confined to `test_chats_postgres.py`, `test_messages_postgres.py`, `test_sync_postgres.py`).
- **Schema only (no code):** 33 tables across billing, devices, code projects, files, file versions, assets, upload sessions, sync operations/watermarks, source snapshots, claims, claim evidence, knowledge versions, review events, ingestion/refresh/analysis jobs, change events, training datasets, learning events, organizations, archive holds/requests/objects.
- **Not built (author's own list, confirmed):** withdrawn-memory exclusion in retrieval and caches; S3 adapter, bucket tagging, deny policy; file-version prune and tombstone jobs; retrieval-order tests; knowledge-writer pool configuration; atomic payment+invoice path; ADR-073 sealing; Engineer-run retention.

## Decision recorded (this run)

**SD-1 (user, 2026-12-06): split by readiness.** Ship only what has code and tests, after fixing the messages FK; hold the schema-only file, asset, claim and sync tables until their code lands. See `02-business-interview-and-decisions.md`.

## Evidence level and what was NOT verified

- Verified from: git diffs/refs, migration source, code greps, and the actual CI logs of #447 (`postgres` job 146240547258, `legacy` job 146240547240) and #446.
- Not verified: any live or staging target; the production database; lock timings; the full backend suite on the merged `fares`+`main` tree; #447's `coverage` and `docker-build` jobs (still queued when read); no CI ran on `fares` head `5705cb01`.
- The root-cause trace for the 37 failures was read in full for the first chats failure (FK violation, 32 test-side tracebacks plus 205 server-side errors) and inferred for the sync `KeyError`s (rows missing after push).

## Files in this folder

`00` this summary · `02` decisions · `04` gap and risk register · `05` implementation plan · `06` requirement traceability (A1-A19). Not written (phase not run): as-is map, requirements document, production-readiness report.
