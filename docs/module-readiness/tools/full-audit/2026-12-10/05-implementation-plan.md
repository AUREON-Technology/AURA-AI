# Tools module: implementation plan (DISCOVER, 2026-12-10)

This is a plan only. Nothing here has been built.

- **Files.** "Likely files" are **estimated** from reading the code. Implementation may touch others.
- **Paths.** Backend paths are relative to `aura_backend/`, client paths to `aura_client/lib/`.
- **Requirement IDs** are in `03-requirements-and-acceptance-criteria.md`. **Finding IDs** are in
  `04-gap-and-risk-register.md`.

**Groups.** Work packages are grouped by when they must land:

| Group | What it contains | Gate effect |
|---|---|---|
| Release blockers | P0/P1 items, and the evidence the gate needs | Blocks production |
| Before GA | P2 items committed by today's decisions | Do not block under the gate, but several must ship in the same change as the feature they protect (noted per package) |
| After launch | P3 items | None |

**Standard test strategy for every package**

- Unit tests run against the real in-memory adapters through the `container` fixture, with no mocks of internals.
- `pytest tests/architecture -q` must stay green.
- The legacy `unittest` suite must stay green.
- Any package touching storage adds an Alembic migration with a working `downgrade()`, and a real-Postgres test
  built with `tests/postgres_migrations.py::migrated_database()`.
- CI is unavailable (CB-44). Until it runs, every package states its local Linux run and its counts.

## Order and dependencies

```
WP-TL-00 (owner, now) ─► WP-TL-01 ─────────────────────────────► WP-TL-04 (Linux evidence)
WP-TL-02 (ADR) ─► WP-TL-03 (pre-approval) ─► needs Agents: unattended-run runner (R9)
                         └─► WP-TL-09 (team scoping) ─► needs Agents: team agents (R13a)
Plans: PlanLimits fields ─► WP-TL-08 (daily caps) ─► must ship before unattended runs are enabled
WP-TL-10 (result frame) ─► WP-TL-11 (Settings list may reuse the server listing)
WP-TL-05, 06, 07, 12, 13 are independent
```

## Release blockers

### WP-TL-00: Contain TL-001 and capture live tool configuration (owner step)

| Field | Content |
|---|---|
| Requirements / findings | NFR-TL-02 / TL-001, TL-005, TL-006 |
| Work | For each live target: record whether any `AURA_OPS_*`, `AURA_TOOLS_FILES_ROOT`, `AURA_TOOLS_FILES_PER_USER`, `AURA_MCP_*` or `AURA_EXTRACTION_*` variable is set (presence only, never values). If an ops source is set on a multi-user target, unset it until WP-TL-01 is live. Capture `GET /api/v3/tools` with a plain-user token and a staff token |
| Likely files | New dated evidence file under `docs/status/` (estimated) |
| Dependencies | Owner access to Railway; Claude cannot read live variables |
| Risk | Unsetting ops variables disables staff telemetry tools until WP-TL-01 ships. That is acceptable |
| Acceptance | The evidence file exists and states TL-001 and TL-005 exposure per target |
| Test strategy | Not code. Re-capture after WP-TL-01 to show a plain user is no longer offered the tools |
| Blocks production | **Yes.** It decides whether TL-001 is P0 live |

### WP-TL-01: Capability gate on ops read tools

**Status (2026-12-13): built, TESTED locally, not deployed.** The capability, the tool gates and the role list landed in `4225959e`. This pass added the SEC-TL-02 boot refusals (non-staff role; empty list with a source), `tests/security/test_ops_tools_capability.py` (every persona, direct execute with audit row, mutation-checked) and the docs. Open: O-3 (is `Developer` staff-only on every target?) and the WP-TL-00 live capture, which only the owner can do.

