# Agents Release Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: use `superpowers:subagent-driven-development` or
> `superpowers:executing-plans`. Work one task at a time; steps use checkbox (`- [ ]`) syntax.

**Goal:** close the open Agents work packages (Jira KAN-278 to KAN-296) without two changes colliding.

**Architecture:** unattended runs are ordinary agent tasks in the existing queue, executed only by `AIKernel`.
Schedules and triggers only *create* tasks. New storage follows ports and adapters, with Alembic migrations.

**Tech stack:** Python 3.11 / FastAPI / Postgres / Redis / Celery; Flutter (Riverpod); Next.js console.

**Spec:** `docs/module-readiness/agents/full-audit/2026-12-10/` (`03-requirements-and-acceptance-criteria.md`,
`05-implementation-plan.md`) and `docs/module-readiness/four-module-audit/2026-12-10/02-business-interview-and-decisions.md`.
Read the requirement IDs a task names before starting it. Checked against `main` at `edfdf1a` (2026-12-23).

## Global Constraints

- One task = one branch from the latest `main` = one PR. Large tasks give the PR list in their section.
- Only one open PR at a time may add an Alembic migration. The newest revision at writing is `0068`; take the next
  free number when you start, and give every migration a working `downgrade()`.
- Before the first migration, check the state of PR 571 (it also changes the schema).
- Do not run two tasks in parallel if both edit `api/agent_tasks.py`, `api/v3.py`, `tasks/queue.py` or `container.py`.
- `domain/` and `ports/` import the standard library only. Every new store has a real in-memory adapter and a
  Postgres adapter; wiring only in `container.py`. No DDL in `aura_core`.
- Every new route: owner-scoped (team-scoped for team agents), another owner's id answers 404, service keys refused,
  and one `AuditEvent` per change with ids and field names only, never instruction or prompt text.
- Tests assert behaviour, use the in-memory adapters, and use `FrozenClock` for time.
- Built is not proven. Nothing is release-done until KAN-290 covers it.

**Checks to run before every PR**, quoting the counts in the PR body:

```bash
cd aura_backend && pytest && TESTING=True python -m unittest discover -p "test_*.py" && pytest tests/architecture -q
```

```bash
cd aura_client && flutter pub get && dart run build_runner build --delete-conflicting-outputs && flutter analyze && flutter test
```

A change to a Postgres adapter also needs its real-Postgres test (`tests/postgres_migrations.py`) and
`pytest tests/load/test_migration_roundtrip_postgres.py -m load`.

## Review Focus

- Two Celery beats or two gateway workers see the same due schedule: exactly one task (test in Task 8).
- A stored spec outlives a revoked capability, plan or membership: the occurrence is refused (Task 8).
- A client that omits `persona` after Task 1: clear 422 with a stable code, including an offline outbox entry
  queued before the update (Task 1).
- A tainted unattended run with no pre-approval: it pauses, it never executes (Task 8).
- A webhook delivery replayed or unsigned: nothing is created (Task 9).

## Order

| Wave | Tasks in order | Blocked by |
|---|---|---|
| 0 | 1 (KAN-282), 2 (KAN-281); 3 (KAN-278) in parallel | none |
| 1 | 4 (KAN-296), 5 (KAN-291), 6 (KAN-294), 7 (KAN-292) | wave 0 |
| 2 | 8 (KAN-284) | 1, 2, 3 |
| 3 | 9 (KAN-285) | 8 |
| 4 | 10 (KAN-287) | 3; may run beside 9 only if no shared file is open |
| 5 | 11 (KAN-288) | 8, 9 |
| 6 | 12 (KAN-289), 13 (KAN-293) | 8 to 10 |
| 7 | 14 (KAN-290) | all above |
| any | 15 (KAN-295) | a Windows host |

Not in this plan because they are assigned to someone else: KAN-140 (latency report) and KAN-150 (signed-in live run).

---

### Task 1: Persona limit on task submission (KAN-282, part 2)

The code already exists and was reviewed in PR 600, but it was merged into another branch and never reached `main`.

**Files:** `aura_backend/aura_core/api/agent_tasks.py`; `tests/unit/_task_personas.py` (new);
`tests/security/test_idor.py` and the task tests PR 600 touched.

