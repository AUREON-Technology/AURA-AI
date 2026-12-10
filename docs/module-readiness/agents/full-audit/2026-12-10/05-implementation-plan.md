# Agents module: implementation plan (2026-12-10)

Decisions: [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).
Gap IDs: [`04-gap-and-risk-register.md`](04-gap-and-risk-register.md). Requirement IDs:
[`03-requirements-and-acceptance-criteria.md`](03-requirements-and-acceptance-criteria.md).

This is a plan only (DISCOVER mode). **File lists are estimates** from reading the code; the implementer confirms
them. Migration numbers are estimates: the newest revision on `main` at `a4db16dd` is
`0050_engineer_runs_created_index.py`, so new ones start at 0051 unless something merges first.

Rules that apply to every package (from `CLAUDE.md`):
- Hexagonal layering: new entities in `domain/`, protocols in `ports/`, Postgres and in-memory adapters in
  `adapters/`, wiring only in `container.py`. `tests/architecture` must stay green.
- Every new storage port gets a real in-memory adapter, so the default `pytest` run needs no infrastructure.
- **Schema changes are Alembic migrations with a working `downgrade()`**, and each adapter is tested against a real
  Postgres built with `alembic upgrade head` (`tests/postgres_migrations.py`); the migration round-trip test
  (`tests/load/test_migration_roundtrip_postgres.py`) must pass.
- `AIKernel` stays the only execution path: an occurrence becomes an ordinary agent task.
- Local suites are the verification until a Backend/Client CI run actually executes; say so in each PR.
- Nothing is "done" without the evidence its acceptance criteria name.

Size: S (days), M (one to two weeks), L (several weeks), for one engineer familiar with the code.

## Dependency order

```
WP-AG-01 ADRs ───────────────┬──> WP-AG-07 Schedules ──> WP-AG-08 Triggers ──┐
WP-AG-02 Stop-all (D-5) ─────┤                                              ├──> WP-AG-12 Client page ──> WP-AG-13 Staging evidence
WP-AG-03 Team scope (D-4) ───┼──> WP-AG-10 Team agents ─────────────────────┤
WP-AG-04 Task-state CAS ─────┤                                              │
WP-AG-05 Personas + notify ──┤    WP-AG-09 Pre-approvals + taint ───────────┤
WP-AG-06 Worker/beat (owner) ┘    WP-AG-11 Plan caps + shared tool caps ────┘
```

WP-AG-02 to WP-AG-05 do not depend on the ADRs and can start now.

---

## Release blockers

### WP-AG-01: ADRs for unattended and team-owned agents, and for the taint exception (S)
- **Linked.** AG-130, AG-120, AG-128, AG-129 (OQ-AG-1), OQ-AG-2, OQ-AG-3; SEC-AG-04, SEC-AG-05, SEC-AG-07; R9 to R9c-taint,
  R13, R13a.
- **Files (estimated).** Renumber one of the two `docs/architecture/073-*.md`; new
  `docs/architecture/0NN-unattended-and-team-agents.md` (amends ADR-039 to 042; covers schedules, triggers, event
  sources, guardrails, pre-approvals, principal re-derivation, team ownership, the trust channel of a team agent's
  instruction, loop guard for run-finished triggers, signed-webhook design note); new
  `docs/architecture/0NN-preapproval-on-tainted-runs.md` (amends ADR-006; states the accepted risk and the four
  mandatory mitigations); a back-link added to ADR-006.
- **Dependencies.** Owner answers to OQ-AG-1 to OQ-AG-3.
- **Migrations.** None.
- **Acceptance.** Both ADRs merged and signed off by the owner; each names its tests; ADR-006 links to the
  exception.
- **Test strategy.** Review only.
- **Blocks production.** Yes: WP-AG-07 to WP-AG-10 must not start without it.

### WP-AG-02: stop-all cancels everything pending, with per-kind counts (S)
- **Linked.** AG-101; FR-AG-03, UX-AG-05; D-5.
- **Files (estimated).** `aura_core/api/v3.py` (`stop_all_agents`, around 2974-3060); `aura_core/tasks/queue.py`
  (a `cancel_all_for(owner)` helper over `store.list_tasks` and `cancel`); `aura_core/tasks/store.py` if listing
  needs an index; client `features/engineering/presentation/run_history_page.dart` (counts in the result) and the
  matching repository; ARB files for the new strings; `tests/unit/test_stop_all.py`, new
  `tests/unit/test_stop_all_tasks.py`.
