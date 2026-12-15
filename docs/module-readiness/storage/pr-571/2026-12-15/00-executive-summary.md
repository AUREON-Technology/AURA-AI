# Storage System in PR #571: production-readiness executive summary (DISCOVER)

**Date:** 2026-12-15 · **Mode:** DISCOVER (read-only for application code; this folder is the only thing written).
**PR:** [AUREON-Technology/AURA-AI#571](https://github.com/AUREON-Technology/AURA-AI/pull/571) "fares: unified schema, billing/devices/knowledge migrations, archive-not-erase", head `79165a32`, 66 files, +42,033 / −170, open, not draft, `mergeable: CONFLICTING`.
**Compared with:** `origin/main` `8e6f02f8` (includes #573, the storage fixes KAN-226..234, merged the same day).
**Earlier reports in this series:** `../../full-audit/2026-12-10/` (`main`), `../../fares-vs-main/2026-12-06/` (the first `fares` promotion).

## Verdict: NO-SHIP (do not merge PR #571 as it stands)

Two P0s and four P1s are open. The PR is a rebuild of the `fares` branch on `main`'s tree, made before #573 landed.

| Sev | Finding |
|---|---|
| **P0** PR-01 | **Migration `0058` exists twice** once merged: `main`'s `0058_sync_state` and the PR's `0058_archive_organizations_identity`, both after `0057`. `main` auto-deploys to Railway with no gate. |
| **P0** PR-02 | **Account deletion keeps all data and the app says it erases it.** `archive_account` replaces `erase_account` on `POST /api/v3/account/delete`, answers `forgotten: true`, and the dialog reads "permanently erases ... cannot be undone". |
| P1 PR-03 | The PR turns 14 `users` foreign keys from `CASCADE` to `RESTRICT`, which breaks `main`'s real erasure. |
| P1 PR-04 | Conflicts with `main` (`postgres_sharing.py`, `ports/tenancy.py`); the PR predates KAN-227, 229, 230. |
| P1 PR-05 | Nine new owner-keyed tables fail `main`'s erasure-registry and export-coverage tests (RUN, in a scratch overlay). |
| P1 PR-06 | The agreed 30-day team archive is not built, and production has no scheduler to run a purge. |

Plus P2 PR-07..09 (unused and duplicate tables, ADR-080 conflict, documents that state the rejected rule) and P3 PR-10..12. Full list: [`04-gap-and-risk-register.md`](04-gap-and-risk-register.md).

## What the PR actually delivers (READ)

- **Built and tested (CI):** workspace archive in place of delete for teams (`delete_team` keeps `main`'s billing warning and notifications); sharing that revokes on unshare, reuses the row on re-share, and expires after 30 days (new shares only; existing rows never expire); the parent `conversations` row made to exist before a message (migration `0063`, fixes the old F-01); a service-principal idempotency proof; a knowledge-writer grant function.
- **Schema only:** 33 of 34 new tables (organizations, billing ledger, devices, files, file versions, assets, uploads, sync operations and watermarks, claims, knowledge versions, jobs, training datasets, learning events). Only `aura_archives` is referenced by application code.
- **Documents:** a unified-schema dictionary, ERDs, catalogs, decision register and a PDF, regenerated from a migrated database; one new CLAUDE.md paragraph.

## Decisions taken in this run (owner, in chat)

| ID | Decision |
|---|---|
| DEC-571-1 | Account deletion **erases for real** (not archive). Matches the app's wording and the 2026-12-10 decisions D-3, R19, R21. |
| DEC-571-2 | **Keep all 34 tables** in this PR. Supersedes SD-1; conflicts with ADR-080, which now needs an amendment. |
| DEC-571-3 | A deleted team workspace is archived for **30 days, then purged**. |

Open: OPEN-1 restore approver, OPEN-2 hold authority, OPEN-3 billing-record retention (D-FIN-1), OPEN-4 how the new billing, device and sync tables relate to `main`'s live ones, OPEN-5 withdrawn-memory exclusion. See [`02-business-interview-and-decisions.md`](02-business-interview-and-decisions.md).

## What was run, and what was not

| Check | Result | Level |
|---|---|---|
| `gh pr view 571` and check-runs for head `79165a32` | 17 checks SUCCESS, 1 SKIPPED (manual agent evaluation), all on the old base `64bdaed9` | CI |
| `git merge-tree --write-tree origin/main pr571` | conflicts in `postgres_sharing.py` and `ports/tenancy.py` | RUN |
| Alembic revision-graph simulation (both trees merged by file name) | duplicate id `0058`; PR alone one head `0063`; `main` alone one head `0058` | RUN (static parse, not Alembic itself) |
| `git grep` of the 34 new table names in application code | 1 of 34 referenced | RUN |
| `main`'s `test_owner_tables_registry.py` and `test_export_covers_owner_tables.py` with the PR's migrations copied in | both FAILED naming 9 tables | RUN, in a scratch copy, interpreter Python 3.14 with lock drift (not the locked 3.11) |

**Not run:** any test against a real Postgres (no database started on this machine, so every `tests/load/*_postgres.py` and the migration round trip were not run); the default and legacy suites on the PR or on a merged tree; the Flutter client suite; any live target. A true merge was not attempted (it would have been implementation). Production state is UNVERIFIABLE from the repo; the status text for #573's fixes says "BUILT, TESTED locally, not CI-run, not deployed".

## Next steps

See [`05-implementation-plan.md`](05-implementation-plan.md): rebase and renumber to `0059..0064` (WP-571-01), make account delete erase (WP-571-02), build the 30-day archive purge with a scheduler (WP-571-03, -07), classify the nine tables (WP-571-04), then reconcile ADR-080 and the documents (WP-571-05, -06). SD-4 (a dry run on production-shaped data) is still not met.

## Files in this set

`00` this summary · `02` decisions · `04` gap and risk register · `05` implementation plan (includes the requirements and acceptance criteria). Not written: the as-is map, a separate requirements file, the traceability matrix and the production-readiness report (phases not run to completion; no `07` because nothing can be called ready).
