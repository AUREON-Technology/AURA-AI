# Agents module: production-readiness executive summary (2026-12-10)

**Mode:** DISCOVER (read-only). No application code, test, config or existing document was changed.
**Base:** `main` at `a4db16dd`, worktree `Anas/module-readiness-tools-c2745a`, clean.
**Owner decisions used:** [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md)
(D-4, D-5, R7 to R13a, R15, R20; cited by ID throughout).
**Nothing was run against a live target.** Railway, Redis, real providers and multiple workers were not touched.

Path convention in this report set: backend paths are relative to `aura_backend/` (for example
`aura_core/api/v3.py`); client paths are relative to `aura_client/lib/`; console paths to `aura_admin/`.

## Files in this set

| File | Contents |
|---|---|
| `00-executive-summary.md` | This page |
| [`01-as-is-system-map.md`](01-as-is-system-map.md) | Entry points, data model, run and task lifecycles, approvals, delegation, persistence, clients |
| [`03-requirements-and-acceptance-criteria.md`](03-requirements-and-acceptance-criteria.md) | Requirements with stable IDs, acceptance criteria, journeys, scheduled/triggered run state diagram |
| [`04-gap-and-risk-register.md`](04-gap-and-risk-register.md) | AG-101 to AG-130, accepted risks, open questions |
| [`05-implementation-plan.md`](05-implementation-plan.md) | Work packages WP-AG-01 onward, grouped by release stage |
| [`06-requirement-traceability-and-test-matrix.md`](06-requirement-traceability-and-test-matrix.md) | Requirement to evidence to status to gap to verification |

No `07-production-readiness-report.md` is written in this pass (by instruction).

## Scope

In scope: built-in personas and custom agents; the agent run ledger; the agent task queue (`/agents/tasks`);
background delegation (`/agents/subtasks`); triggers; approvals as they relate to agents; run controls (cancel,
pause, resume, redirect, stop-all); and the Flutter and console surfaces for these. The decided new scope for this
release is also in scope: recurring and event-triggered runs (R9, R9a, R9b), unattended approvals (R9c,
R9c-taint), persona limits on tasks (R10), support visibility (R11), run retention (R12) and shared team agents
(R13, R13a).

Cross-referenced only: the Engineer agent's internals (its own audit), tool internals (Tools audit, same date),
storage and retention mechanics (Storage audit, same date).

## What was run, and the exact results

All backend runs were local, on Windows, from `aura_backend/`, with
`"E:/AURA AI/aura_backend/.venv/Scripts/python.exe" -m pytest <files> -q -p no:cacheprovider -rA` and
`PYTHONUTF8=1`, `TMP`/`TEMP` on drive E:. They are **not** CI results: per `CLAUDE.md`, no Backend CI run has
executed recently, so "CI green" is unavailable.

| Batch | What | Result |
|---|---|---|
| 1 | Custom agents, agent tool integrity, confirmations, policy rules, analyst plan gate, run store, usage and run history, approvals, self-approval (11 files) | **231 passed, 0 failed** |
| 2 | Task gateway, projects, queue, tasks, approval window, auto-retry, cancel, cooperative cancel, cross-worker cap, dead letter, grants refresh, notifications, record atomicity, recovery, retry, spec round-trip, task stop-all, store durability, timeout (19 files) | **293 passed, 0 failed** (two `ERROR` lines are captured logs of tests that expect a failure) |
| 3 | Handoff, background delegation (incl. cluster), background task controls, delegation inheritance, pause/cancel/redirect, stop-all, triggers, agent audit, recovery defaults, run token budget, approval hold, turn-runs stop-all (19 files) | **263 passed, 1 failed** |
| 3b | `test_agent_recovery_defaults.py` alone | **10 passed, 1 failed** (same test; deterministic on this host) |
| 4 | Run recording, turn-runs API, task intake, voice task, result actions, progress, loop config plumbing, budget pauses, queue observability, attachments (10 files) | **120 passed, 0 failed** |
| Flutter | `custom_agents_page_test`, `approvals_page_test`, `background_subtasks_test`, `agent_task_outbox_test`, `server_approvals_test` | **`+52: All tests passed!`** |

