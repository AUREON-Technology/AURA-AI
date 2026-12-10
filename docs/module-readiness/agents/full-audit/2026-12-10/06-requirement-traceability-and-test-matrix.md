# Agents module: requirement traceability and test matrix (2026-12-10)

Requirements: [`03-requirements-and-acceptance-criteria.md`](03-requirements-and-acceptance-criteria.md). Gaps:
[`04-gap-and-risk-register.md`](04-gap-and-risk-register.md). Packages: [`05-implementation-plan.md`](05-implementation-plan.md).
Decisions: [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).

## Status vocabulary

| Status | Meaning |
|---|---|
| PASS (local) | Code read **and** a named test file passed in this pass's local Windows runs. Not CI, not staging; does not mean "proven" |
| PARTIAL | Part of the requirement is met with evidence; the rest is not |
| FAIL | The behaviour exists but contradicts the requirement (from code reading, or a test) |
| NOT BUILT | No code exists for it |
| UNDECIDED | Needs an owner decision first |
| UNVERIFIABLE | Could not be established in this pass; says what would settle it |

No requirement is PASS without a named passing test. No requirement is "proven": nothing ran on staging or
production (AG-115).

Local runs referenced below (see `00-executive-summary.md` for commands): **B1** 231 passed; **B2** 293 passed;
**B3** 263 passed, 1 failed; **B4** 120 passed; **FL** Flutter 52 passed.

## Matrix

### Business rules

| Req | Evidence | Status | Gap | Verification to close |
|---|---|---|---|---|
| BR-AG-01 | `api/agents.py:157-183`, `agents/custom.py:37-54`, `0036_custom_agents.py:33-46`; `test_custom_agents`, `test_agent_tool_integrity`, `test_custom_agent_policy_rules` (B1) | PASS (local); DB CHECK not exercised on real Postgres | none | Real-Postgres adapter test for the `engineer` CHECK and the 20-agent advisory lock |
| BR-AG-02 | `api/agent_tasks.py:611-686` accepts any persona | FAIL | AG-105 | WP-AG-05: 422 for `orchestrator`; 404 for another user's custom agent |
| BR-AG-03 | none | NOT BUILT | AG-118 | WP-AG-07: 59-minute rule refused, cron with a sub-hour gap refused |
| BR-AG-04 | `domain/plans.py:46` has no such field | NOT BUILT | AG-118, AG-126 | WP-AG-11: cap boundary test, 409 `plan_limit` |
| BR-AG-05 | none | NOT BUILT | AG-118 | WP-AG-07: beat stopped over three due times, zero catch-up runs |
| BR-AG-06 | none | NOT BUILT | AG-118 | WP-AG-07: three failures auto-pause, one push; success resets |
| BR-AG-07 | none | NOT BUILT | AG-118 | WP-AG-08: ten events, one coalesced occurrence |
| BR-AG-08 | `triggers/specs.py:73-86` (two internal specs, none starts a run) | NOT BUILT | AG-117, AG-128 | WP-AG-08: one test per source; 422 for mail/calendar; design note present |
| BR-AG-09 | `postgres_custom_agents.py:27-42` owner-only | NOT BUILT | AG-122 | WP-AG-10: role matrix |
| BR-AG-10 | none | NOT BUILT | AG-122 | WP-AG-10: author leaves, agent and schedules remain |
| BR-AG-11 | none | NOT BUILT | AG-122, AG-127 | WP-AG-10/11: metering rows carry the team workspace id |
| BR-AG-12 | `api/agent_tasks.py:876-955`; `test_task_retry`, `test_task_auto_retry` (B2) | PASS (local) | none | Staging retry scenario (WP-AG-13) |

### Functional