**Produces:** `POST /agents/tasks` accepts only `engineer`, `analyst` and the caller's custom agents (BR-AG-02).
Anything else: 422 `persona_not_accepted`; another person's custom agent: 404.

- [ ] Fetch the commits: `git fetch origin pull/600/head`
- [ ] Cherry-pick in order `a3097a24`, `1882774a`, `d30be4bd`. Resolve conflicts keeping `main`'s newer code.
- [ ] Confirm every app submit still sends a persona: `describe_task_page.dart`, `new_project_page.dart` and
      `agent_tasks_page.dart` send `analyst`. In `agent_task_outbox.dart`, an entry with `persona == null` saved by an
      old build would now get 422: send `analyst` for it and add a test in `test/` asserting that.
- [ ] Run the backend checks and the client checks. Tests added after PR 600 that submit without a persona will
      fail with 422: give them one through `_task_personas.py`.
- [ ] PR body states the behaviour change (omitting `persona` is now 422).

### Task 2: Idempotent retry from the app (KAN-281)

**Files:** `aura_client/lib/features/engineering/data/agent_task_repository.dart`;
`lib/features/engineering/presentation/agent_task_detail_page.dart:439`; test beside the existing repository tests.

**Consumes:** `POST /agents/tasks/{id}/retry` already accepts `client_request_id` / `Idempotency-Key`.
**Produces:** `Future<AgentTask> retry(String id, {required int attempts})`.

- [ ] Failing test: `retry('t1', attempts: 2)` sends body `client_request_id: 'retry-t1-2'` and the same value as
      the `Idempotency-Key` header. Follow the shape of `approveCalls` in the same file.
- [ ] Implement it, add `attempts` to the client `AgentTask` model if it is not parsed yet, update the caller.
- [ ] Failing-then-passing widget test: tapping retry twice on the same attempt reuses the key.
- [ ] Client checks, commit, PR.

### Task 3: ADR for unattended and team-owned agents (KAN-278)

The taint half is done: ADR-077 is accepted and linked from ADR-006. Do not rewrite it.

**Files:** new `docs/architecture/0NN-unattended-and-team-agents.md` (next free number, 087 at writing);
renumber one of the two `073-*.md` and fix every link to it.

- [ ] Write the ADR. It amends ADR-039 to 042 and must decide: schedules; triggers and event sources (BR-AG-08);
      guardrails (BR-AG-03 to 07); pre-approvals (by reference to ADR-077); principal re-derivation (SEC-AG-03);
      team ownership (BR-AG-09 to 11); the trust channel of a team agent's instruction (SEC-AG-07); loop guard for
      run-finished triggers; signed-webhook design note (documented only).
- [ ] Record the answers: stop-all pauses the caller's own schedules and triggers, not team ones (decision F-4).
- [ ] Ask the owner the two still open, proposing: a `refused` occurrence counts toward auto-pause (OQ-AG-2);
      an agent's own run events never re-trigger it (OQ-AG-3).
- [ ] Each decision names the test that will prove it. Run `grep -rn "073-" docs aura_backend` to check links.
- [ ] PR; the owner's sign-off is the acceptance. Tasks 8 to 10 must not start before it.

### Task 4: Hygiene (KAN-296)

**Files:** `api/agent_tasks.py` (`cancel_task`), `api/agent_runs.py` (`cancel_run`), `api/v3.py`
(`cancel_subtask`), `api/agents.py` (`update_agent`, `configure_agent`).

- [ ] Failing tests: with the `read` budget exhausted, all three cancel routes still answer; with the `write`
      budget exhausted they answer 429.
- [ ] Change the three routes to `enforce_rate_limit(request, caller, "write")` (add it to `cancel_subtask` if absent).
- [ ] Failing tests (DATA-AG-07): two `PATCH`es carrying the same `If-Match: <updated_at>` give one 200 and one 409;
      a request without the header behaves as today (old clients).
- [ ] Implement the check in the store's update (compare-and-set in both adapters), not read-then-write in the route.
- [ ] Real-Postgres test for the adapter, checks, PR.

Grafana panels (NFR-AG-06) need the schedule metrics: they are a step of Task 8, not of this task.

### Task 5: Audit the existing agent routes (KAN-291)