Backend total: **907 passed, 1 failed** across batches 1 to 4.

**The one Windows-local failure:**
`tests/unit/test_agent_recovery_defaults.py::TestACommandThatExitsNonZeroIsNotSuccess::test_a_red_suite_drives_a_replan_and_the_run_is_not_called_done_while_red`
fails with `AssertionError: assert [] == ['tests_failed', 'tests_passed']`. The observation list is empty, so neither
pytest run inside the loop was recognised as a test run on this host. Root cause not established; whether Linux CI
passes it is unknown. Recorded as AG-107 (verification gap, routed to the Engineer audit / KAN-208).

Not run: the whole backend suite, the legacy `unittest` tree, `tests/architecture`, any real-Postgres test of the
custom-agent or run-ledger adapters, the admin console, and any device or screen-reader check.

## Findings by severity

| Severity | Count | IDs |
|---|---|---|
| P0 | 0 | none |
| P1 | 12 | AG-101, AG-102, AG-116, AG-117, AG-118, AG-119, AG-120, AG-121, AG-122, AG-124, AG-125, AG-130 |
| P2 | 12 | AG-103, AG-104, AG-105, AG-106, AG-107, AG-108, AG-112, AG-115, AG-123, AG-126, AG-127, AG-129 |
| P3 | 4 | AG-109, AG-110, AG-111, AG-128 |
| UNVERIFIABLE | 1 | AG-113 (P3 if confirmed) |

AG-114 is intentionally unused (the discovery pass parked recurring runs as a question; R9 has since turned it into
AG-116 to AG-119). Of the 29 entries, 14 come from the discovery pass (AG-101 to AG-115, some re-rated for the
decisions) and 15 are new gaps for decided behaviour that is not built (AG-116 to AG-130).

### The two P1 defects in what exists today

1. **AG-101: stop-all does not reach the task queue.** `stop_all_agents` (`aura_core/api/v3.py:2974-3060`) cancels
   active turns, publishes the stop, cancels background sub-tasks (`agent_tasks.cancel_all`, around `v3.py:2996-3003`)
   and closes desktop sessions. It never calls `container.task_queue`. A task scheduled up to 24 h ahead, any other
   queued task, and a task awaiting approval all survive "stop everything". D-5 decides the fix: cancel everything
   pending, with per-kind counts.
2. **AG-102: a task's team scope is frozen at submit.** `knowledge_owner` is stored in the spec
   (`aura_core/tasks/runner.py:63,148,196`) and never rechecked on approve, retry or dispatch. A removed member can
   still have team data read on their behalf for up to 24 h (scheduled or awaiting approval) or 7 days (retry).
   D-4 decides the fix: cancel at removal, recheck at every start, approve and retry. Today
   `tenancy/service.py:212-234` (`remove`, `leave`) touches no task.

## The decided release scope is far larger than what is built

The owner chose, against the recommendation, to ship **recurring and event-triggered agent runs (R9)** and
**shared team-owned agents (R13)** in this release. Neither exists in any form:

- **Schedules.** The only deferred start is a one-shot `run_at` at most 24 h ahead (`aura_core/api/agent_tasks.py:611-686`).
  There is no schedule model, table, API, beat job or client page.
- **Triggers.** `aura_core/triggers/specs.py:73-86` ships exactly two internal specs: `document_quarantined` (raises
  an insight) and `tool_call_records` (replays audit rows). Neither is user-subscribable and **no trigger can start
  an agent run**. There is no domain event for "task/run finished or failed" (only a notification kind,
  `domain/notifications.py:49`) and no GitHub webhook receiver under `aura_core/api`.
