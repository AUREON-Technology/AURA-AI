# Agents module: gap and risk register (2026-12-10)

Decisions: [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).
Backend paths relative to `aura_backend/`; client paths relative to `aura_client/lib/`.

**Severity.** P0 = blocks release now (live harm); P1 = must be fixed before the decided release ships or before
relying on the feature in production; P2 = fix before GA; P3 = minor or hygiene. A missing test is recorded as a
verification gap, not as proof of a defect. UNVERIFIABLE = could not be established without running something
this pass did not run.

**IDs.** AG-001 to AG-036 are used by code comments from an earlier audit; this register uses AG-101 onward.
AG-114 is intentionally unused.

## Summary

| ID | Sev | Title | Decision | Status |
|---|---|---|---|---|
| AG-101 | P1 | Stop-all does not reach queued, scheduled, awaiting-approval tasks or held plans | D-5 (resolves E1) | Open |
| AG-102 | P1 | Task team scope frozen at submit, never rechecked | D-4 (resolves E6) | Open |
| AG-103 | P2 | Approve/retry without a key can enqueue the same task twice | none | Open |
| AG-104 | P2 | Orphaned runs stay `running` indefinitely | none | Open |
| AG-105 | P2 | Finish notifications only for Engineer and analyst; API accepts any persona | R10, R8 (resolve E3) | Open, re-scoped, raised from P3 |
| AG-106 | P2 | No operator view of agent tasks, runs or the queue | R11 (resolves E4) | Open, re-scoped |
| AG-107 | P2 | One agent-loop test fails on this Windows host | none | Open (verification gap) |
| AG-108 | P2 | Agent changes and task actions not audited | R13a raises it | Open, raised from P3 |
| AG-109 | P3 | `PATCH`/`PUT config` last-write-wins | R13a makes it likelier | Open |
| AG-110 | P3 | Cancel endpoints spend the `read` rate-limit budget | none | Open |
| AG-111 | P3 | Cross-worker cancel lost at the queued-to-running edge | none | Open |
| AG-112 | P2 | Run ledger has no retention | R12 (resolves E5) | Open, raised from P3 |
| AG-113 | UNVERIFIABLE (P3) | Client kill switch reachable only from Engineer pages | D-5 | Unverified |
| AG-115 | P2 | Agent runtime built, not proven | none | Open (evidence gap) |
| AG-116 | P1 | No recurring schedules for agent runs | R9 (resolves E2) | New, unbuilt |
| AG-117 | P1 | No event-triggered agent runs | R9, R9a | New, unbuilt |
| AG-118 | P1 | Unattended-run guardrails absent | R9b | New, unbuilt |
| AG-119 | P1 | No pre-approval model; no pause/push/expire for unattended approvals | R9c | New, unbuilt |
| AG-120 | P1 | Tainted pre-approval exception: no ADR, no audit, no owner flag | R9c-taint | New, unbuilt; accepted risk |
| AG-121 | P1 | Unattended runs would execute on a stored principal | R9, D-4 | New, unbuilt |
| AG-122 | P1 | No team-owned agents | R13, R13a (resolves E7) | New, unbuilt |
| AG-123 | P2 | Team removal, leave and team delete do not cancel the member's team tasks | D-4 | New |
| AG-124 | P1 | No Celery worker or beat on Railway | ST-002 (owner step) | New dependency |
| AG-125 | P1 | No per-agent page for schedules, triggers and pre-approvals | R7 | New, unbuilt |
| AG-126 | P2 | No plan quotas for agent resources | R9b, R20, R13a | New, unbuilt |
| AG-127 | P2 | Tool caps not shared with unattended runs | R15 | New (cross-ref Tools) |
| AG-128 | P3 | Signed webhook design not written | R9a | New, documentation |
| AG-129 | P2 | Stop-all's effect on schedules and triggers undecided | OQ-AG-1 (open) | New, needs decision |
| AG-130 | P1 | No ADR for unattended and team-owned agents, or for the taint exception | R9, R13, R9c-taint | New, process blocker |

Counts: P0 0, P1 12, P2 12, P3 4, UNVERIFIABLE 1.

---

## Gaps found in what exists today (AG-101 to AG-115)

