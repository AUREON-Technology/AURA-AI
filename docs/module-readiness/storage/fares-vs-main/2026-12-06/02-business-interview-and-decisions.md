# Decisions and open items (Storage System, `fares` vs `main`)

Status legend: USER-CONFIRMED, RECOMMENDATION (mine, not yet approved), OPEN, DEFERRED.

| ID | Question / decision | Status | Source | Affects |
|---|---|---|---|---|
| SD-1 | Ship `fares` migrations ahead of the code that uses them? **Split by readiness**: ship only what has code and tests after the messages FK is fixed; hold schema-only file/asset/claim/sync tables until their code lands. | USER-CONFIRMED | User, 2026-12-06 (this run) | WP-3, WP-6, migration numbering |
| SD-2 | #447 stays on the `fares` base; do not promote to `main`. | USER-CONFIRMED | User, earlier in session (PR review) | promotion path |
| SD-3 | Hold archive-only deletion out of `main` until legal sign-off (D-ARCH-3). | USER-CONFIRMED | User, earlier in session | WP-4; blocks promotion of 0050 |
| SD-4 | Require a green CI `postgres` job plus a dry run on production-shaped data before merge. | USER-CONFIRMED | User, earlier in session | WP-5 |
| SD-5 | How to fix `messages_conversation_fkey`: make the parent `conversations` row appear when a message is written (BEFORE INSERT trigger that upserts the parent, or the same upsert in the write paths), keeping the FK. Rationale: old gateways keep working during a rolling deploy, the integrity benefit is kept. | RECOMMENDATION | me | WP-1 |
| SD-6 | Whether archiving a user should also revoke the user's data keys (crypto-shredding today happens on row delete; archive keeps keys, so archived data stays decryptable). | OPEN (raise in the legal review) | me, from legacy test `test_erasing_the_user_row_destroys_their_keys` | WP-2, WP-4 |
| D-ARCH-3 | Archive durations, restore permissions, holds, permanent erasure | DEFERRED (legal) | decision register, PR #447 | blocks promotion of 0050 |
| D-ID-1 | Same login after deletion (currently refused, 403 `account_deleted`) | DEFERRED | decision register | UX/support |
| D-ENG-1, D-FIN-1 | Engineer-run retention; invoice numbering and tax fields | DEFERRED, not release-blocking for the slice in SD-1 | decision register | later slices |
| D-DR-1 | RPO/RTO targets (24h/4h recorded, never verified) | OPEN: needs a restore drill | decision register | WP-5 |

Carried from the 2026-11-25 baseline, now answered by the register: the PDFs' IDE-storage scope is in the roadmap (D-OBJ-1 "AWS S3 for object storage", approved); one PostgreSQL database with a restricted knowledge role (D-DB-1, approved, supersedes the two-database ask A6); application-enforced ownership plus ordinary foreign keys instead of per-user RLS (D-OWN-1, approved, supersedes A7).