- **Dependencies.** None. Extend to schedules once OQ-AG-1 is decided (WP-AG-07).
- **Migrations.** None (task records are cache-only by decision).
- **Acceptance.** FR-AG-03 criteria (1) to (5).
- **Test strategy.** Unit tests with the in-memory queue and a `FrozenClock`; one cross-worker test with two queue
  instances sharing one in-memory cache; Flutter widget test for the counts.
- **Blocks production.** Yes (P1).

### WP-AG-03: team-scope recheck and cancel on membership end (S to M)
- **Linked.** AG-102, AG-123; SEC-AG-02, FR-AG-04; D-4.
- **Files (estimated).** `aura_core/api/agent_tasks.py` (approve and retry, next to `_regranted` at 342-351);
  `aura_core/tasks/queue.py` (dispatch path near 519-541); `aura_core/tasks/runner.py`; a membership-check port
  (`ports/`) implemented over tenancy; `aura_core/tenancy/service.py` (`remove` 212, `leave` 227, `delete_team` 263)
  calling a "membership ended" port, wired in `container.py`; notification kind for `membership_ended`; tests in
  `tests/unit/test_task_team_scope.py` (new) and `test_tenancy_*`.
- **Dependencies.** None.
- **Migrations.** None.
- **Acceptance.** SEC-AG-02 and FR-AG-04 criteria; a retrieval spy proves no team-scope query after removal.
- **Test strategy.** Unit tests over the in-memory tenancy store and queue; architecture tests confirm tenancy does
  not import the queue.
- **Blocks production.** Yes (P1).

### WP-AG-04: compare-and-set task transitions (S)
- **Linked.** AG-103, AG-111; FR-AG-02.
- **Files (estimated).** `aura_core/tasks/queue.py` (`requeue` 257-275, `_execute` 503-534); `aura_core/tasks/store.py`
  (`save_if`/`update` with expected status); `aura_core/api/agent_tasks.py` (409 on a moved status); client
  `features/engineering/data/agent_task_repository.dart` (`retry` sends `retry-<task>-<attempts>`).
- **Dependencies.** None.
- **Migrations.** None.
- **Acceptance.** FR-AG-02 criteria.
- **Test strategy.** Two queue instances sharing one in-memory cache; concurrent retries; cancel between read and
  write.
- **Blocks production.** Yes, as a prerequisite: unattended occurrences raise requeue and cancel traffic (P2 on its
  own).

### WP-AG-05: persona limits on tasks and notifications for every accepted kind (S)
- **Linked.** AG-105; BR-AG-02, FR-AG-11, UX-AG-02; R10, R8.
- **Files (estimated).** `aura_core/api/agent_tasks.py` (submit validation around 611-686); `aura_core/container.py`
  (notification hook at 2864-2878); `aura_core/domain/notifications.py`; client ARB files for generic wording;
  `tests/unit/test_task_notifications.py`, `test_agent_tasks.py`.
- **Dependencies.** None (team agents added to the allow-list in WP-AG-10).
- **Migrations.** None.
- **Acceptance.** BR-AG-02 (1) and (2); FR-AG-11; push payload contains no prompt or result text.
- **Test strategy.** Unit tests; existing push tests extended.
- **Blocks production.** Yes: unattended runs are invisible without it.

### WP-AG-06: Celery worker and beat on Railway (owner step)
- **Linked.** AG-124; NFR-AG-05; Storage ST-002.
- **Files.** None in this module (deployment configuration owned by the Storage plan).
- **Dependencies.** Owner access to Railway.
- **Migrations.** None.
- **Acceptance.** Worker and beat services healthy on Railway; a beat-driven job observed running (for example
  `drain-event-outbox` metrics moving).
- **Test strategy.** Staging observation, recorded in `docs/reports/`.
- **Blocks production.** Yes: schedules, durable triggers and purges do nothing without it.

### WP-AG-07: recurring schedules, guardrails and principal re-derivation (L)
- **Linked.** AG-116, AG-118 (interval, cap, skip, auto-pause), AG-121, AG-129; FR-AG-05, FR-AG-07, FR-AG-12,
  BR-AG-03 to BR-AG-06, SEC-AG-03, NFR-AG-01, NFR-AG-02; R9, R9b.