Task submit, cancel, approve, retry, plan actions and follow-up are **already** audited by `_audit` in
`agent_tasks.py`. What is missing is agent definitions and run cancel.

**Files:** `api/agents.py`, `api/agent_runs.py`; new `tests/unit/test_agent_audit.py`.

- [ ] Failing test: create, patch, put config, delete and clone each record exactly one `AuditEvent` with actions
      `agents.create`, `agents.update`, `agents.configure`, `agents.delete`, `agents.clone`, detail = agent id and
      changed field names; the instruction text appears nowhere in the event.
- [ ] Failing test: run cancel records `agents.run_cancel` with the run id (both the live and the orphaned path).
- [ ] Implement, reusing `_audit`'s rule: a failed audit write is logged and never blocks the action.
- [ ] Checks, PR.

### Task 6: Orphaned runs read as terminal (KAN-294, FR-AG-10)

Today only *cancel* closes a stale run. Reads must report it terminal too.

**Files:** `api/agent_runs.py`; `api/v3.py` (`get_agent_run`, `list_agent_runs`); `tests/unit/` run tests.

**Produces:** `async def reconcile_run(run: AgentRun, *, now: datetime, live_here: bool) -> AgentRun` in
`api/agent_runs.py`: returns the run unchanged unless it is `running`, not live here, and older than `STALE_RUN_S`;
then saves and returns it as `cancelled`, `stop_reason="orphaned"`.

- [ ] Failing tests: a stale row reads `terminal: true` from `/agents/runs/{id}/status`, `/logs`, the run detail and
      the list; a fresh row and a live-here row stay `running`.
- [ ] Implement, and make `cancel_run` use the same function.
- [ ] Checks, PR.

### Task 7: 90-day run retention (KAN-292, DATA-AG-01 and 04)

**Files:** `ports/coding.py` (`AgentRunStore`), `adapters/postgres_engineer_runs.py` and the in-memory adapter,
`aura_backend/tasks.py` (`_run_retention_purge`), `config/settings.py`; app copy on `run_history_page.dart` and ARB files.

**Produces:** `async def purge_runs_before(self, cutoff: datetime) -> int` (deletes `aura_agent_runs` rows and
their steps); setting `agent_run_retention_days`, default 90, `0` keeps.

- [ ] Failing real-Postgres test: rows aged 89 and 91 days; only the 91-day run and its steps are removed.
- [ ] Implement in both adapters; call it from `_run_retention_purge` and add `runs_purged` to its result.
- [ ] Test that user erasure still removes all of a user's runs at once.
- [ ] Add a migration for an index on `aura_agent_runs.created_at` only if none exists.
- [ ] UX-AG-08: state "task records 7 days, run history 90 days" in every shipped locale.
- [ ] **Stop and ask the owner:** the per-plan run-history quota (DATA-AG-04) has no defined behaviour (purge or
      refuse) and no figures. Do not invent them; ship the 90-day limit and leave the ticket open for the quota.

### Task 8: Recurring schedules and the unattended runner (KAN-284)

Also takes what closing KAN-286 left uncovered: the unattended pause, push, expiry and the run-summary flag.
Requirements: FR-AG-05, 07, 09, 11, 12; BR-AG-03, 05, 06; SEC-AG-03, 05; NFR-AG-01; ADR-077.

**Files (new):** `domain/agent_schedules.py`, `ports/agent_schedules.py`, `adapters/agent_schedules.py` (in-memory),
`adapters/postgres_agent_schedules.py`, `api/agent_schedules.py`, one migration.
**Files (changed):** `tasks/models.py`, `tasks/runner.py`, `api/v3.py`, `container.py`, `tasks.py`, `celery_app.py`.

**Produces (Tasks 9, 11, 12, 13 use these):**
- `AgentTask.origin: str | None` (`"schedule"` / `"trigger"`), `source_id: str | None`,
  `occurrence_at: datetime | None`.
- Tables `aura_agent_schedules` and `aura_agent_schedule_occurrences`, unique `(schedule_id, due_at)`.
- `async def fire_occurrence(*, agent_ref, owner, origin, source_id, occurrence_at, prompt, context) -> AgentTask`,
  the only path that creates an unattended task and the only caller that sets `ToolContext.unattended=True`.