- **Guardrails, pre-approvals and the tainted-run exception (R9b, R9c, R9c-taint).** None built. R9c-taint is an
  explicit exception to ADR-006, and to ADR-041 s.2, which says even the `autonomous` profile "never skips a taint"
  confirmation. It needs its own ADR before any build.
- **Team agents.** Custom agents are owner-scoped by user id in every statement
  (`aura_core/adapters/postgres_custom_agents.py:27-42`) and documented as unshareable (`aura_core/api/agents.py:24-26`).
  There is no workspace column, no admin-only edit rule, no team billing and no survival rule for an author who leaves.
- **Runtime dependency.** Schedules, the durable trigger outbox drain (`drain-event-outbox` every 60 s,
  `celery_app.py:186-190`) and the 90-day purge (R12) all need Celery worker and beat. Railway runs neither
  (Storage ST-002, an owner deployment step).

This is new product work across backend, migrations, client and operations, gated on two ADRs. **Readiness for
the decided scope is far off**; the existing lifecycle is in reasonable shape, but it is not what the decided
release contains.

## Verdict per release gate

| Gate | Verdict | Why |
|---|---|---|
| G1 Security and tenancy | **NO-SHIP** | Open P1s AG-101, AG-102; unattended principal re-validation (AG-121) and the R9c-taint safeguards (AG-120) unbuilt |
| G2 Functional completeness for the decided scope | **NO-SHIP** | R9/R9a/R9b/R9c and R13/R13a unbuilt (AG-116 to AG-122, AG-125) |
| G3 Data, retention and audit | **NO-SHIP** | 90-day retention (R12) unbuilt and blocked on beat (AG-112, AG-124); agent changes unaudited (AG-108) |
| G4 Operability and support | **NO-SHIP** | No operator view, metadata-only per R11 (AG-106); no worker/beat on Railway (AG-124) |
| G5 Evidence ("built, not proven") | **NO-SHIP** | ADR-039/040/041/043 all "built, not proven"; no staging run (AG-115); one local test red (AG-107) |
| G6 Automated tests for what exists | **PASS with caveats** | 907/908 backend and 52/52 Flutter pass locally; not CI; one Windows failure; real-Postgres adapters not exercised |
| G7 UX for the decided scope | **NO-SHIP** | No per-agent page for schedules/triggers/pre-approvals (R7, AG-125); kill switch reach for non-Engineer users unverified (AG-113) |

**Overall: NO-SHIP.** Twelve P1 items are open, and the release scope the owner decided is largely unbuilt.

## Top blockers, in the order they unblock others

1. Write the ADR for unattended and team-owned agents (amending ADR-039 to 042) and the ADR for the R9c-taint
   exception (amending ADR-006). Resolve the duplicate ADR-073 numbering first (AG-130).
2. Fix AG-101 (stop-all per D-5) and AG-102 (team scope per D-4). Both are small, well understood and independent
   of the new scope.
3. Owner step: Celery worker and beat on Railway (ST-002 / AG-124).
4. Build schedules, triggers, guardrails, pre-approvals and team agents (AG-116 to AG-122) with the per-agent page
   (AG-125).
5. A recorded staging run (AG-115) covering the existing lifecycle and the new unattended paths.

## Open question raised by this pass (not decided here)

- **OQ-AG-1 (AG-129):** should `POST /agents/stop-all` also pause the caller's schedules and triggers? D-5 covers
  "everything pending" but predates the existence of schedules. Without it, the next occurrence starts new work
  right after "stop everything". Recommendation: pause them and report the counts; resuming needs an explicit act
  per agent. For the owner to decide.

## Update after this report was written (2026-12-10)

The owner answered OQ-AG-1 (AG-129) the same day: stop-all also pauses every schedule and trigger the user owns until they resume each one (F-4 in [the decision log](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md)). Assumption recorded there, not asked: a member's stop-all does not pause team-owned schedules. AG-129 is therefore a GAP with an approved correction, not an open decision. Verdict unchanged: NO-SHIP.