| Field | Content |
|---|---|
| Requirements / findings | SEC-TL-01, SEC-TL-02 / TL-001; decision D-2 (and O-3) |
| Work | Add a capability (for example `ops.read`) to `capabilities_for_role`, granted to `SuperAdmin` and `Developer`. Set `required_capability` on `query_telemetry`, `check_platform_health` and `list_workflow_runs`. Add a settings refusal for an ops source with no staff role holding the capability. Update `docs/deployment/desktop-engineer-customers.md`, which frames the risk as Engineer-only |
| Likely files (estimated) | `aura_core/security/role_capabilities.py`, `aura_core/tools/ops.py`, `aura_core/tools/ops_deploy.py`, `aura_core/config/settings.py`, `tests/unit/test_ops_tools.py`, new `tests/security/test_ops_tools_capability.py`, `docs/architecture/049-ops-health-telemetry-and-deploy.md` |
| Dependencies | O-3 answered (is `Developer` staff-only?). No code dependency |
| Risk | Low. Staff with a role outside SuperAdmin/Developer lose access, which is intended |
| Acceptance | SEC-TL-01 criteria 1 to 4 and SEC-TL-02 pass. The ops-exposure probe shows `offered: False False` for a plain user |
| Test strategy | Unit tests through the real registry and `_tool_declarations`, per role. A security test of a direct `registry.execute` call. A settings test |
| Blocks production | **Yes** |

### WP-TL-02: ADR amending ADR-006 for pre-approved tools on tainted unattended runs

**Status (2026-12-13): written, awaiting the product owner.** `docs/architecture/077-pre-approved-tools-on-tainted-unattended-runs.md` (Proposed; renumbered from 076 on 2026-12-13 because ADR-076 is prompt-to-skill matching, merged to main first) and a link from ADR-006 section 4. It is **not Accepted**, so WP-TL-03 may not start. Open for the owner: accept it, and say yes or no to the proposed section 5 list of tools that cannot be pre-approved on a tainted run (it narrows R9c-taint, so it was not applied silently).

| Field | Content |
|---|---|
| Requirements / findings | SEC-TL-07 / TL-011, TL-014; decision R9c-taint |
| Work | Write the ADR with the next unused number. That is 074 at the time of writing; 073 and 061 are each already used twice. Record: the decision; the accepted-risk owner (product owner); the scope (unattended runs only, named tools per agent); the guardrails (audit row per tainted pre-approved call, run-summary flag); what stays forbidden (recommended: record deletes and CONFIDENTIAL+ side effects are not pre-approvable); and how interactive turns are unaffected. Link it from ADR-006 |
| Likely files | New `docs/architecture/0NN-pre-approved-tools-on-unattended-runs.md`, plus a one-line link in `docs/architecture/006-safety-pipeline.md` |
| Dependencies | The owner reviews and accepts the ADR |
| Risk | If the ADR narrows the exception further than R9c-taint, that conflicts with the decision. Raise any narrowing with the owner rather than writing it silently |
| Acceptance | ADR status Accepted. Its number is unique |
| Test strategy | Documentation. WP-TL-03's tests cite it |
| Blocks production | **Yes**, because unattended runs are in this release (R9) |

### WP-TL-03: Per-agent tool pre-approval with tainted-run guardrails

**Status (2026-12-17): the branch is built and tested; it is dormant until a runner exists.** Ownership: **WP-TL-03 owns pre-approvals** (decided 2026-12-17; WP-AG-09 to be closed as a duplicate). **ADR-077 was accepted the same day, section 5 list kept.**
Built: the record and rule, port, in-memory and Postgres stores, migration 0060, owner-only routes, erasure and export; `ToolContext.unattended` (runner-only) and `taint_sources`; the policy branch (registry looks the approval up live, policy lifts only the tainted-side-effect hold on an unattended run); the extra audit row (DATA-TL-01). 38 branch tests, each condition removed in turn and shown held (six mutations of the code were each caught), and a real-Postgres end-to-end audit test.
**Acceptance:** SEC-TL-06 criteria 1 to 5 pass in tests; DATA-TL-01 passes (unit and real Postgres); DATA-TL-02 and the migration round-trip pass on a real Postgres 16.
**Not built:** the unattended runner itself (WP-AG-07/08), so nothing sets `unattended=True` and no real call is honoured yet; FR-TL-03 pause/push/expire; UX-TL-04 run-summary flag; FR-TL-04's architecture test (vacuous without a runner); team-admin approvals and team runs (WP-TL-09); the agent-setup screen.

**Owner decision (2026-12-22):** the existing task queue is not "unattended"; the flag waits for the schedule/trigger runner (KAN-284). The FR-TL-04 pin (`tests/architecture/test_unattended_flag_producers.py`) is in; FR-TL-03 expiry and the UX-TL-04 run-summary flag are blocked on that runner.