- **Files (estimated).** New `aura_core/domain/agent_schedules.py`; `aura_core/ports/agent_schedules.py`;
  `aura_core/adapters/postgres_agent_schedules.py` and an in-memory adapter; new `aura_core/api/agent_schedules.py`
  (CRUD, pause, resume) mounted in `v3.py`; a beat task in `tasks.py` and an entry in `celery_app.py`
  (`_beat_schedule`); `aura_core/tasks/models.py` (`origin`, `schedule_id`, `occurrence_at`); a principal builder
  that re-derives capabilities, plan, consent and membership at fire time (reusing `to_turn` / `admit_turn`);
  `aura_core/domain/plans.py` (`PlanLimits` cap field); stop-all extension per OQ-AG-1.
- **Dependencies.** WP-AG-01, WP-AG-02, WP-AG-03, WP-AG-04, WP-AG-05; WP-AG-06 for production.
- **Migrations.** `0051_agent_schedules` (estimated): `aura_agent_schedules` (owner user or owner workspace, agent
  ref, rule, time zone, state, consecutive failures, next due) and `aura_agent_schedule_occurrences` (unique
  `(schedule_id, due_at)` for exactly-once, outcome, reason). Downgrade drops both. Real-Postgres adapter test plus
  the round-trip test.
- **Acceptance.** FR-AG-05, FR-AG-07, BR-AG-03 to BR-AG-06, SEC-AG-03, NFR-AG-01.
- **Test strategy.** Unit tests with `FrozenClock` (due, skip after outage, auto-pause, reset); two beats racing on a
  real Postgres for the unique occurrence key; revocation matrix for SEC-AG-03; staging 24 h hourly run (NFR-AG-02).
- **Blocks production.** Yes (R9 is in the release).

### WP-AG-08: event-triggered runs (L)
- **Linked.** AG-117, AG-118 (rate limit, coalescing), AG-128; FR-AG-06, FR-AG-08, BR-AG-07, BR-AG-08, SEC-AG-06,
  NFR-AG-03; R9a.