Five PRs, in this order:

**8a. Model and store (migration)**
- [ ] Failing tests: interval under 60 minutes refused, including calendar rules whose shortest gap is under it;
      `next_due` across a DST change in the schedule's time zone.
- [ ] Failing real-Postgres test: two concurrent claims of one `(schedule_id, due_at)` give one winner.
- [ ] Implement domain, port, both adapters, migration; add the tables to erasure, export and the owner-table registry.

**8b. API**
- [ ] Failing tests: CRUD, pause and resume round-trip; 422 under 60 minutes; another owner 404; service key
      refused; persona outside BR-AG-02 422; one audit event per change.
- [ ] Implement `/agents/{agent_id}/schedules`.

**8c. Firing (beat)**
- [ ] Failing tests with `FrozenClock`: due fires once; beat down across three due times gives zero catch-up runs
      and three `skipped: missed`; paused fires nothing.
- [ ] Failing tests (SEC-AG-03): revoke a capability, downgrade the plan, withdraw Engineer consent, delete the
      agent. Each next occurrence is `refused` with its own reason.
- [ ] Implement `fire_occurrence` (principal re-derived through `to_turn` and `admit_turn`; never from a stored
      spec), a beat task in `tasks.py` and its `_beat_schedule` entry on the `realtime` queue.

**8d. Guardrails, approval hold, stop-all**
- [ ] Failing tests: three failed or refused occurrences set `auto_paused` / `consecutive_failures` and send one
      push; success resets; cancelled does not count.
- [ ] Failing tests (FR-AG-09): a non-pre-approved confirm-gated call sets `awaiting_approval` with expiry at the
      next due time; after expiry the task reads `failed: approval_expired` and counts as a failure.
- [ ] Failing test (SEC-AG-05): quarantined document plus pre-approved tool runs, writes one audit row, and the run
      summary has `tainted_preapproved_calls >= 1`.
- [ ] Failing test (F-4): stop-all pauses the caller's schedules and reports `schedules_paused`.
- [ ] Architecture test: unattended runs reach tools only through `ExecutionEngine`.

**8e. Operability**
- [ ] Counters for fired, skipped, refused and auto-paused; a Grafana panel or alert that reads them.

### Task 9: Event-triggered runs (KAN-285)

Requirements: FR-AG-06, 08; BR-AG-07, 08; SEC-AG-06; NFR-AG-03.

**Consumes:** `fire_occurrence`, the auto-pause logic and stop-all pause from Task 8.
**Files (new):** `domain/agent_triggers.py`, port, both adapters, `api/agent_triggers.py`, one migration
(`aura_agent_triggers`, `aura_agent_trigger_deliveries` with a unique event id).
**Files (changed):** `domain/events.py`, `triggers/specs.py`, `triggers/engine.py`, `tasks/queue.py` (`_finish`),
`container.py` (durable event types for the outbox).

- [ ] **9a, store and API.** Tests: each source of BR-AG-08 subscribes; any other source 422; owner scoping; audit.
- [ ] **9b, internal events.** Tests per source (document added, task or run finished or failed, memory saved):
      match gives one occurrence, non-match none; ten events in one window give one occurrence with ten references;
      a paused trigger records `skipped: paused`; an agent never triggers itself.
- [ ] **9c, durability.** Test: event written, process stopped before dispatch; after restart exactly one occurrence.
- [ ] **9d, GitHub intake.** Tests: bad signature 401 and nothing created; replayed delivery creates no second
      occurrence; a repository the user has not connected is ignored; issue text arrives on the DATA channel and
      taints the run. No vendor SDK at module scope. No generic webhook route.
- [ ] Extend stop-all and the metrics (`coalesced`) to triggers.

### Task 10: Team-owned agents (KAN-287)

Requirements: BR-AG-09 to 11; SEC-AG-07; DATA-AG-05, 06; UX for it is Task 12.

**Files:** `domain/custom_agents.py`, `adapters/custom_agents.py`, `adapters/postgres_custom_agents.py`,
`api/agents.py`, `api/v3.py` (`to_turn`), one migration.

**Produces:** `aura_custom_agents.owner_workspace_id` (nullable), `owner_id` nullable, CHECK that exactly one is
set, unique name per owning scope. The downgrade must refuse while team rows exist.