| Field | Content |
|---|---|
| Requirements / findings | SEC-TL-06, FR-TL-03, FR-TL-04, DATA-TL-01, DATA-TL-02, UX-TL-04 / TL-011; decisions R9c, R9c-taint, R13a |
| Work | (1) A pre-approval domain type and port, with an in-memory adapter and a Postgres adapter, plus an Alembic migration (agent id, tool name, approved by, approved at, revoked at). (2) A `ToolContext` field for the unattended run and its pre-approvals. (3) A policy branch placed before the tainted-side-effect rule: on an unattended run, a pre-approved named tool is allowed even when tainted. Everything else keeps today's order. (4) A registry audit extension (pre-approval id, run id, taint source). (5) Runner handling of `confirmation_required` on unattended runs: pause, push, expire before the next occurrence or after 24 h for triggers. (6) The run summary lists tainted pre-approved calls. (7) API routes to set and revoke pre-approvals, owner-only, or team-admin-only for team agents |
| Likely files (estimated) | `aura_core/domain/tools.py`, `aura_core/ports/storage.py`, new `aura_core/adapters/*pre_approval*.py`, `alembic/versions/00NN_tool_pre_approvals.py`, `aura_core/tools/policy.py`, `aura_core/tools/registry.py`, `aura_core/execution/confirmations.py`, `aura_core/tasks/runner.py`, `aura_core/api/agent_tasks.py`, `aura_core/container.py`; client agent-setup screen and run summary (UI/UX module) |
| Dependencies | WP-TL-02 accepted. The Agents module's unattended-run runner (R9, R9a, R9b) exists. The push path exists |
| Risk | **High.** This is the one place the taint rule is deliberately bypassed. A bug in the branch could admit unlisted tools, or apply to interactive turns. Mitigate with negative tests for each condition |
| Acceptance | SEC-TL-06 criteria 1 to 5, FR-TL-03, FR-TL-04 and DATA-TL-01 pass. The migration roundtrip passes |
| Test strategy | Policy unit tests (pre-approved/not, tainted/not, unattended/interactive, revoked, other agent). An architecture test that unattended runs reach tools only via `ExecutionEngine`. A real-Postgres store test. A `FrozenClock` expiry test |
| Blocks production | **Yes** (TL-011 is P1), unless the owner takes unattended runs out of this release |

### WP-TL-04: Linux evidence for the tool suites

| Field | Content |
|---|---|
| Requirements / findings | NFR-TL-04, SEC-TL-09 / TL-007 |
| Work | Run batches A to C (71 files, listed in the discovery findings, section D) on Linux, in Backend CI or on a Linux host. Record the counts. Investigate any failure that is not host-specific, including the truncated `TestStaleContext` failure and the 4 clock-related timeouts |
| Likely files | None, unless a real failure appears. Evidence goes in the PR or under `docs/reports/` |
| Dependencies | CI runners (CB-44) or a Linux machine |
| Risk | A Linux run may surface real defects that Windows noise hid |
| Acceptance | Zero failures in those files on Linux, with the run linked |
| Test strategy | Itself |
| Blocks production | **Yes, as evidence.** The fixes above cannot be claimed verified without it |

## Before GA

### WP-TL-05: Third-party knowledge results taint the turn

**Status (2026-12-13): done before this pass** (`4225959e`: `search_knowledge` is `may_taint`, third-party sources taint, unknown provenance fails safe; `tests/security/test_third_party_knowledge_taints.py`). Verified green again today.

| Field | Content |
|---|---|
| Requirements / findings | SEC-TL-03, SEC-TL-04 / TL-004; decision D-8 (and O-1, O-2) |
| Work | Add `MAY_TAINT_TAG` to `search_knowledge`. Set `context.tainted = True` when any returned chunk's `metadata["source_type"]` is in the third-party set; mirror `records.py:255-264`. If O-2 is answered yes, apply the same rule where the kernel's pre-turn retrieval is guarded (`kernel/kernel.py:3791`) |
| Likely files (estimated) | `aura_core/tools/builtin.py`, possibly `aura_core/kernel/kernel.py`, new `tests/security/test_third_party_knowledge_taint.py`, `tests/unit/test_tools_review_engine.py` (grant pins) |
| Dependencies | O-1 answered. Chunk metadata already carries `source_type` (`domain/knowledge.py:570-572`) |
| Risk | More approval prompts for users with Drive-synced knowledge. That is intended by D-8. Older chunks with no `source_type` must be treated as third-party, so the default fails safe |
| Acceptance | SEC-TL-03 criteria 1 to 4 and SEC-TL-04 pass |
| Test strategy | A security test with a poisoned `drive` chunk and no trigger phrases, then `delete_task`, which must be held. An `upload`-only control. A concurrency ordering test |
| Blocks production | No (P2). Recommended to land with WP-TL-03, because R9a "document added" triggers bring third-party documents into runs |