### AG-101 (P1): stop-all does not reach queued, scheduled or awaiting-approval tasks, or held plans
- **Evidence.** `aura_core/api/v3.py:2974-3060` (`stop_all_agents`): cancels active turns
  (`active_turns.stop_user`), publishes the stop to other workers, cancels background sub-tasks
  (`agent_tasks.cancel_all`), closes desktop sessions, optionally revokes devices. It never references
  `container.task_queue`. `AgentTaskQueue.cancel` exists (`tasks/queue.py:1006-1039`) and is not called. Tests cover
  running turns only (`tests/unit/test_stop_all.py`, `test_task_stop_all.py`, `test_turn_runs_stop_all.py`); none
  has a queued task present. Confirmed by the orchestrator in code.
- **Impact.** After "stop everything", a task with `run_at` up to 24 h ahead still starts with the submitter's
  grants; any queued task starts when a slot frees; an `awaiting_approval` task stays approvable; a `plan_ready`
  plan stays approvable. ADR-041 s.6 promises "one call that stops everything".
- **Root cause.** The queue (ADR-043) came after the kill switch (ADR-041). Stop-all was extended for sub-tasks
  but not for the queue.
- **Decision.** D-5: cancel everything pending, including analyst plans held for review; per-kind counts. Resolves
  discovery question E1.
- **Correction.** In `stop_all_agents`, list the caller's tasks (`store.list_tasks(owner)`), cancel those in
  `queued`, `running`, `awaiting_approval`, `plan_ready` through `task_queue.cancel`, and return counts by prior
  status alongside the existing counts. Cross-worker cancellation already works (`cancel_requested` + heartbeat).
- **Verification.** Unit tests: future `run_at` task is `cancelled` and never runs; `awaiting_approval` task is
  `cancelled` and approve answers 409; `plan_ready` is `cancelled` and plan-approve answers 409; counts in body.
  Staging: stop-all with a scheduled task on another worker (AG-115).

### AG-102 (P1): a task's team scope is frozen at submit and never rechecked
- **Evidence.** The spec persists `knowledge_owner` (`tasks/runner.py:63,148,196`); `to_turn` derives it from the
  principal's team workspace at submit (`v3.py:252-259,880`). On approve and retry `_regranted` re-intersects only
  capabilities (`api/agent_tasks.py:342-351`, called at `:852`, `:935`); `admit_turn` re-derives only plan and
  Engineer marker (`v3.py:549-591`). Queued/scheduled tasks run the stored spec (`queue.py:519-541`). The kernel
  uses `request.knowledge_owner` for retrieval without a membership check (`kernel.py:1789,1831`).
- **Impact** (code reading; not reproduced by a test). A removed member can have a scheduled task (24 h) run
  against the team corpus, approve an `awaiting_approval` task (24 h TTL), or retry a failed task (7-day TTL),
  and see the answer. With R9 schedules this window becomes unbounded unless fixed (see AG-121).
- **Root cause.** AG-027 covered capabilities only; team scope is a property of the workspace, not the grant.
- **Decision.** D-4: cancel pending team-scoped tasks at removal (AG-123) **and** recheck membership at every start,
  approve and retry. Resolves E6.
- **Correction.** Recheck membership of the stored `knowledge_owner` and the metering workspace in `approve`,
  `retry` (403 on failure) and in the queue's dispatch path (cancel with `membership_ended`, no retrieval).
- **Verification.** Test: submit in a team workspace, remove the member, then approve, retry, and dispatch a
  scheduled task; all refused; spy on retrieval sees no team-scope query.

### AG-103 (P2): approve and retry without an idempotency key can enqueue the same task twice
- **Evidence.** Routes check status (`agent_tasks.py:827-831,917`) then `queue.requeue` writes with an
  unconditional `store.save` (`tasks/queue.py:257-275`, `tasks/store.py:88-89`). `_enter` replaces
  `_pending[task.id]` (`queue.py:335-344`). On two workers the second `_execute` may run too, or rewrite `running`
  to `cancelled` (`queue.py:508-516`); `_finish` keeps the cancel (`queue.py:742-743`). The client's `retry()` sends
  no key (`features/engineering/data/agent_task_repository.dart`).
- **Impact** (code reading). A task that ran can read `cancelled`; a plan-message reservation can leak; at worst
  two runs at once on different workers. Unattended occurrences (AG-116) would add more requeue traffic.
- **Correction.** CAS on the move into `queued` (`store.update`/`save_if` with expected status, 409 if moved); set
  `running` via `save_if` and leave an already-`running` record alone; client sends `retry-<task>-<attempts>`.