- **Files (estimated).** `aura_core/domain/events.py` (new task/run finished and failed events);
  `aura_core/triggers/specs.py` (a subscription-matching spec family) and `triggers/engine.py`; event emission in
  `tasks/queue.py` `_finish` and the run recorder; new `aura_core/domain/agent_triggers.py`, port, Postgres and
  in-memory adapters; new `aura_core/api/agent_triggers.py`; a GitHub event intake route with signature check and
  delivery-id dedupe (placement per the ADR; reuse the GitHub connector's repository list for "connected
  repositories"); durable event types added to the outbox set in `container.py:170-187`; loop guard.
- **Dependencies.** WP-AG-01, WP-AG-07 (occurrence machinery, guardrails), WP-AG-06 for durable delivery in
  production.
- **Migrations.** `0052_agent_triggers` (estimated): `aura_agent_triggers` (agent ref, source, filter, state,
  window, counters) and `aura_agent_trigger_deliveries` (unique event id for dedupe). Downgrade drops both.
- **Acceptance.** FR-AG-06, FR-AG-08, BR-AG-07, BR-AG-08, SEC-AG-06, NFR-AG-03.
- **Test strategy.** Unit tests per source; coalescing with a frozen clock; signature and replay tests; outbox
  crash test; real-Postgres tests for dedupe; architecture test that the GitHub intake imports no vendor SDK at
  module scope.
- **Blocks production.** Yes (R9a is in the release).

### WP-AG-09: pre-approvals, unattended approval expiry and the taint safeguards (M)
- **Linked.** AG-119, AG-120; FR-AG-09, SEC-AG-04, SEC-AG-05, UX-AG-03, UX-AG-07; R9c, R9c-taint.
- **Files (estimated).** New `aura_core/domain/tool_preapprovals.py`, port, Postgres and in-memory adapters;
  `aura_core/tools/policy.py` or `policy_rules.py` (consult pre-approvals only when the task origin is unattended);
  `aura_core/execution/confirmations.py` (expiry from the next due time or 24 h); audit writes for every
  pre-approved call on a tainted run; run summary field `tainted_preapproved_calls` in the task result and run
  ledger; routes for managing pre-approvals in `agent_schedules.py` or a sibling.
- **Dependencies.** WP-AG-01 (taint ADR accepted), WP-AG-07.
- **Migrations.** `0053_tool_preapprovals` (estimated): `aura_tool_preapprovals` (agent ref, tool name, approved by,
  approved at, unique per agent and tool). Downgrade drops it.
- **Acceptance.** FR-AG-09, SEC-AG-04, SEC-AG-05 (with the quarantined-context fixture), UX-AG-03, UX-AG-07.
- **Test strategy.** Policy matrix tests: unattended vs interactive, tainted vs clean, pre-approved vs not; audit
  row assertions; real-Postgres adapter test.
- **Blocks production.** Yes; the R9c-taint accepted risk is conditional on these mitigations.

### WP-AG-10: team-owned agents (L)
- **Linked.** AG-122, AG-109 (If-Match, pulled forward), AG-108 (team edits audited); BR-AG-09 to BR-AG-11,
  SEC-AG-07, DATA-AG-06, DATA-AG-07, UX-AG-06; R13, R13a.
- **Files (estimated).** `aura_core/domain/custom_agents.py`; `aura_core/adapters/postgres_custom_agents.py`
  (statements gain workspace scope; limit per team plan); `aura_core/api/agents.py` (role checks via tenancy,
  `If-Match`); `aura_core/api/v3.py` `to_turn` (resolve a team agent only for current members; billing workspace);
  `aura_core/agents/custom.py`; `GET /agents` listing team agents; WP-AG-05 allow-list.
- **Dependencies.** WP-AG-01, WP-AG-03.
- **Migrations.** `0054_team_custom_agents` (estimated): add nullable `owner_workspace_id` to `aura_custom_agents`,
  make `owner_id` nullable, CHECK that exactly one is set, unique name per owning scope, keep the `engineer` CHECK.
  Downgrade must refuse (or move) team rows before restoring `owner_id NOT NULL`; the round-trip test must cover it.
- **Acceptance.** BR-AG-09 to BR-AG-11, DATA-AG-06, DATA-AG-07; author leaves and the agent keeps running.
- **Test strategy.** Role matrix tests; tenancy fixtures; real-Postgres tests for the CHECK and the per-scope name
  index; erasure of the author leaves team agents intact.
- **Blocks production.** Yes (R13 is in the release).

### WP-AG-11: plan caps for schedules and triggers, and shared tool caps (S to M)
- **Linked.** AG-126 (schedule/trigger cap part), AG-127; BR-AG-04, NFR-AG-04; R9b, R15, R20.
- **Files (estimated).** `aura_core/domain/plans.py` (`PlanLimits`); the schedule and trigger services; the Tools
  module's cap counters (owned by the Tools plan) charged with the run's billing workspace.
- **Dependencies.** WP-AG-07, WP-AG-08; the Tools plan's R15 work.
- **Migrations.** None expected (plan limits are data in code or config); confirm with the Storage plan.
- **Acceptance.** BR-AG-04, NFR-AG-04.
- **Test strategy.** Unit tests at the cap boundary; shared-counter test with one interactive and one unattended run.
- **Blocks production.** Yes (R9b is a decided guardrail).

### WP-AG-12: per-agent page in the client (M to L)
- **Linked.** AG-125, AG-113; UX-AG-01 to UX-AG-07; R7, R8, R9c, R13a, D-5.
- **Files (estimated).** New `aura_client/lib/features/agents/presentation/agent_detail_page.dart` and sections for
  schedules, triggers, pre-approvals and recent runs; repositories under `features/agents/data/`; router entries in
  `core/routing/router.dart`; a kill-switch entry reachable outside Engineer paths; ARB strings in every shipped
  locale; design-system components only.
- **Dependencies.** APIs from WP-AG-02, WP-AG-07 to WP-AG-10.
- **Migrations.** None.
- **Acceptance.** UX-AG-01 to UX-AG-07; Automations route still unreachable.
- **Test strategy.** Widget tests for every state and both team roles; `flutter analyze` and `flutter test` with
  counts quoted; a manual device run as a non-Engineer user (settles AG-113).
- **Blocks production.** Yes.

### WP-AG-13: staging evidence run (M)
- **Linked.** AG-115, NFR-AG-07, NFR-AG-02, NFR-AG-03; release gate G5.
- **Files (estimated).** A script under `deploy/scripts/` or `scripts/` that drives the scenarios and writes a report
  to `docs/reports/`.
- **Scenarios.** Existing: submit, run, approve and resume, cancel, a deploy mid-task and recovery, cross-worker
  cancel, background delegation, stop-all with a scheduled task on another worker. New: an hourly schedule over
  24 h, a skipped occurrence during a beat outage, auto-pause after three failures, a GitHub-triggered coalesced
  run, a tainted run with a pre-approved call (audit row and flag present), a member removed mid-schedule, a team
  agent surviving its author.
- **Dependencies.** All release-blocker packages above; WP-AG-06.
- **Acceptance.** Committed report with task ids, statuses and timings for every scenario.
- **Blocks production.** Yes (standing rule: built is not proven).

---

## Before GA

### WP-AG-14: audit trail for agent definitions, schedules and task actions (S)
- **Linked.** AG-108; DATA-AG-02.
- **Files (estimated).** `aura_core/api/agents.py`, `api/agent_tasks.py`, `api/agent_runs.py`, the new schedule,
  trigger and pre-approval routes; reuse `_audit_control`'s pattern (`v3.py:3037-3050`).
- **Dependencies.** None for existing routes; new routes as they land (do it in WP-AG-07 to WP-AG-10 where possible).
- **Migrations.** None (existing audit sink).
- **Acceptance.** DATA-AG-02.
- **Test strategy.** Unit tests asserting audit rows and the absence of instruction text.
- **Blocks production.** No, but strongly recommended at release because team agents are edited by several admins.

### WP-AG-15: 90-day run-ledger retention and run-history quota (S)
- **Linked.** AG-112, AG-126 (run-history part); DATA-AG-01, DATA-AG-04, UX-AG-08; R12, R20.
- **Files (estimated).** Retention task in `tasks.py` (`_run_retention_purge`), `scripts/run_retention_now.py`,
  `aura_core/adapters/postgres_engineer_runs.py` (purge statement for `aura_agent_runs`), settings for the period;
  client copy.
- **Dependencies.** WP-AG-06; the Storage plan's quota model.
- **Migrations.** `0055_agent_runs_created_index` (estimated, only if no suitable index on `aura_agent_runs.created_at`
  exists; `0050` indexed `aura_engineer_runs`, a different table). Downgrade drops the index.
- **Acceptance.** DATA-AG-01, DATA-AG-04.
- **Test strategy.** Real-Postgres purge test (89 vs 91 days); erasure test.
- **Blocks production.** No.

### WP-AG-16: operator metadata view and per-run content consent (M)
- **Linked.** AG-106; SEC-AG-08; R11.
- **Files (estimated).** New admin route in `aura_core/api/` (metadata only); per-run consent record and the app
  control that grants it; new console page under `aura_admin/app/(console)/agents/`; Playwright spec against the
  mock gateway.
- **Dependencies.** WP-AG-07 and WP-AG-08 (schedule and trigger metadata included).
- **Migrations.** `0056_run_support_consent` (estimated) if consent is stored durably. Downgrade drops it.
- **Acceptance.** SEC-AG-08; Admin CI typecheck, lint, build and e2e green.
- **Test strategy.** Backend test that no content field leaves without consent; Playwright.
- **Blocks production.** No.

### WP-AG-17: reconcile orphaned runs (S)
- **Linked.** AG-104; FR-AG-10.
- **Files (estimated).** `aura_core/api/agent_runs.py`, `v3.py:3437-3500`, optionally a beat sweep.
- **Dependencies.** None (sweep needs WP-AG-06).
- **Migrations.** None.
- **Acceptance.** FR-AG-10.
- **Blocks production.** No.

### WP-AG-18: Windows parity for the recovery-defaults test (S; owned by the Engineer audit)
- **Linked.** AG-107.
- **Action.** Reproduce on Linux; root-cause the empty observation list on Windows under KAN-208.
- **Blocks production.** No, unless it also fails on Linux.

---

## After launch

### WP-AG-19: hygiene
- AG-110: give cancel routes a write rate-limit budget.
- AG-109: `If-Match` for personal agents, if not already done in WP-AG-10.
- NFR-AG-06: Grafana panels and alerts for occurrences fired, skipped, coalesced, auto-paused and refused.
- AG-128: if the owner later decides to build the signed webhook source, start from the design note in WP-AG-01.

---

## Migration summary (estimated)

| Revision | Package | Creates or changes | Downgrade |
|---|---|---|---|
| 0051 | WP-AG-07 | `aura_agent_schedules`, `aura_agent_schedule_occurrences` | drop both |
| 0052 | WP-AG-08 | `aura_agent_triggers`, `aura_agent_trigger_deliveries` | drop both |
| 0053 | WP-AG-09 | `aura_tool_preapprovals` | drop |
| 0054 | WP-AG-10 | `aura_custom_agents`: `owner_workspace_id`, nullable `owner_id`, one-owner CHECK, per-scope name index | refuse or move team rows, then restore |
| 0055 | WP-AG-15 | index on `aura_agent_runs(created_at)` if missing | drop index |
| 0056 | WP-AG-16 | support consent records, if durable | drop |

Each one needs a real-Postgres adapter test and must pass the migration round-trip test, which requires every
revision after 0016 to restore its parent's schema exactly. Erasure and export (R21) must be extended for every new
table that holds user-linked rows.