### WP-TL-06: Per-user files root; refuse a shared root in production

**Status (2026-12-13): done.** The production refusal and `AURA_TOOLS_FILES_SHARED_ACKNOWLEDGED` were already in with settings tests. Added `tests/security/test_files_per_user_isolation.py` (63 tests): user B attacks A's file through 12 path tools by `..`, absolute path and symlink; no leak, control passes. POSIX only.

| Field | Content |
|---|---|
| Requirements / findings | SEC-TL-05 / TL-005; decision R14 |
| Work | Settings validation for staging/production: `files_root` set without `files_per_user` and without an acknowledgement flag is a problem. A two-user API test of every file and workspace-reader tool in per-user mode |
| Likely files (estimated) | `aura_core/config/settings.py`, `tests/unit/test_settings*.py`, new `tests/security/test_files_per_user_isolation.py`, `docs/deployment/` env reference |
| Dependencies | None. The per-user quota on that directory is the Storage module's (R20) |
| Risk | An existing deployment with a shared root fails to boot after upgrade. That is intended; release notes must say so |
| Acceptance | SEC-TL-05 criteria 1 to 3 pass on Linux |
| Test strategy | Settings unit tests. An API-level two-user test with `..` and symlink attempts |
| Blocks production | No (P2). It becomes P1 if WP-TL-00 finds a shared root on a multi-user target |

### WP-TL-07: Per-user tool concurrency 2 of 4

**Status (2026-12-13): done before this pass** (production default 2 of 4 in `settings.py`, recorded in ADR-061, settings and concurrency tests). Verified green again today.

| Field | Content |
|---|---|
| Requirements / findings | FR-TL-01 / TL-009; decision R15; ADR-061 (tool concurrency) |
| Work | Set the staging/production default `user_max_parallel=2`, or validate it. Record the decided value in ADR-061 |
| Likely files (estimated) | `aura_core/config/settings.py`, `deploy/docker-compose.*.yml` env (prod/dev parity), `docs/architecture/061-per-user-tool-concurrency.md`, a settings test |
| Dependencies | None |
| Risk | Slightly higher latency for one user's parallel plans |
| Acceptance | FR-TL-01 criteria pass |
| Test strategy | The existing `test_per_user_tool_concurrency*` tests, plus a production-profile settings test |
| Blocks production | No |

### WP-TL-08: Per-plan daily caps on `web_search` and `fetch_url`

**Status (2026-12-13): mechanism built and tested; per-plan figures NOT set.** `AURA_TOOLS_DAILY_CAPS` (operator-wide, `tool=N`), enforced in `ToolRegistry.execute` for every caller path incl. `research_topic`; Postgres counter (`aura_tool_usage`, migration 0056) with one atomic admit statement, in-memory counter, error kind `daily_cap_reached`, fail-open on a counter outage. Verified on a real Postgres 16 (40 concurrent callers, cap 10, exactly 10 admitted). **Update (2026-12-17): the per-plan fields are built, the figures are not.** `PlanLimits.tool_daily_calls` (`(("web_search", 20), ...)`, default empty) and `"tool_daily_calls": {"web_search": 20}` in `AURA_PLAN_CATALOGUE`; a plan's figure wins over `AURA_TOOLS_DAILY_CAPS`, a tool the plan does not name keeps the operator-wide figure, a failed plan lookup falls back to it, and an uncapped tool never asks the plan. A team-scoped context (`knowledge_owner` `workspace:<id>`) uses that team's plan. Every built-in plan still names none: **the owner sets the numbers**, and **since 2026-12-20 a Super Admin can set them in the console without a deploy** (AI stack > Tools > Daily limits per plan; migration 0061 `aura_plan_tool_caps`, `PUT /admin/plans/{plan}/tool-caps/{tool}`, audited `plan.tool_cap`; console figure > catalogue > operator-wide; 0 = no cap on that plan; `web_search` and `fetch_url` only). Shown in `/usage` plans and the admin plan summary. **Still not done:** team-workspace counter keying (the counter is per person; needs R13a / WP-AG-10), (earlier list:) team-workspace keying (needs R13a team agents), fail-closed for unattended runs (none exist), client chip wording, (the migration round-trip passed on a real Postgres 16).