| Req | Evidence | Status | Gap | Verification to close |
|---|---|---|---|---|
| FR-AG-01 | `domain/agent_runs.py:109-134`, `api/agent_runs.py:163-188`; `test_agent_run_store`, `test_usage_and_run_history` (B1), `test_run_recording_writes`, `test_turn_runs_api` (B4) | PASS (local) for transitions; orphans not reconciled (see FR-AG-10) | AG-104 | Staging run ledger after a deploy |
| FR-AG-02 | `tasks/queue.py:257-275,503-534`, `tasks/store.py:88-89` (plain `save`) | FAIL (code reading; not reproduced) | AG-103, AG-111 | WP-AG-04: concurrent retries, one 202 and one 409; cancel at the edge honoured |
| FR-AG-03 | `api/v3.py:2974-3060` never calls `task_queue`; no test with a queued task | FAIL | AG-101 | WP-AG-02: future `run_at`, `awaiting_approval`, `plan_ready` all cancelled; counts in body |
| FR-AG-04 | `tenancy/service.py:212-234,263` touch no task | FAIL | AG-123 | WP-AG-03: remove, leave, team delete each cancel team-scoped tasks |
| FR-AG-05 | none (only one-shot `run_at` at most 24 h) | NOT BUILT | AG-116 | WP-AG-07: CRUD, pause, resume |
| FR-AG-06 | none | NOT BUILT | AG-117 | WP-AG-08: match, non-match, paused |
| FR-AG-07 | `tasks/models.py` has no `origin` | NOT BUILT | AG-116, AG-117 | WP-AG-07: occurrence task exposes `origin`; controls work on it |
| FR-AG-08 | no webhook receiver under `aura_core/api` | NOT BUILT | AG-117 | WP-AG-08: bad signature 401; replay creates nothing |
| FR-AG-09 | `execution/confirmations.py:188-262` per-call only | NOT BUILT | AG-119 | WP-AG-09: pre-approved runs, others pause, push, expire |
| FR-AG-10 | `STALE_RUN_S` used only in `cancel_run` (`api/agent_runs.py:47,176-184`) | FAIL | AG-104 | WP-AG-17: old `running` row reads terminal |
| FR-AG-11 | `container.py:2870-2878` early return; `test_task_notifications` (B2) covers Engineer and analyst only | FAIL | AG-105 | WP-AG-05: custom agent on `research_agent` produces `TASK_FINISHED` |
| FR-AG-12 | D-5 predates schedules | UNDECIDED | AG-129 (OQ-AG-1) | Owner decision, then a WP-AG-07 test |

### Security and tenancy

| Req | Evidence | Status | Gap | Verification to close |
|---|---|---|---|---|
| SEC-AG-01 | Existing routes owner-scoped: `api/agents.py:118-121,194-200`, `v3.py:830-832`, `_refuse_service_key` in stop-all; B1 and B2 green | PARTIAL: existing routes by code reading and green suites (individual cross-user assertions per route not enumerated); new routes not built | AG-116, AG-117, AG-119, AG-122 | Cross-user and service-key tests for every new route |
| SEC-AG-02 | `api/agent_tasks.py:342-351` re-intersects capabilities only; `kernel.py:1789,1831` no membership check | FAIL (code reading; not reproduced) | AG-102 | WP-AG-03: approve, retry, dispatch after removal all refused; no team-scope retrieval |
| SEC-AG-03 | Analogue exists for approve/retry (`_regranted`; `test_task_grants_refresh` in B2); nothing for unattended fires | NOT BUILT | AG-121 | WP-AG-07: revocation matrix (capability, plan, consent, agent deleted, member removed) |
| SEC-AG-04 | none | NOT BUILT | AG-119 | WP-AG-09: 422 for a tool the agent lacks; edit clears pre-approvals per ADR |
| SEC-AG-05 | ADR-006 and ADR-041 s.2 forbid it today; no ADR for the exception | NOT BUILT | AG-120, AG-130 | WP-AG-01 ADR; WP-AG-09 quarantined-context test: call runs, one audit row, summary flag |
| SEC-AG-06 | DATA channel and taint exist for retrieval and tool output (ADR-006); no trigger path | PARTIAL | AG-117 | WP-AG-08: GitHub-triggered run with issue text is tainted |
| SEC-AG-07 | `api/agents.py:24-26` no sharing; no ADR | NOT BUILT | AG-122, AG-130 | WP-AG-01 ADR section; WP-AG-10 tests per its decision |
| SEC-AG-08 | no admin route for runs or tasks; `aura_admin` has no page | NOT BUILT | AG-106 | WP-AG-16: no content without consent; Playwright |

### Non-functional