- **Verification.** Two concurrent `POST /retry` without key on two queue instances sharing one cache: one 202, one
  409; final status is the real outcome; reservations balance.

### AG-104 (P2): orphaned runs stay `running` in the ledger indefinitely
- **Evidence.** `STALE_RUN_S` is used only in `cancel_run` (`api/agent_runs.py:47,176-184`); no sweep in
  `aura_core`. `GET /agents/runs` and `/agents/runs/{id}` (`v3.py:3437-3500`) return stored status as is.
- **Impact.** After a crash or deploy, history shows `running` forever; a client following `/logs` polls forever;
  stop-all does not close these rows. Unattended runs make crashes mid-run more likely to go unnoticed.
- **Correction.** Reconcile on read like tasks (`_fresh`) and sub-tasks (`_reconcile`); optional periodic sweep
  (beat, so AG-124 applies).
- **Verification.** Stored `running` row with old `updated_at` reads terminal from `GET /status`.

### AG-105 (P2, raised from P3): finish notifications only for Engineer and analyst; the API accepts any persona
- **Evidence.** `container.py:2870-2878` returns early for every other persona and for custom agents not built on
  the analyst. `POST /agents/tasks` accepts any persona (`agent_tasks.py:611-686`).
- **Decision.** R10: accept only Engineer, analyst and the user's own custom agents (team agents per R13a); refuse
  others server-side. R8: generic localized push. Resolves E3.
- **Why raised.** Under R10 a custom agent on any base (for example `research_agent`) is accepted, and under R9 it
  can run unattended; without a notification its result, failure or approval hold is invisible.
- **Correction.** Refuse other personas at submit (and at schedule/trigger creation). Notify for every accepted
  kind: finished, failed, awaiting approval, plan ready; R8 wording.
- **Verification.** Submitting `orchestrator` answers 422; a custom agent on `research_agent` produces
  `TASK_FINISHED` (`tests/unit/test_task_notifications.py`-style).

### AG-106 (P2): operators have no view of agent tasks, runs or the queue
- **Evidence.** `aura_admin/app/(console)` has no agents, runs or tasks page; `approvals/` is Track AP. The only
  admin route is `/admin/engineer/activity` (`api/admin_engineer.py:47`). Queue health is in `/health`
  (`container.py:3453`) and Prometheus (`v3.py:4121-4128`) only.
- **Decision.** R11: support sees metadata only (state, timings, error kind, tokens, tool names); content only with
  the user's per-run consent. Resolves E4.
- **Impact.** Support cannot see a stuck queue, failed or auto-paused schedules, or orphaned runs without Grafana,
  Redis or SQL. With unattended runs, "my schedule never ran" becomes a common ticket.
- **Correction.** Admin route plus read-only console page: counts by status, oldest queued/running, per-user run and
  schedule metadata (R11 fields). A per-run consent record (user grants from the app) unlocks content for that run.
- **Verification.** Admin CI Playwright against the mock gateway; backend test that the route returns no content
  fields without consent.

### AG-107 (P2, verification gap; cross-reference Engineer): one agent-loop test fails on this Windows host
- **Evidence.** `tests/unit/test_agent_recovery_defaults.py::TestACommandThatExitsNonZeroIsNotSuccess::test_a_red_suite_drives_a_replan_and_the_run_is_not_called_done_while_red`
  fails with `assert [] == ['tests_failed', 'tests_passed']`; alone, 10 passed and 1 failed.
- **Impact.** ADR-039's "a red suite drives a replan" is unconfirmed on Windows; Linux CI status unknown (no recent
  Backend CI run per `CLAUDE.md`). Root cause not established: the observation list is empty.
- **Correction.** Route to the Engineer audit or KAN-208 (Windows parity); reproduce on Linux.
- **Verification.** Same command on Linux and Windows, both green.

### AG-108 (P2, raised from P3): agent changes and task actions are not audited
- **Evidence.** `aura_core/api/agents.py` and `api/agent_runs.py` contain no audit call; `api/agent_tasks.py` has none
  for submit, cancel, approve or retry (approval decisions are in the approvals ledger). Stop-all, pause, resume,
  redirect and sub-task cancel are audited (`v3.py:3037-3050`, `_audit_control`).
- **Why raised.** R13a: several admins edit one team agent's instruction, tools and pre-approvals, and those edits
  govern runs for every member. Who changed what must be reconstructible.
