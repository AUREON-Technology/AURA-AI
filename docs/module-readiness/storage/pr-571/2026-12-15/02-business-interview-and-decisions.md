# Decisions and open items (Storage System, PR #571)

**Date:** 2026-12-15 · **Mode:** DISCOVER · Status legend: USER-CONFIRMED, RECOMMENDATION (mine, not yet approved), OPEN, DEFERRED.
Owner decisions are the ones taken in this run, by the repository owner, in chat. Earlier decisions are cited from the reports that recorded them.

## Decisions taken in this run

| ID | Question and answer | Status | Source | Affects |
|---|---|---|---|---|
| DEC-571-1 | What should "Delete account" do? **Erase for real.** The server erases the person's data (as `main` does), which matches the app's wording ("permanently erases ... cannot be undone"). PR #571's account-archive path (`archive_account`) is not what account deletion does. Team workspaces may still archive (see DEC-571-3). | USER-CONFIRMED | User, 2026-12-15 | PR-02, PR-03, PR-05, WP-571-02 |
| DEC-571-2 | What should the PR carry? **Keep all 34 tables** (migrations 0058 to 0062), although only `aura_archives` has application code. | USER-CONFIRMED (chosen over my recommendation "only tables with code") | User, 2026-12-15 | PR-07, PR-08, WP-571-05 |
| DEC-571-3 | How long does an archived team workspace live? **30 days, then purged.** | USER-CONFIRMED (chosen over my recommendation of 90 days) | User, 2026-12-15 | PR-06, WP-571-03 |

## What these decisions replace or conflict with

| Earlier decision | Effect |
|---|---|
| SD-1 (2026-12-06): hold schema-only tables back | **Superseded by DEC-571-2** for this PR. Record it as superseded in `fares-vs-main/2026-12-06/02-...`. |
| SD-3 (2026-12-06): hold archive-only deletion out of `main` until legal settles D-ARCH-3 | Accounts: **resolved by DEC-571-1** (no archive-only account deletion). Workspaces: **resolved by DEC-571-3** (archive for 30 days, then purge). Legal sign-off is no longer the gate for the retention period; it is still wanted for the approver and hold rules (OPEN-1, OPEN-2). |
| SD-6 (should archiving revoke data keys) | **Moot for accounts** (erasure destroys the keys, as on `main`). Open for workspace archives only if workspace data is encrypted under a key that the purge must also destroy: check in WP-571-03. |
| D-ARCH-1 in the PR's decision register ("Archive, never erase, deleted accounts and workspaces", status approved) | **Contradicted by DEC-571-1 and DEC-571-3.** Must be rewritten. |
| ADR-080 (accepted 2026-12-15 on `main`): "AURA will not add ... an `assets` table"; files and uploads are a non-goal | **Conflicts with DEC-571-2** for `aura_files`, `aura_file_versions`, `aura_assets`, `aura_message_assets`, `aura_upload_sessions` and `aura_archive_objects`. The owner chose this knowing the conflict was stated in the question. ADR-080 needs an amendment or a superseding ADR (WP-571-05). I did not re-ask. |
| D-OBJ-1 in the PR's register ("AWS S3 for object storage", approved) | Consistent with DEC-571-2, inconsistent with ADR-080. Same fix. |
| 2026-12-10 decisions D-3, R19, R21, R17 | **Consistent with DEC-571-1.** Erasure is real, erased data leaves backups within 90 days, the export mirrors erasure. |

## Open decisions

| ID | Open question | Blocks | My recommendation (not approved) |
|---|---|---|---|
| OPEN-1 | Who approves a restore of an archived team workspace within the 30 days (the PR has no approver role)? | Restore endpoint, not the purge | Platform SuperAdmin, with a reason recorded in `aura_archive_requests` |
| OPEN-2 | Who may place a hold that stops the purge (`aura_archive_holds`)? | The purge job | The legal-hold procedure of R18 (manual), operated by the same SuperAdmin role |
| OPEN-3 | Retention of billing records when a person is erased (invoices, payment attestations): erase, pseudonymise, or retain for tax? This is D-FIN-1, still unresolved. | Classification of `aura_billing_accounts`, `aura_invoices` and related tables in the erasure registry (PR-05) | Finance and legal answer first. Until then those tables stay empty (no code writes them) |
| OPEN-4 | Do the new `aura_billing_*`, `aura_devices` and `aura_sync_*` tables replace `main`'s live `aura_payments`, `aura_subscriptions`, `aura_push_devices`, `aura_remote_files` and `aura_sync_state`, or sit beside them? | A migration and cut-over plan (PR-07) | Write the mapping and the cut-over order before any code reads or writes the new tables |
| OPEN-5 | Withdrawn-memory exclusion (D-ARCH-2) is schema only. Is it in this release? | Nothing in this PR (no code sets the state) | Keep out of the release notes until retrieval and cache exclusion exist |

## Carried, unchanged by this run

SD-4 (a green `postgres` job **and** a dry run on production-shaped data before merge) still stands and is **not met**: no dry run exists. ST-001 (no restore drill) and ST-002 (no scheduler in production) from `../../full-audit/2026-12-10/` are not touched by the PR but constrain it (PR-06).