| Req | Evidence | Status | Gap | Verification to close |
|---|---|---|---|---|
| NFR-AG-01 | none | NOT BUILT | AG-116 | WP-AG-07: unique occurrence key on real Postgres; two racing beats |
| NFR-AG-02 | none | NOT BUILT | AG-116 | WP-AG-13: 24 h staging measurement |
| NFR-AG-03 | Outbox exists (`container.py:170-187`, drain `celery_app.py:186-190`); no trigger events in it | NOT BUILT | AG-117, AG-124 | WP-AG-08: crash between write and dispatch, exactly one occurrence |
| NFR-AG-04 | Caps are Tools scope (R15); unattended runs absent | NOT BUILT | AG-127 | WP-AG-11: shared counter test |
| NFR-AG-05 | Storage audit ST-002: no worker or beat on Railway (not re-checked live in this pass) | FAIL | AG-124 | WP-AG-06: services healthy, smoke occurrence fires |
| NFR-AG-06 | Queue gauges exist (`v3.py:4121-4128`); no occurrence metrics | NOT BUILT | none filed (After launch) | WP-AG-19: counters and a panel |
| NFR-AG-07 | ADR-039/040/041/043 "built, not proven"; no report | FAIL | AG-115 | WP-AG-13: committed staging report |

### Data and audit

| Req | Evidence | Status | Gap | Verification to close |
|---|---|---|---|---|
| DATA-AG-01 | Purge only by erasure (`postgres_engineer_runs.py:102-113`); `run_retention_now.py` excludes runs | FAIL | AG-112, AG-124 | WP-AG-15: real-Postgres 89 vs 91 days; erasure |
| DATA-AG-02 | Controls audited (`v3.py:3037-3050`; `test_agent_audit_remaining` in B3); agents, tasks, run cancel not audited | FAIL (partial coverage) | AG-108 | WP-AG-14: one audit row per action, no instruction text |
| DATA-AG-03 | No migrations for schedules, triggers, pre-approvals, team ownership | NOT BUILT | AG-116, AG-117, AG-119, AG-122 | Migration round-trip test plus real-Postgres adapter tests (0051 to 0054, estimated) |
| DATA-AG-04 | `PlanLimits` has no run-history field | NOT BUILT | AG-126 | WP-AG-15 with the Storage quota model |
| DATA-AG-05 | Export is Storage scope (R21); agent-run coverage not checked in this pass | UNVERIFIABLE | cross-ref Storage | Export test for a member who ran a team agent |
| DATA-AG-06 | none | NOT BUILT | AG-122 | WP-AG-10: team agent's unattended run retrieves team documents only |
| DATA-AG-07 | `api/agents.py:240-266`, `postgres_custom_agents.py:37-41` no precondition | FAIL | AG-109 | WP-AG-10: two concurrent PATCHes, one 409 |

### User experience

| Req | Evidence | Status | Gap | Verification to close |
|---|---|---|---|---|
| UX-AG-01 | Only a list/edit page (`features/agents/presentation/custom_agents_page.dart`; `custom_agents_page_test` in FL) | NOT BUILT | AG-125 | WP-AG-12 widget tests; Automations unreachable |
| UX-AG-02 | Push wording is UI/UX scope (R8); not inspected for agent pushes in this pass | UNVERIFIABLE | cross-ref UI/UX | Payload test: no prompt or result text; strings in every locale |
| UX-AG-03 | Approval card and deterministic key exist (`agent_task_detail_page.dart:295-304`; `server_approvals_test`, `agent_task_outbox_test` in FL); no expiry display, no unattended path | PARTIAL | AG-119, AG-125 | WP-AG-12 widget test with expiry |
| UX-AG-04 | none | NOT BUILT | AG-125 | WP-AG-12 widget test for `auto_paused` |
| UX-AG-05 | Kill switch only on `run_history_page.dart:94-192` (Engineer path); backend returns no task counts | FAIL for counts; reach UNVERIFIABLE | AG-101, AG-113 | WP-AG-02 counts; WP-AG-12 device run as a non-Engineer user |
| UX-AG-06 | none | NOT BUILT | AG-122, AG-125 | WP-AG-12 widget tests for member and admin |
| UX-AG-07 | none | NOT BUILT | AG-120, AG-125 | WP-AG-12 widget test for the flag |
| UX-AG-08 | Copy not searched in this pass | UNVERIFIABLE | none filed | Search the ARB files; add copy if absent |

## Status totals

