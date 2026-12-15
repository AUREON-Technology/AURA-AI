# Multi Agents Module (delegation runtime + clients): discovery summary

Date: 2026-12-10 · Mode: DISCOVER (read-only) · Repo: `AUREON-Technology/aura-ai`, `main` at `bec49af`, clean tree.
Scope (user-confirmed): persona registry, `delegate_to_agent`, handoff records, background agent tasks and the HTTP task queue, the kill switch, and the Flutter clients that consume them. The admin console, `aura_hostd` and the team-project-split feature are out of scope (the split has its own 2026-12-07 plan).

## Relationship to `docs/module-readiness/agents/full-audit/2026-12-10`

A broader Agents audit was merged on `main` the same day (PR #490, decisions in `four-module-audit/2026-12-10/02-business-interview-and-decisions.md`). This report is a narrower, independent pass on the delegation runtime and its clients, written against `bec49af`. After rebasing onto `87ac03e` I re-checked G-01..G-04 in the code and they still hold. Read the two together.

| This report | Already in the Agents audit | Status |
|---|---|---|
| G-01 stop-all misses queued tasks | AG-101 (P1) | Same finding. **Decisions differ, see below.** |
| G-10 team scope not re-validated at run time | AG-102 (P1), AG-123 | Same finding. Its rating is higher (P1). |
| G-05 push gaps | AG-105 (finish notifications only for Engineer and analyst) | Partial overlap. The `approval_needed` payload having no `task_id` is **new**. |
| G-06 task actions unaudited | AG-108 | Same finding. |
| G-08 queued→running not compare-and-set | AG-103, AG-111 | Same area. |
| **G-02** background delegated children can write PERSONAL records unattended | not covered | **New** |
| **G-03** an accepted task can be silently lost (Redis errors swallowed, no read-back, LRU eviction) | not covered | **New** |
| **G-04** task UI unreachable on the Windows/Linux desktop IDE | not covered (AG-113 is a different point, kill-switch reach) | **New** |
| G-07, G-09, G-11..G-16 | not covered | **New** (G-07, G-09, G-14..G-16 are suspected, not confirmed) |

**Decision conflict, resolved:** the Agents audit's D-5 cancels *everything pending* on stop-all (AG-101), while this report's first D-02 answer kept `awaiting_approval` and `plan_ready` tasks. The owner chose "cancel everything pending" on 2026-12-10, so D-5 stands and D-02 now says the same. The Agents audit's F-4 (stop-all also pauses schedules and triggers) is outside this report's scope.

The Agents audit's scope also includes recurring runs, triggers and team agents (R9, R13), which this report does not cover.

## Readiness status

**Provisional NO-SHIP. This is a discovery result, not a VERIFY verdict.** Four P1 findings are open (G-01..G-04). Nothing here was run in a deployed environment, and the module's own ADRs (016, 040, 041, 043, 059) are "built, not proven".

## What exists (verified by reading code)

- 9 personas as data (`agents/registry.py`). Only the orchestrator can delegate, and delegation is one hop deep by default.
- Synchronous `delegate_to_agent` with grant intersection, a risk ceiling, taint inheritance and budget charging to the parent.
- Two separate task systems: an HTTP queue (ADR-043, on by default, state in Redis) and background delegation (ADR-040, off by default, state in Redis).
- Owner-scoped isolation on every store call. A foreign task id returns 404.
- Flutter task UI on mobile, web and macOS: outbox, plan review, held-call approval, delivery.

## Decisions made in this session (details in `02-…`)

| ID | Decision |
|---|---|
| D-01 | Background children are read-only. Synchronous children keep the persona's grant. |
| D-02 | Stop all cancels everything pending: running, queued, scheduled, awaiting-approval and plan-ready tasks, with per-status counts (same as the Agents audit's D-5). |
| D-03 | Windows/Linux desktop IDE gets a Tasks panel (release blocker). |
| D-04 | An accepted task is never silently lost. Redis stays, writes are confirmed, failure is visible, keys are eviction-safe. |
| D-05 | Background delegation and handoff ship OFF at GA. A pilot follows after D-01 is built and the ADR-040 proof exists. |

## Top findings

- **P1 G-01:** Stop all does not cancel queued or scheduled tasks (`api/v3.py:2974-3050`).
- **P1 G-02:** Delegated children, including unattended background ones, can write personal records with no confirmation. This contradicts the tool's own "read-only" description.
- **P1 G-03:** The task store can lose an accepted task silently (Redis errors are swallowed, no read-back, LRU eviction on the VPS stack).
- **P1 G-04:** The task UI is unreachable on Windows and Linux (`router.dart:760-782`).
- **P2:** The approval push never opens the task. There are no audit records for task submit, cancel or approve. Cancelling a task does not revoke its held confirmation. The queued→running transition is not compare-and-set. Task content is plaintext in Redis.

## Evidence quality

- A baseline run (**non-locked** Python 3.11.18 environment, torch omitted, `--no-deps`): 616 passed, 6 deselected, across 5 agent test files plus `tests/architecture`. The 6 `cert` tests were not run (they need a live target). Opt-in load suites, the full unit suite, the legacy `unittest` tree and the Flutter and admin suites were **not run**.
- A non-locked result does not stand for the locked one (CLAUDE.md).
- No staging or production behavior was tested.

## Next

Review `05-implementation-plan.md`. Say "implement WP-01" (or another work package) to move to IMPLEMENT. Nothing in the repo's application code was changed.

**Update 2026-12-10:** the work packages were opened as pull requests after this was written. `07-implementation-status.md` says which gaps are closed, which are not proven, and what still waits for the owner. This summary is left as written.