- **Correction.** `AuditEvent` on agent create/update/delete/clone, schedule/trigger/pre-approval changes, task
  submit/cancel/retry and run cancel; ids and field names only, never instruction text (DATA-AG-02).
- **Verification.** Unit test asserting one audit row per action, no instruction text.

### AG-109 (P3): `PATCH` and `PUT /agents/{id}/config` are last-write-wins
- **Evidence.** `agents.py:240-266` reads, merges and updates with no version check; `_UPDATE` has no `updated_at`
  precondition (`postgres_custom_agents.py:37-41`).
- **Impact.** Two editors overwrite each other's tools or ceiling; a lost edit, not a widening. More likely with
  team agents (R13a).
- **Correction.** `If-Match` on `updated_at`, 409 on mismatch (DATA-AG-07).

### AG-110 (P3): cancel endpoints spend the `read` rate-limit budget
- **Evidence.** `api/agent_runs.py:166` and `api/agent_tasks.py:786` call `enforce_rate_limit(..., "read")` on
  state-changing POSTs.
- **Impact.** A cancel can be refused after heavy polling, or the reverse.
- **Correction.** A write budget for these routes.

### AG-111 (P3): a cross-worker cancel can be lost at the queued-to-running edge
- **Evidence.** `_execute` reads the record (`queue.py:503`) and later writes `running` from that copy with a plain
  `save` (`queue.py:534`); a `cancel_requested=True` set meanwhile by CAS (`queue.py:1034-1038`) is overwritten; the
  heartbeat then sees no flag (`queue.py:832`).
- **Impact.** "Cancellation requested" answered, task runs to completion. Narrow window.
- **Correction.** Same CAS as AG-103.

### AG-112 (P2, raised from P3): the run ledger has no retention
- **Evidence.** `aura_agent_runs` / `aura_agent_steps` are purged only by erasure (`postgres_engineer_runs.py:102-113`);
  `scripts/run_retention_now.py` covers audit, telemetry and idempotency keys only. Task records expire after 7 days
  (`settings.py:2586`).
- **Decision.** R12: 90 days for runs and steps via the beat purge jobs; erasure removes all at once. Resolves E5.
  R20 adds a per-plan quota (AG-126).
- **Why raised.** A decided requirement with no implementation; unattended runs multiply row volume.
- **Correction.** Retention setting, purge in the retention beat task and in `run_retention_now.py`; index on
  `created_at` if missing.
- **Dependency.** AG-124 (beat on Railway).
- **Verification.** Real-Postgres test: 89-day row kept, 91-day row purged; erasure removes both.

### AG-113 (UNVERIFIABLE; P3 if confirmed): the client kill switch is reachable only from Engineer pages
- **Evidence.** Stop-all, pause, resume, redirect are on `RunHistoryPage` (`features/engineering/presentation/run_history_page.dart:94-192`)
  at an Engineer path (`core/routing/router.dart:137`); no other caller found.
- **Not verified.** Whether a non-Engineer user can open that page. Under R10 and R9 such users will own unattended
  runs of their custom agents, so if confirmed this becomes at least P2.
- **Verification.** Run the app as a user without Engineer entitlement (UX-AG-05).

### AG-115 (P2, evidence gap): the agent runtime is built, not proven
- **Evidence.** ADR-039, 040, 041 and 043 are "Proposed (built, not proven)". Earlier T08 agent evidence was 13/3,
  blocked on the model (`docs/module-readiness/aura-platform/backend-virtual-scenario/2026-12-07/00-executive-summary.md:48`).
- **Impact.** No recorded staging run of: a task end to end against a real provider and Redis; approve and resume; a
  cross-worker cancel; recovery after a deploy; background delegation; stop-all across workers.
- **Correction.** Scripted staging run writing task ids, statuses and timings to `docs/reports/`, extended with the
  unattended scenarios once built (NFR-AG-07).

---

## Decided behaviour that is not built (AG-116 to AG-130)

### AG-116 (P1): no recurring schedules for agent runs
- **Evidence.** The only deferred start is `run_at`, at most 24 h ahead (`api/agent_tasks.py:611-686`). No schedule
  entity in `aura_core/domain`, no migration, no route, no beat entry (`celery_app.py:174-261` lists insights, memory,
  outbox drain, briefing, workspace reaper and others; none for agent schedules).
- **Decision.** R9: recurring and event-triggered runs in this release (owner chose against the recommendation;
  delays release). Resolves E2.