| Field | Content |
|---|---|
| Requirements / findings | FR-TL-02, DATA-TL-02, UX-TL-05 / TL-012; decisions R15, R13a |
| Work | Add the daily allowances to `PlanLimits` and the plan catalogue. Add a usage-counter port with an in-memory adapter, a Postgres adapter and a migration, using an atomic increment. Add a registry pre-dispatch check keyed by (workspace for team runs, user, tool, day), applied to every caller path, including `research_topic`'s internal calls and unattended runs. Add a distinct error kind and outcome |
| Likely files (estimated) | `aura_core/domain/plans.py`, `aura_core/plans/service.py`, `aura_core/tools/registry.py`, `aura_core/tools/builtin.py`, `aura_core/tools/websearch.py`, new adapter files, `alembic/versions/00NN_tool_usage_counters.py`, `aura_core/container.py` |
| Dependencies | Plan-catalogue values chosen by the owner (numbers per plan are not decided). R13a billing to the team workspace |
| Risk | A counter outage. Decide fail-open or fail-closed in the ADR or plan doc. Recommendation: fail closed for unattended runs, fail open with a metric for interactive turns |
| Acceptance | FR-TL-02 criteria 1 to 4 and DATA-TL-02 pass |
| Test strategy | `FrozenClock` day-boundary tests. A shared-counter test across interactive and unattended. A real-Postgres concurrent increment test |
| Blocks production | No (P2). It **must ship before unattended runs are enabled on any plan** (R15 "shared with unattended runs") |

### WP-TL-09: Tool scoping for team-owned agents

**Status (2026-12-17): NOT BUILT, blocked on team-owned agents (WP-AG-10, KAN-287); nothing here can be completed without them. Checked against `main` and PR #582.**
What is already true: SEC-TL-08 criterion 1 (a team-scoped run cannot call `list_tasks`, denied with `team_scope_private_data`) is the policy's first check and has its own tests; `tests/unit/test_team_scope_private_data.py`, plus a new pin that no pre-approval and no `unattended` flag can lift it. Membership-ended handling for team *tasks* exists (`tasks/runner.py`, `api/agent_tasks.py`, `tests/unit/test_task_team_membership.py`). The store already supports team ownership by construction: an approval owned by `workspace:<id>` survives its author's erasure and stays out of the author's export (store test, in memory and on a real Postgres).
What is missing, and why it is not guessed here: a **team-owned agent** does not exist (a custom agent has only `owner_id`, no workspace), so there is nothing to address, schedule or approve for, and no team-admin route to put a 403 on (criterion 2).
**Criterion 3, checked 2026-12-23 (team tasks only):** removal, leave and team deletion cancel the person's pending team tasks; dispatch, approve, retry, plan hand-off and follow-up recheck membership. The tests cover the dispatch, approve, retry and cancel cases (not hand-off or follow-up). Removing the dispatch check, the route check or the cancel-on-removal call in turn made tests fail each time. This is **not** criterion 3 for a team *agent's* run, which does not exist yet. Criterion 2 stays unmet, and `KAN-284` (schedules) is also still open.

**To build when WP-AG-10 lands:** (1) the team-admin route: the same three routes as a person's, resolving a team agent and requiring `ADMIN` or `OWNER` in that workspace (`tenancy/service.py`), a member gets 403, owner_id = the team scope, `approved_by` = the admin; (2) flip one line in `ToolRegistry._honoured_preapproval`, which today holds every team-scoped run, to look up the approval under the team scope and the team agent id; (3) membership rechecked at run start, approve and retry for team *agents* (the task path already does it); (4) tests: non-admin 403, member removal cancels the queued team run and refuses their approval, the `personal_data` deny still wins, a removed author's approval survives. **It must ship in the same change that enables team-agent unattended runs.**

