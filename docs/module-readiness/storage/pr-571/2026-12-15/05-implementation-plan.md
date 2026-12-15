# Implementation plan (Storage System, PR #571)

**Date:** 2026-12-15 · **Status:** plan only. No application code was changed by this audit; nothing here is approved for implementation yet.
Layers and files are estimates from reading, to be confirmed while implementing. Backend commands: `cd aura_backend`, `pytest`, `pytest tests/architecture -q`, `alembic upgrade head` on a throwaway Postgres 16, `pytest tests/load -m load` (needs Postgres), `TESTING=True python -m unittest discover -p "test_*.py"` (legacy tree).

## Requirements these packages must satisfy (acceptance criteria)

| ID | Requirement (MUST) | Source | Acceptance criterion |
|---|---|---|---|
| DATA-571-01 | Account deletion MUST erase the person's data through the erasure path, and MUST answer `forgotten: true` only when every store was erased. | DEC-571-1; app wording | On a real Postgres, after `POST /api/v3/account/delete` the person's rows in every table of `owner_tables.py` are gone, their data keys are destroyed, and the same login can sign up again as a new account. |
| DATA-571-02 | Deleting a team workspace MUST archive it, set `delete_after = archived_at + 30 days`, and make it unreadable by every normal path (read, sync, retrieval, cache). | DEC-571-3 | A deleted team's chats, memories and documents are not returned to any member or retrieval call; the manifest row shows a `delete_after` 30 days out. |
| DATA-571-03 | A purge job MUST erase an archived workspace's data once `delete_after` passes, unless a hold exists. | DEC-571-3, OPEN-2 | With the clock advanced past 30 days, the workspace's rows and data keys are gone, `aura_archives.state = 'erased'`; with a hold, nothing is erased. |
| DATA-571-04 | Migrations MUST form one chain after `main`'s `0058`, with a working `downgrade()` that restores the parent's schema. | CLAUDE.md; PR-01 | `alembic heads` prints one head; the load-suite round trip (`test_migration_roundtrip_postgres.py`) passes. |
| DATA-571-05 | Every new table with an owner or user column MUST have an erase decision and an export decision. | KAN-227, KAN-229 | `tests/architecture/test_owner_tables_registry.py` and `test_export_covers_owner_tables.py` pass. |
| SEC-571-01 | An archived workspace or account MUST NOT resolve for any request. | PR (kept) | The PR's existing archive tests pass on the rebased tree. |
| UX-571-01 | The app's delete-account and delete-team text MUST say what the server does (erase now; team recoverable for 30 days). | PR-02 | Strings reviewed against the behaviour; team-delete dialog mentions the 30 days. |
| NFR-571-01 | The purge job MUST run in production (a scheduler exists). | ST-002 | `/metrics` shows the purge job's last-run gauge advancing on Railway. |

## Work packages

### 1. Release blockers (P0 and P1)

| WP | Scope | Findings | Depends on | Verification |
|---|---|---|---|---|
| WP-571-01 | Rebase on current `main`. Renumber the PR's migrations `0058..0063` to `0059..0064`, update every `down_revision`, the migration-name references in tests and docs, and `alembic heads`. Resolve the conflicts in `adapters/postgres_sharing.py` and `ports/tenancy.py` and re-check `delete_team` against `main`'s KAN-227 changes. | PR-01, PR-04 | none | One alembic head; `alembic upgrade head` on an empty Postgres 16; full default suite, legacy suite, `postgres` CI job. |
| WP-571-02 | Make account deletion erase: point `api/account.py` and the operator `forget` route back to `erase_account`; remove `archive_account` and the account scope from the PR; keep the `users` foreign keys cascading and flip only the workspace foreign keys the archive needs; drop the `users.status/archived_at/archive_id` columns if nothing else uses them (decide while implementing). | PR-02, PR-03, PR-11 | WP-571-01 | New real-Postgres test: delete an account that owns data in every registry table, assert it is gone and the keys are destroyed; the PR's rewritten legacy erasure tests (`test_erasure_integration.py`, `test_personal_os_sync_integration.py`) restored to erasure semantics. |
| WP-571-03 | Team archive lifecycle: set `recover_until` and `delete_after` (30 days) in `archive_workspace`; add the purge job (erase workspace data and keys, mark `erased`, honour holds); add the restore request flow with an approver (OPEN-1). | PR-06 | WP-571-01; scheduler (ST-002) | Frozen-clock tests (the `clock` fixture) for the 29-day, 30-day and held cases; real-Postgres test of the purge. |
| WP-571-04 | Classify the nine tables in `owner_tables.py`, add export sections or written exclusions, add erase steps to `_erase_core` where a table can hold data. Billing tables wait for OPEN-3 and stay explicitly "empty, no code writes them". | PR-05 | WP-571-01, OPEN-3 | The two architecture tests pass; the opt-in `tests/load/test_owner_tables_postgres.py` passes. |
| WP-571-07 | Scheduler on Railway (a Celery worker with beat, or an equivalent) so the purge job and the other beat jobs run. This is ST-002, an owner deploy step. | PR-06 | owner | Purge job's last-run gauge advances in production; outbox drains. |

### 2. Required before general availability

| WP | Scope | Findings | Verification |
|---|---|---|---|
| WP-571-05 | Reconcile the unified schema with `main`: amend or supersede ADR-080 for the files, assets and upload tables (offer an ADR, the owner confirms); write the mapping and cut-over order for the billing, devices and sync tables against `aura_payments`, `aura_subscriptions`, `aura_push_devices`, `aura_remote_files` and `aura_sync_state` (OPEN-4). | PR-07, PR-08 | The ADR and mapping are merged; no code touches the new tables before they exist. |
| WP-571-06 | Documents: rewrite the CLAUDE.md paragraph, `decision-register.json` D-ARCH-1 and D-ARCH-3, the unified-schema README; regenerate the catalog, dictionary, ERDs and PDF from a migrated database after WP-571-01; update the PR body (CI results, base). | PR-09, PR-10 | `scripts/schema_docs.py` output committed; PDF stamped with the final head SHA. |
| WP-571-08 | SD-4: a dry run of `alembic upgrade head` on a production-shaped copy (22 foreign keys rewritten, locks measured). | SD-4 | A dated report under `docs/reports/`. |
| WP-571-09 | Client wording check for delete-account and delete-team (UX-571-01). | PR-02 | `flutter analyze` and `flutter test` with counts quoted. |

### 3. After launch

Withdrawn-memory exclusion in retrieval and caches (PR-12); wiring code to the new billing, devices, files and sync tables one at a time (each with its own erase and export rows); the ST-001 restore drill continues on its own track.

## Order

WP-571-01 first (everything depends on it). WP-571-02 and WP-571-04 can follow in parallel only if they stay out of each other's files (`api/account.py`, `admin_platform.py` against `owner_tables.py`, the export module). WP-571-03 needs the scheduler, WP-571-07, before it can be called done. WP-571-05, -06, -08 and -09 close the PR.