- [ ] Failing real-Postgres tests for the CHECK and the per-scope name index; migration plus round trip.
- [ ] Failing role-matrix tests: member create, edit, delete, schedule, trigger, pre-approve give 403; member run
      succeeds under the member's own scope; a demoted admin loses rights on the next request; non-member 404.
- [ ] Failing tests: the author leaves or is erased and the agent, schedules and triggers remain.
- [ ] Failing test (DATA-AG-06): the team agent's unattended run retrieves only team documents.
- [ ] Failing test (BR-AG-11): metering rows carry the team workspace id.
- [ ] Implement; add team agents to the persona allow-list of Task 1; instruction trust channel as Task 3 decided.
- [ ] After merge, tell the owner of KAN-272 (team-agent tool scoping) that it is unblocked.

### Task 11: Plan cap for schedules and triggers (KAN-288, BR-AG-04, NFR-AG-04)

**Files:** `domain/plans.py`, the schedule and trigger services.
**Produces:** `PlanLimits.active_automations: int` (`0` = none named).

- [ ] **Ask the owner for the figures per plan first.** Do not invent them.
- [ ] Failing tests: one over the cap answers 409 `plan_limit` with the cap in the body; pausing or deleting one
      frees a place; counted per owning workspace; the value comes from `PlanLimits`.
- [ ] Tool daily caps already exist (`PlanLimits.tool_daily_calls`). Add only the proof: one interactive and one
      unattended run draw on the same counter.

### Task 12: Per-agent page in the app (KAN-289, UX-AG-01 to 07)

**Files:** new `aura_client/lib/features/agents/presentation/agent_detail_page.dart` and section widgets,
repositories under `features/agents/data/`, `core/routing/router.dart`, ARB files.

- [ ] **12a.** Repositories for schedules, triggers, pre-approvals and runs, with request-shape tests.
- [ ] **12b.** Page and schedules section: widget tests for loading, empty, error, populated, and
      `auto_paused: consecutive_failures` with a resume action.
- [ ] **12c.** Triggers and pre-approvals sections; team label; member controls disabled with a reason.
- [ ] **12d.** Approval card with expiry; approve uses a deterministic key; tainted-call flag in the run summary.
- [ ] **12e.** Stop-all reachable without Engineer entitlement, result lists the per-kind counts.
- [ ] Use `core/design_system` widgets. The Automations route stays unreachable. Check on a device as a
      non-Engineer user and record it.

### Task 13: Operator view and per-run consent (KAN-293, SEC-AG-08)

**Files:** new admin route in `aura_core/api/`, consent store plus one migration, app control, new page under
`aura_admin/app/(console)/`, Playwright spec.

- [ ] Failing test: without consent the response has no prompt, result, instruction or argument text (assert on the
      whole serialised body); with consent, only that run's content.
- [ ] Implement route and consent; console page showing state, timings, error kind, token counts, tool names.
- [ ] `cd aura_admin && npm run lint && npm run build && npm run test:e2e`.

### Task 14: Staging evidence (KAN-290, NFR-AG-02, 07)

**Files:** a script under `deploy/scripts/`, a dated report under `docs/reports/`.

- [ ] Before anything: confirm the Celery worker and beat are healthy and the live schema is at head.
- [ ] Script the scenarios: submit, run, approve and resume, cancel, deploy mid-task, cross-worker cancel,
      delegation, stop-all; an hourly schedule over 24 h; a skip during a beat outage; auto-pause after three
      failures; a coalesced GitHub run; a tainted pre-approved call; a member removed mid-schedule; a team agent
      surviving its author.
- [ ] Run with a test account. Report task ids, statuses, timings and the revision for every scenario. A scenario
      that did not run is listed as not run.

### Task 15: Windows recovery-defaults test (KAN-295)

**Files:** `tests/unit/test_agent_recovery_defaults.py`.

- [ ] On Windows run `pytest tests/unit/test_agent_recovery_defaults.py -v`. The failure reported was
      `assert [] == ['tests_failed', 'tests_passed']`.
- [ ] If it passes, record the revision and output in the ticket and close it.
- [ ] If it fails, find why no observation is recorded and fix the cause. Do not skip the test.
- [ ] Run it on Linux too.
