# Implementation status

As of 2026-12-10, after WP-01 to WP-10 were opened as pull requests. This file does not rewrite the discovery documents (`00` to `06`), which record what was found. It records what has changed since, and what is still not proven.

Status words used here:

- **MERGED** the change is on `main` and CI on the pull request head was green.
- **OPEN** a pull request exists and is not merged.
- **DEFERRED** nothing was built, on purpose, with the reason.
- **NOT PROVEN** there is no evidence of the kind the requirement names (a locked-environment run, a real-infrastructure run, a run on a real device, a live target). "Merged" and "tested" are not "proven" (CLAUDE.md).

No requirement is marked PASS here either. `06` keeps its own vocabulary and was not edited.

## Gaps

| Gap | Work package | Pull request | Status | What is still not proven |
|---|---|---|---|---|
| G-01 stop-all skips the task queue | WP-01 | #494 | MERGED | Two-worker run against real Redis for the stop path. Not run on a live target. |
| G-02 background children can write | WP-03 | #496 | MERGED | The BR-001 matrix is unit-tested. No real-model run. The flag is off, so nothing runs it in production. |
| G-03 an accepted task can be lost | WP-02, WP-08 | #495, #505 | MERGED (partly) | The store now raises instead of dropping, and a real-Redis test shows both the loss under `allkeys-lru` and the refusal under `noeviction`. **The Redis eviction policy itself is unchanged** (VPS compose `allkeys-lru`; Railway's setting is unknown). That is the owner's decision. |
| G-04 no task UI on Windows and Linux | WP-04 | #503 | MERGED | **Never run on a real Windows or Linux desktop.** Under decision D-03 that run is a release blocker. CI covers analyze, tests and the Windows build only. |
| G-05 approval push has no `task_id` | WP-06 | #500 | MERGED | No push was ever sent to a device. `task_finished` for personas other than the Engineer is still not sent (decision open). |
| G-06 no audit records for task actions | WP-05 | #499 | MERGED | Unit tests only. |
| G-07 cancel does not revoke the held approval | WP-05 | #499 | MERGED | Covers a held approval of a queue task. A confirmation held by an interactive turn is still answerable after stop-all, by design (see ADR-041). |
| G-08 queued to running is not a compare-and-set | WP-05, WP-08 | #499, #505 | MERGED | Real-Redis test with two workers shows one run for a queued task. Not covered for background delegation. |
| G-09 a stuck idempotency claim | WP-02 | #495 | MERGED | The claim is now a 120 s lease. Unit tests only. |
| G-10 team membership not re-checked at run time | not this plan | #497 | MERGED (by others) | Found already done on `main` while doing WP-07. |
| G-11 task content is plaintext in Redis | none | none | DEFERRED | Waiting for OD-03 (encrypt at rest or not). |
| G-12 quick-add skips the consent check | WP-06 | #500 | MERGED | Widget tests only. |
| G-13 list has no polling or cutoff notice | WP-06 | #500 | MERGED | The 20-task limit remains; the page now says when the list is cut off. The backend still has no cursor. |
| G-14 held-call card ignores risk flags and diff | WP-06 | #500 | MERGED | The diff only renders for the tools whose summary draws one (commit-files). |
| G-15 handoff tools lack the personal-data tag | WP-07 | #504 | MERGED | Only `list_handoffs` was tagged. `get_handoff` stays untagged, like `get_agent_task` (decision open). |
| G-16 index updates can be lost across workers | none | none | DEFERRED | Post-launch, no change planned yet. |
| G-17 no metrics, no parent link | WP-09 | #507 | MERGED | No alert or dashboard uses the counter yet. The stored run link is not shown in any API or tool output. |
| G-18 900 s deadline below the Engineer loop | WP-09 | #507 | MERGED | The default is now 1080 s and settings refuse a shorter one when the flag is on. This refuses at boot where the queue's equivalent check only warns. |
| G-19 cancel UI always says "stopped" | WP-06 | #500 | MERGED (partly) | Cancel says "stopping" or "already finished", and the four action errors are localized. Other hard-coded English strings and size units were not audited again. |
| G-20 docs drift | WP-10 | #508 | MERGED (partly) | ADR-041, ADR-040, the agents diagram and the stop-all docstring are corrected. The duplicate ADR-061 and ADR-073 numbers are cross-referenced, **not renumbered**. Dated audit reports still say "8 personas" by design. |
| G-21 no client consumer for `unavailable_tools` | WP-10 | #510 | MERGED (partly) | Merged with CI green. Only the custom-agent editor reads `unavailable_tools`; the chat persona picker does not. Not run on a real device or with a screen reader. Uses `PATCH`, so `PUT /agents/{id}/config` still has no client caller. |
| G-22 no admin console surface | none | none | DEFERRED | OD-02. |
| G-23 test with no assertions | WP-10 | #508 | MERGED | |
| G-24 depth, cycle, custom-target tests missing | WP-10 | #508 | MERGED | There is still no cycle detection in code. The depth ceiling is what bounds a cycle, and a test now pins that. |

## Verification gaps that are still open

- No work package was run in the locked environment locally. Local runs used a Python 3.11.18 venv without `--require-hashes` and without torch, and Flutter 3.44.6. CI on each pull request was green at its head.
- `tests/load/test_task_record_redis.py` ran once, locally, against a throwaway Redis. CI does not run `-m load`.
- Not run: a real-model handoff run, two real Redis workers for **background delegation**, the opt-in cert suite against a live target, `test_agent_tasks_postgres.py`, `test_custom_agents_postgres.py`, and the legacy `unittest` tree locally.
- Nothing was run against a live deployment. The delegation and handoff flags stay off.

## Decisions still waiting for the owner

- The Redis eviction policy for task keys on Railway (and the VPS compose files).
- OD-03: encrypt task content at rest (G-11).
- OD-01, OD-02, OD-04 from `02-business-interview-and-decisions.md`.
- Whether `get_handoff` should also be tagged as personal data.
- Whether `task_finished` should push for personas other than the Engineer.
- Renumbering the duplicate ADR-061 and ADR-073 files.
- The certification test `test_every_admin_route_is_classified`, which fails on `main` for `/api/v3/admin/engineer/activity` and is not caused by this work.