| Status | Count |
|---|---|
| PASS (local) | 3 (BR-AG-01, BR-AG-12, FR-AG-01) |
| PARTIAL | 3 (SEC-AG-01, SEC-AG-06, UX-AG-03) |
| FAIL | 13 |
| NOT BUILT | 31 |
| UNDECIDED | 1 (FR-AG-12) |
| UNVERIFIABLE | 3 (DATA-AG-05, UX-AG-02, UX-AG-08) |
| **Total** | **54** |

The three PASS rows are all as-built behaviour, and they pass only locally. Every requirement that comes from
today's decisions is FAIL, NOT BUILT, UNDECIDED or UNVERIFIABLE.

## Test inventory: what the local runs covered

| Area | Files (all green unless noted) | Batch |
|---|---|---|
| Custom agents, narrow-only, policy, confirmations | `test_agents`, `test_custom_agents`, `test_agent_tool_integrity`, `test_confirmation_custom_agent`, `test_custom_agent_policy_rules`, `test_custom_analyst_plan_gate`, `test_requested_vs_resolved_agent` | B1 |
| Run ledger, history, approvals | `test_agent_run_store`, `test_usage_and_run_history`, `test_approvals`, `test_self_approval` | B1 |
| Task queue lifecycle | `test_agent_task_gateway`, `test_agent_task_projects`, `test_agent_task_queue`, `test_agent_tasks`, `test_task_approval_window`, `test_task_auto_retry`, `test_task_cancel_unknown`, `test_task_cooperative_cancel`, `test_task_cross_worker_cap`, `test_task_dead_letter`, `test_task_grants_refresh`, `test_task_notifications`, `test_task_record_atomic`, `test_task_recovery`, `test_task_retry`, `test_task_spec_roundtrip`, `test_task_stop_all`, `test_task_store_durability`, `test_task_timeout_consistency` | B2 |
| Delegation, controls, triggers, audit, loop | `test_agent_handoff`, `test_background_delegation`, `test_background_delegation_cluster`, `test_background_task_controls`, `test_background_task_record_atomic`, `test_delegation`, `test_delegation_controls`, `test_delegation_inheritance`, `test_pause_cancel`, `test_pause_limit`, `test_pause_redirect`, `test_stop_all`, `test_triggers`, `test_agent_audit_remaining`, `test_agent_recovery_defaults` (**1 failed**, AG-107), `test_run_token_budget`, `test_approval_hold`, `test_approval_hold_kernel`, `test_turn_runs_stop_all` | B3 |
| Recording, intake, progress, attachments | `test_run_recording_writes`, `test_turn_runs_api`, `test_task_intake`, `test_voice_task`, `test_task_result_actions`, `test_task_progress`, `test_agent_loop_config_plumbing`, `test_budget_pauses_for_tools`, `test_task_queue_observability`, `test_task_attachments` | B4 |
| Flutter | `custom_agents_page_test`, `approvals_page_test`, `background_subtasks_test`, `agent_task_outbox_test`, `server_approvals_test` | FL |

## Tests to add (by package)

| Package | New or extended tests |
|---|---|
| WP-AG-02 | `test_stop_all_tasks.py` (future `run_at`, awaiting approval, plan ready, counts, idempotent zero) |
| WP-AG-03 | `test_task_team_scope.py` (approve/retry/dispatch after removal; retrieval spy); tenancy remove/leave/delete hooks |
| WP-AG-04 | concurrent retry on two queue instances; cancel at the queued-to-running edge |
| WP-AG-05 | persona refusal; notifications for a custom agent on `research_agent` |
| WP-AG-07 | schedule CRUD; due, skip, auto-pause, reset with `FrozenClock`; revocation matrix; real-Postgres unique occurrence |
| WP-AG-08 | per-source triggers; coalescing; GitHub signature and replay; outbox crash; loop guard |
| WP-AG-09 | policy matrix (unattended/interactive x tainted/clean x pre-approved/not); audit rows; expiry |
| WP-AG-10 | role matrix; author leaves; team billing; team-data-only retrieval; real-Postgres CHECK and name index; `If-Match` |
| WP-AG-11 | cap boundaries; shared tool counter |
| WP-AG-12 | widget tests for every UX-AG state and both team roles; device run as non-Engineer user |
| WP-AG-13 | staging scenario script and committed report |
| WP-AG-14 to 17 | audit rows; purge 89/91 days; admin route without content; orphan reconcile |