| Field | Content |
|---|---|
| Requirements / findings | SEC-TL-08, DATA-TL-03 / TL-013; decisions R13a, D-4 |
| Work | Scheduled or triggered team-agent runs build a team-scoped `ToolContext` with no personal owner. Pre-approval writes are team-admin-only. Membership is rechecked before dispatch at start, approve and retry. Team pre-approvals survive their author leaving |
| Likely files (estimated) | `aura_core/tasks/runner.py`, `aura_core/api/agent_tasks.py`, `aura_core/tools/policy.py` (scope only), the WP-TL-03 store |
| Dependencies | The Agents module's team agents (R13a). WP-TL-03 |
| Risk | Medium. A scope error leaks personal data into team runs |
| Acceptance | SEC-TL-08 criteria 1 to 3 pass |
| Test strategy | Policy and runner unit tests. An API test for non-admin 403 and member removal |
| Blocks production | No (P2). It **must ship in the same change that enables team-agent unattended runs** |

### WP-TL-10: Chips from executed calls, with outcome

**Status (2026-12-13): backend and client built, TESTED locally, not deployed; device check pending.** Step frames for tool steps carry `tool` and `outcome` (`running`, then `done`, `failed`, `refused` or `awaiting_approval`) from the registry's own report, plus `error_kind` for failures and refusals; the non-stream response carries `tool_outcomes`. Additive (`tests/unit/test_tool_outcome_frames.py`). The Flutter client builds chips and Code rows from step frames only, with the state in icon, words and semantic label (`aura_client/test/tools/`). Plan: `docs/plans/tool-chips-and-tools-screen_plan.md`. **Not done:** the screen-reader check on a device (UX-TL-01 criterion 3).

| Field | Content |
|---|---|
| Requirements / findings | UX-TL-01, UX-TL-02 / TL-003; decision R16 |
| Work | The backend emits a per-call result frame from `ExecutionEngine` (tool, ok, error_kind, needs_confirmation), and the non-stream response gets per-call outcomes. The client builds chips from those frames only, with four states and semantic labels, and stops using `tool_calls` frames for chips |
| Likely files (estimated) | `aura_core/execution/engine.py`, `aura_core/kernel/kernel.py`, `aura_core/api/v3.py`; `features/chat/data/chat_repository.dart`, `features/chat/data/turn_meta.dart`, `features/chat/presentation/widgets/tool_call_chip.dart`, l10n strings |
| Dependencies | None |
| Risk | An API contract change. Older clients must ignore the new frame, so it must be additive |
| Acceptance | UX-TL-01 criteria 1 to 3 and UX-TL-02 pass |
| Test strategy | Backend frame tests. Flutter widget tests (`flutter analyze` clean, `flutter test` counts quoted). A manual screen-reader check on a device |
| Blocks production | No (P2). It is a truthfulness issue, so recommended for release |

### WP-TL-11: Settings lists the user's enabled tools

**Status (2026-12-13): backend and Settings screen built, TESTED locally, not deployed; device check pending.** `GET /tools` entries carry `approval` (`always`, `untrusted_content`, `never`) and `available` (false for tools this deployment cannot run for the caller); the list is built from the caller's grants, so a plain user's list omits ops and Engineer tools. Settings has a Tools page grouped by category with the approval markers (`aura_client/test/tools/tools_page_test.dart`). **Not done:** a check on a device. Tool names and descriptions are English only, from the server.

| Field | Content |
|---|---|
| Requirements / findings | UX-TL-03 / TL-008; decision R16 |
| Work | A server listing that reflects the caller's grants, capabilities, persona availability and plan (extend `GET /api/v3/tools` or add a route). A Settings screen grouped by category, with approval markers |
| Likely files (estimated) | `aura_core/api/v3.py`, `tests/unit/test_tools_listing_filters.py`, `features/chat/data/tool_catalog_repository.dart`, a new Settings screen under `features/settings/` |
| Dependencies | WP-TL-01, so that ops tools are correctly hidden |
| Risk | The listing must not reveal tool names a user is not entitled to |
| Acceptance | UX-TL-03 criteria 1 and 2 pass |
| Test strategy | Backend list-by-role tests. A Flutter widget test |
| Blocks production | No |

### WP-TL-12: Count tool metrics once

**Status (2026-12-13): done.** `Metrics.observe_turn` no longer re-counts tools; the registry is the one counting site and `needs_confirmation` is its own outcome. `tests/unit/test_tool_metrics_counted_once.py` fails on the old code with the audit's numbers (2.0; an error for a held call). The Grafana panel sums by outcome, so it now shows the new `needs_confirmation` and `daily_cap` outcomes.

