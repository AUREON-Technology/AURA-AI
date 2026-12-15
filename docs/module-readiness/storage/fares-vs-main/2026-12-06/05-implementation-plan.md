# Implementation plan (PLAN, not approved for IMPLEMENT)

Follows decision SD-1: **split by readiness**. File lists are estimates until verified during implementation. Nothing below has been started.

## Release blockers (must finish before any slice reaches `main`)

| WP | Scope | Fixes | Notes / acceptance |
|---|---|---|---|
| WP-1 | Make the messages FK safe. Recommended (SD-5): a `BEFORE INSERT` trigger on `messages` that upserts the parent `conversations` row (`id`, `conversation_key`, `user_id`) so old gateways keep working during a rolling deploy; keep the FK. Alternative: the same upsert in the chat and sync write paths. | F-01 | Accept: the 37 failing tests in `test_chats_postgres.py`, `test_messages_postgres.py`, `test_sync_postgres.py` pass; add a test that a message for a never-seen conversation succeeds on push; a message pushed before its conversation does not fail; downgrade restores the parent schema exactly. |
| WP-2 | Fix the two legacy tests: build the erasure test's schema through Alembic and the archive path; decide SD-6 (does archive revoke the user's data keys) and update or replace the crypto-shred test accordingly. | F-02 | Accept: `TESTING=True python -m unittest discover -p "test_*.py"` green. |
| WP-4 | Legal gate: obtain sign-off on D-ARCH-3 (and decide D-ID-1) or keep the old erase path behind a setting until then. | F-03 | Blocks promotion of the archive slice (it flips CASCADE to RESTRICT). |
| WP-5 | Evidence: `alembic upgrade head` on a production-shaped copy with lock timing; one restore drill to verify RPO/RTO; CI `postgres`, three shards, `legacy`, `coverage`, `docker-build` all green on the exact head to be promoted. | F-04, F-09, F-11 | Accept: a committed report with timings and counts. |

## Required before general availability

| WP | Scope | Notes |
|---|---|---|
| WP-3 | **Slice the migrations.** Slice A (candidate, per SD-1): archive plus sharing (0050's archive/identity pieces and sharing columns), the FK fix from WP-1, and the knowledge-role grant function if the owner wants it live. Hold 0051 (billing), 0052's device/file/sync tables, 0053's claim/snapshot tables, 0054 (learning), plus the organizations and memory-consent columns of 0050 that have no code. | Re-chain revision ids so the held migrations rebase on the shipped head; keep downgrades exact; update `docs/architecture/unified-schema/` counts and the decision register to say which slice is live. Estimated: Alembic versions, `docs/architecture/unified-schema/*`, `test_unified_schema_postgres.py`. |

## After launch (each its own PR, each ships with its code and tests)

WP-6 groups, in dependency order: object-storage adapter (S3 adapter, presign, bucket tagging and deny policy, D-OBJ-1) -> upload flow with `aura_upload_sessions` and size/hash checks -> `aura_files`/`aura_file_versions` with prune and tombstone jobs and a reconciler for staged-never-committed uploads -> assets and message assets -> sync operations with preserve-both-drafts -> claim/evidence pipeline and retrieval-order tests -> withdrawn-memory exclusion (D-ARCH-2) -> knowledge-writer pool configuration -> billing ledger and the atomic payment+invoice path.

## Verification plan

1. WP-1 tests first (red, then green) on a real Postgres, using `migrated_database()` per `tests/postgres_migrations.py`.
2. Full locked-env run: `pytest tests` (3 shards), `pytest tests/load/*_postgres.py -m load`, legacy `unittest`, `tests/architecture`.
3. Rolling-deploy check: old gateway code against the new schema (messages insert, sync push) must still work.
4. Production-copy dry run and restore drill (WP-5).

Dependencies: WP-1 -> WP-3 -> WP-5; WP-2 independent; WP-4 independent and blocking for the archive slice only.