- **Impact.** The decided release scope cannot ship.
- **Root cause.** Out of scope until today.
- **Correction.** Schedule entity and table (Alembic, with downgrade), CRUD routes (owner or team admin), a beat
  job that finds due occurrences and enqueues one task each with an occurrence key (NFR-AG-01), skip-missed
  semantics (BR-AG-05). Requires AG-130 (ADR) and AG-124 (beat).
- **Verification.** Unit tests with `FrozenClock`; real-Postgres adapter test; staging run of hourly schedules for
  24 h (NFR-AG-02).

### AG-117 (P1): no event-triggered agent runs
- **Evidence.** `aura_core/triggers/specs.py:73-86`: `DEFAULT_TRIGGER_SPECS` has two internal specs,
  `document_quarantined` (raises an insight) and `tool_call_records` (replays audit rows). None starts an agent run;
  none is user-subscribable. Domain events exist for `DocumentIngested` and `MemoryWritten`
  (`domain/events.py:211,234`), but there is **no domain event for a task or run finishing or failing** (only the
  notification kind `TASK_FINISHED`, `domain/notifications.py:49`). No GitHub webhook receiver under
  `aura_core/api` (no file there mentions "webhook").
- **Decision.** R9a: AURA-internal events (document added, task/run finished or failed, memory saved) and GitHub
  events; signed generic webhook documented only; mail and calendar out.
- **Impact.** Decided scope cannot ship.
- **Correction.** User trigger subscriptions (table, routes); a new trigger spec family that matches subscriptions
  and enqueues occurrences; new domain events for task/run finish and failure; durable delivery through the
  existing outbox (NFR-AG-03); a GitHub event intake with authenticity checks and dedupe (FR-AG-08). Loop guard: a
  run triggered by "run finished" must not re-trigger itself indefinitely (rate limit from AG-118 plus a
  same-agent exclusion, to be fixed in the ADR).
- **Verification.** Tests per source; outbox crash test; GitHub signature and replay tests; staging run.

### AG-118 (P1): unattended-run guardrails are absent
- **Evidence.** Nothing exists to guard (AG-116, AG-117). `PlanLimits` (`domain/plans.py:46`) has no schedule or
  trigger field.
- **Decision.** R9b: hourly minimum; per-plan cap on active schedules/triggers; missed runs skipped; auto-pause after
  3 consecutive failures with a push; per-agent trigger rate limit with coalescing.
- **Correction.** Implement BR-AG-03 to BR-AG-07 in the schedule and trigger services; plan fields in `PlanLimits`
  (AG-126).
- **Verification.** One test per guardrail (see `06` matrix).

### AG-119 (P1): no pre-approval model; no pause, push and expire for unattended approvals
- **Evidence.** Approvals are per call and per turn (`execution/confirmations.py:188-262`, 1 h default, 24 h for
  tasks). The only advance setting is the per-user review profile (ADR-041 s.2, `tools/autonomy.py`), which on
  today's tool set waives nothing and is stored in the cache, not durably. Approval-waiting notification exists
  only for `engineer` tasks (`container.py:2864-2878`).
- **Decision.** R9c: owner pre-approves specific tools per agent at setup; any other approval-needing step pauses,
  pushes, and expires before the next occurrence (24 h for triggers).
- **Correction.** Durable pre-approval table keyed by agent and tool (Alembic); policy hook that consults it only
  for unattended origins; expiry computed from the next due time; push via the notification path with R8 wording.
- **Verification.** FR-AG-09 acceptance tests; interactive runs unaffected.

### AG-120 (P1, accepted risk): tainted pre-approval exception has no ADR, no audit trail, no owner flag
- **Evidence.** ADR-006: a quarantined-context turn cannot run a `side_effecting` tool without explicit
  confirmation. ADR-041 s.2: even `autonomous` "never skips a taint" confirmation. Nothing records pre-approved
  calls on tainted runs, because neither concept exists yet.
- **Decision.** R9c-taint: honour pre-approvals on tainted unattended runs; explicit exception to ADR-006; accepted
  risk, owner: product owner; needs its own ADR. Proposed minimum mitigation in the decisions file: named tools
  per agent only, every pre-approved call on a tainted run audit-logged, flagged in the run summary to the owner.