| Field | Content |
|---|---|
| Requirements / findings | NFR-TL-01 / TL-002 |
| Work | Remove the turn-level increment, or rename that series. Add a `needs_confirmation` outcome. Check dashboards and alert rules that read these series |
| Likely files (estimated) | `aura_core/observability/metrics.py`, `aura_core/tools/registry.py`, Grafana dashboard/alert files under `deploy/` |
| Dependencies | None |
| Risk | Dashboards change values. Note it in the release |
| Acceptance | NFR-TL-01 test passes. The metric probe shows `1.0` |
| Test strategy | Unit test with metrics enabled |
| Blocks production | No |

### WP-TL-13: Live tool evidence and a readiness block

**Status (2026-12-13): readiness block built; live evidence NOT captured.** `/admin/status` (staff only) now has `tool_groups`: each opt-in group's registered and unregistered tools with the setting names behind them, never values (`tests/unit/test_tool_group_readiness.py`). **Not done:** the dated live evidence under `docs/status/` (needs a deploy and the WP-TL-00 owner capture).

| Field | Content |
|---|---|
| Requirements / findings | NFR-TL-02, NFR-TL-03 / TL-006 |
| Work | Add a staff-visible readiness block listing registered and unregistered tool groups, with reasons. After WP-TL-01 and WP-TL-06 deploy, re-capture the WP-TL-00 evidence |
| Likely files (estimated) | `aura_core/container.py`, the health route, `docs/status/` |
| Dependencies | WP-TL-00, a deploy |
| Risk | The readiness payload must not list secrets or variable values |
| Acceptance | The readiness test passes. Dated evidence is committed |
| Test strategy | Unit test of the payload |
| Blocks production | No, but VERIFY mode cannot mark live behaviour PASS without it |

## After launch

### WP-TL-14: Portability, hardening, documentation

**Status (2026-12-13): mostly done, three items deliberately not.** Done: `get_weather` now taints (`untrusted_content`); refusing a held call uses a new `write` rate-limit class; `delete_*` description now states what the server does (contents erased, only an empty marker kept for sync: the audit's "soft delete" worry was about that marker, and "permanently" was true of the content, so the wording was made exact, not weaker); celery test uses POSIX paths; the manifest scan no longer skips a checkout that lives under `.claude/worktrees`. **Not done:** (1) renumbering ADR-061 — **dropped, decision recorded here (2026-12-17) and confirmed by the owner on 2026-12-20 ("Keep both (R10)") when a review again asked for unique numbers: 061, 073 and 074 each stay on two files, `00-overview.md` says which is which and `test_adr_numbers.py` blocks a fourth pair; the acceptance line "ADR numbers are unique" is met in that sense only**: the architecture evaluation (R10) decided both files keep their number, `00-overview.md` disambiguates and a test blocks new pairs; renumbering would touch ~20 citations. (2) ~~The console tools/policy page~~ **built 2026-12-17** (`aura_admin/app/(console)/ai/tools/page.tsx`, tab "Tools" under AI stack; reads `/admin/status` `tools` + `tool_groups`, read-only: kind, when the person is asked, sensitivity, capability, timeout, and which optional groups are off and why; English and Arabic; e2e `tests/e2e/tools.spec.ts`). (3) Marking every POSIX-only test: only the two named in TL-007 were fixed, and no Windows run was possible here.

| Field | Content |
|---|---|
| Requirements / findings | NFR-TL-04 (Windows part), UX-TL-06 / TL-007, TL-010, TL-014, TL-008 (console part) |
| Work | Mark POSIX-only tests, and normalise separators in `test_celery_workers_run_no_user_tools`. Make the `.claude` skip in `test_no_external_inference.py` not hide the worktree's own pubspec. Make `get_weather` taint (or document why not). Move approval reject to a write rate-limit bucket. Fix the "permanently delete" wording, or make delete permanent. Renumber one of the two ADR-061 files. Add a console tools/policy page |
| Likely files (estimated) | `tests/unit/*`, `tests/architecture/*`, `aura_core/tools/builtin.py`, `aura_core/tools/records.py`, `aura_core/api/approvals.py`, `docs/architecture/061-*.md`, `aura_admin/` |
| Dependencies | None |
| Risk | Low |
| Acceptance | The Windows dev run shows only marked skips. The ADR numbers are unique. UX-TL-06 passes |
| Test strategy | Existing suites on Windows and Linux |
| Blocks production | No |