- **Accepted risk (recorded).** A poisoned document, GitHub issue or third-party knowledge result read during an
  unattended run can steer a pre-approved side-effecting tool (for example a comment or push) without a human in
  the loop. The owner accepts this. The register requires the mitigations below as **mandatory**, not optional:
  1. an ADR amending ADR-006 written and accepted before build;
  2. an audit record for **every** pre-approved call on a tainted run (run id, agent id, tool name, argument digest,
     taint source ids, time);
  3. an owner-visible run summary flag listing those calls (UX-AG-07);
  4. pre-approval limited to named tools of one agent, never a class or wildcard (SEC-AG-04).
- **Correction.** As above, plus a test fixture with quarantined context (SEC-AG-05).
- **Verification.** SEC-AG-05 acceptance tests; ADR linked from ADR-006.

### AG-121 (P1): unattended runs would execute on a stored principal
- **Evidence.** Tasks run from the stored spec (`queue.py:519-541`); only approve and retry refresh capabilities
  (`_regranted`, `agent_tasks.py:342-351`); team scope is never refreshed (AG-102). Today the 24 h `run_at` horizon
  bounds staleness; a schedule removes that bound.
- **Decision.** R9 plus D-4; the discovery recommendation (E2) was to re-validate grants and team scope at every
  fire.
- **Impact.** A months-old schedule could run with capabilities, plan, Engineer consent or team membership that
  have since been revoked.
- **Correction.** At every occurrence, build the turn fresh from the current principal (SEC-AG-03), never from a
  stored grant; refuse with a recorded reason.
- **Verification.** SEC-AG-03 tests: revoke capability, downgrade plan, withdraw consent, delete agent, remove
  member; each refuses the next occurrence.

### AG-122 (P1): no team-owned agents
- **Evidence.** Every custom-agent statement carries `owner_id` (`postgres_custom_agents.py:27-42`); "there is no
  sharing in this version" (`api/agents.py:24-26`); limit 20 per owner (`postgres_custom_agents.py:97-104`); no
  workspace column in `0036_custom_agents.py`. Team roles exist (`domain/tenancy.py:64-67`) but agents do not read
  them.
- **Decision.** R13 (shared team agents in this release; owner chose against the recommendation to defer) and R13a
  (team-owned; only admins create/edit/delete/schedule/pre-approve; members run under their own scope with D-4
  rechecks; unattended runs use team data only; billed to the team; survives author leaving). Resolves E7.
- **Correction.** Add workspace ownership to custom agents (migration with downgrade; a check that exactly one of
  owner user or owner workspace is set); role checks from tenancy; resolution of a team agent in `to_turn` only
  for current members; billing and caps from the team workspace; trust channel of the instruction per the ADR
  (SEC-AG-07); limits per team plan.
- **Verification.** BR-AG-09 to BR-AG-11, DATA-AG-06 tests; real-Postgres adapter tests.

### AG-123 (P2): team removal, leave and team delete do not cancel the member's team-scoped tasks
- **Evidence.** `tenancy/service.py:212-225` (`remove`) and `:227-234` (`leave`) update membership, audit and revoke
  invites; neither touches agent tasks. `delete_team` at `:263` likewise. `workspaces.py:157-160` is the route.
- **Decision.** D-4 (cancel at removal; this is the first half, AG-102 is the recheck half).
- **Impact.** With AG-102 fixed the work would be refused at start, so the residual effect is pending tasks that
  linger and a member not told why; P2.
- **Correction.** A hook from tenancy (port, not an import of the queue) that cancels the member's team-scoped
  pending tasks with `membership_ended` and sends one notification.
- **Verification.** FR-AG-04 tests for remove, leave and team delete.

### AG-124 (P1, owner step): no Celery worker or beat on Railway
- **Evidence.** Storage audit ST-002 (same date; decisions file "Not decided here"). Durable trigger delivery is
  drained by beat every 60 s (`celery_app.py:186-190`); purges run from beat (`scripts/run_retention_now.py`
  header).
- **Impact.** On the production target, schedules would never fire, outbox-delivered triggers would never be
  delivered, and the R12 purge would never run.
- **Correction.** Owner deploys worker and beat services on Railway; then a staging smoke occurrence.
- **Verification.** Railway shows both services healthy; a staging schedule fires (NFR-AG-05).

### AG-125 (P1): no per-agent page for schedules, triggers and pre-approvals
- **Evidence.** The client has a custom-agents list and edit page (`features/agents/presentation/custom_agents_page.dart`)
  but no per-agent detail page; `features/automations/` is connectors and is hidden (R7).
- **Decision.** R7: Automations stays hidden; recurring and triggered runs are managed from each agent's own page.
- **Correction.** A per-agent page (custom, team, and the Engineer/analyst built-ins the user may schedule) with
  schedules, triggers, pre-approved tools, recent runs, auto-pause state and team-role gating (UX-AG-01 to UX-AG-07).
- **Verification.** Widget tests per state; `flutter analyze` clean; manual device check.

### AG-126 (P2): no plan quotas for agent resources
- **Evidence.** `domain/plans.py:46` (`PlanLimits`) has no field for active schedules/triggers, run-history size or
  team agents.
- **Decision.** R9b (cap on active schedules/triggers), R20 (plan quotas on everything, including run history),
  R13a (team billing).
- **Correction.** Plan fields and enforcement at creation (409 `plan_limit`); run-history quota coordinated with the
  Storage plan.
- **Verification.** BR-AG-04 and DATA-AG-04 tests.

### AG-127 (P2, cross-reference Tools): tool caps not shared with unattended runs
- **Evidence.** The caps themselves are a Tools-audit item (R15: 2 of 4 concurrent tool slots per user; per-plan
  daily caps on `web_search` and `fetch_url`). Unattended runs do not exist yet, so nothing charges them.
- **Correction.** When the Tools work lands, charge unattended occurrences to the same counters (to the team
  workspace for team agents, BR-AG-11).
- **Verification.** NFR-AG-04 test.

### AG-128 (P3): signed webhook trigger source is to be documented, and is not
- **Evidence.** No design document under `docs/` for a generic signed webhook trigger.
- **Decision.** R9a: documented only, not built.
- **Correction.** A short design note (signature scheme, secret rotation, replay window, rate limit) in the
  unattended-agents ADR or beside it.

### AG-129 (P2, needs a decision): stop-all's effect on schedules and triggers is undecided
- **Evidence.** D-5 lists what stop-all cancels; schedules and triggers did not exist when it was asked.
- **Impact.** Without a rule, the next occurrence starts new work right after "stop everything".
- **Open question OQ-AG-1 for the owner.** Should stop-all also pause the caller's schedules and triggers?
  Recommendation: yes, pause those of agents the caller owns (not team agents they only run), report counts, and
  require an explicit resume per agent. Not decided in this pass.

### AG-130 (P1, process): no ADR for unattended and team-owned agents, nor for the taint exception
- **Evidence.** `docs/architecture/` ends at two files numbered 073 (`073-field-encryption-...md`,
  `073-remote-control-pairing.md`); no ADR covers schedules, triggers that start runs, pre-approvals or team
  agents. The decisions file lists both ADRs under "should be persisted (not done in DISCOVER)".
- **Impact.** AG-116 to AG-122 have no agreed design; ADR-039 to 042 and ADR-006 would be silently contradicted.
- **Correction.** Renumber one of the 073 ADRs, then write (a) the unattended and team-owned agents ADR amending
  ADR-039 to 042 and (b) the R9c-taint ADR amending ADR-006.
- **Verification.** Both ADRs merged with status Accepted (or Proposed with owner sign-off) before WP-AG-04 starts.

---

## Accepted risks (owner: product owner)

| Risk | From | Mitigation this register requires |
|---|---|---|
| Pre-approved tools run on tainted unattended runs | R9c-taint, AG-120 | ADR amending ADR-006 before build; audit record for every such call; owner-visible flag in the run summary; named tools per agent only |

## Open questions

| ID | Question | Recommendation | Blocks |
|---|---|---|---|
| OQ-AG-1 | Does stop-all pause schedules and triggers? | Yes, owned agents only, explicit resume | FR-AG-12, AG-129 |
| OQ-AG-2 | Does a `refused` occurrence count toward auto-pause? | Yes | BR-AG-06 detail (ADR) |
| OQ-AG-3 | Which events from "task/run finished or failed" may re-trigger the same agent? | Exclude same-agent self-trigger | AG-117 loop guard (ADR) |

## Resolved discovery questions

| Discovery Q | Resolved by |
|---|---|
| E1 stop-all scope | D-5 |
| E2 recurring and triggered runs | R9, R9a, R9b, R9c |
| E3 personas on `/agents/tasks` | R10 |
| E4 operator visibility | R11 |
| E5 run retention | R12 |
| E6 team leave | D-4 |
| E7 sharing custom agents | R13, R13a |
