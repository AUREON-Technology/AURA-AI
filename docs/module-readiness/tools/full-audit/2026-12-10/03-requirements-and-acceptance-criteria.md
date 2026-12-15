# Tools module: requirements and acceptance criteria (DISCOVER, 2026-12-10)

Each requirement has a stable ID. Do not renumber. Add new ones at the end of their section.

- **Priority.** MUST means the requirement blocks the release stage named in `05-implementation-plan.md`. SHOULD
  means it is expected but may be deferred with an owner note.
- **Source.** Either an owner decision from
  [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md),
  an existing ADR (`docs/architecture/`), or `CLAUDE.md`'s evidence rule.
- **Acceptance criteria.** Each criterion is written so that a test, or a named piece of committed evidence, can
  show it.

Backend paths are relative to `aura_backend/`.

## SEC: security, privacy and isolation

### SEC-TL-01: Ops read tools are restricted to Super-Admin and Developer (MUST)

- **Requirement.** `query_telemetry`, `check_platform_health` and `list_workflow_runs` declare a
  `required_capability`. Only principals whose role is `SuperAdmin` or `Developer` carry that capability. The
  check is enforced server-side, in the tool policy, not only by persona grants or the client.
- **Rationale.** These tools read the operator's logs, metrics, traces and CI with the operator's token, and that
  data covers every tenant (TL-001).
- **Acceptance criteria**
  1. With `AURA_OPS_LOKI_URL` (or any ops source) set, a `ToolContext` for a `User` or `Admin` role is not offered
     the three tools by `_tool_declarations`. `ToolPolicy.evaluate` denies them with a capability reason, on the
     orchestrator persona and on every built-in persona.
  2. A `SuperAdmin` and a `Developer` principal are offered and allowed the three tools.
  3. A direct `registry.execute` call with a crafted plan step (bypassing declarations) is denied for a plain
     user, and an audit row records the denial.
  4. `capabilities_for_role` (`security/role_capabilities.py`) is the single place that grants the new capability.
     A unit test pins which roles get it.
- **Source.** D-2; ADR-049 (ops tools); ADR-058 (persona-bound capabilities).

### SEC-TL-02: Boot refuses an ops configuration that would expose telemetry without the gate (SHOULD)

- **Requirement.** Settings validation refuses to start when an ops telemetry source is configured and the ops
  capability is not granted to any role, or is granted to a non-staff role.
- **Rationale.** This is defence in depth. Today's only guard runs only under `AURA_ENGINEER_FOR_CUSTOMERS`
  (`config/settings.py:3439-3443`).
- **Acceptance criteria.** A settings test shows that both configurations above produce a validation problem. The
  default staff-only grant passes.
- **Source.** D-2; TL-001 correction.

### SEC-TL-03: Third-party knowledge results taint the turn (MUST)

- **Requirement.** When `search_knowledge` returns at least one chunk whose document is third-party-sourced, the
  tool marks the turn tainted, and the tool spec carries `may_taint`.
  - Third-party means at least `drive` and URL ingestion (`web`); the full list is open question O-1.
  - Chunks from the user's own uploads (`upload`) do not taint.
- **Rationale.** A document written by a third party can carry instructions that evade the heuristic injection
  guard (TL-004). This narrows TB-01 (2026-12-03) and does not reverse it.
- **Acceptance criteria**
  1. A result containing a `source_type=drive` or `source_type=web` chunk sets `context.tainted`.
  2. A result made only of `upload` chunks leaves it false.
  3. `may_taint(spec)` is true for `search_knowledge`, so the batch schedulers order it before taint-gated calls
     (`tests/security/test_concurrent_taint.py` pattern).
  4. A security test plants a poisoned chunk with no trigger phrases in a `drive` document, then runs
     `search_knowledge`, then `delete_task`. The delete returns `confirmation_required`.
- **Source.** D-8; ADR-006.

### SEC-TL-04: A personal-record write after third-party content asks once; own content stays prompt-free (MUST)

- **Requirement.** In a turn tainted by SEC-TL-03, each `create_*`, `update_*` and `delete_*` record call is held
  for one confirmation. After approval, it runs without a second prompt. In an untainted turn, the same calls run
  without confirmation, as today.
- **Rationale.** This is the owner's balance between protection and friction (D-8).
- **Acceptance criteria**
  1. Tainted turn: one `pending_tool_calls` entry per write. Approving it with its `approval_id` runs the write
     exactly once (existing `ConfirmationGrant` binding).
  2. Untainted turn with an `upload`-only knowledge result: the write returns `policy_ok` and runs.
- **Source.** D-8; TB-01 (2026-12-03 decision, narrowed).

### SEC-TL-05: File tools use a per-user root; a shared root is refused in production unless acknowledged (MUST)

- **Requirement**
  - When `AURA_TOOLS_FILES_ROOT` is set in a staging or production environment, the gateway refuses to start
    unless `AURA_TOOLS_FILES_PER_USER=true`, or an explicit acknowledgement flag is set (name to be chosen, for
    example `AURA_TOOLS_FILES_SHARED_ACKNOWLEDGED=true`).
  - The refusal text names the exposure.
  - In per-user mode, every file and workspace-reader tool resolves inside the caller's own directory.
- **Rationale.** A shared root lets every user list and read every other user's files through 20+ tools (TL-005).
- **Acceptance criteria**
  1. A settings-validation test covers production with root only (refused), root plus per-user (accepted) and
     root plus acknowledgement (accepted, with a logged warning).
  2. A two-user API test, run on Linux, shows user B cannot list, read, parse or index a file user A placed in
     A's directory, including through `..` and symlink attempts.
  3. Dev and test profiles keep today's behaviour.
- **Source.** R14.

### SEC-TL-06: Pre-approved tools on unattended runs follow the R9c-taint exception and its guardrails (MUST)

- **Requirement.** An unattended (scheduled or triggered) run may execute a side-effecting tool without a live
  confirmation only when all of the following hold:
  - the agent's owner (for a team agent, a team admin) pre-approved that **named tool** for that agent at setup;
  - the pre-approval is still in force;
  - the run's owner still has the capability and grant the tool needs.

  The pre-approval is honoured **even when the run is tainted**. This is the R9c-taint exception to ADR-006. Every
  tool not pre-approved follows the normal policy, and tainted side effects are held (FR-TL-03).
- **Rationale.** The owner accepted the risk so that unattended runs that read third-party content can still act.
  The guardrails limit what that risk can reach.
- **Acceptance criteria**
  1. A pre-approved `create_task` runs on a tainted unattended run. A non-pre-approved `delete_task` on the same
     run is held.
  2. A pre-approval for tool X does not admit tool Y, and does not admit X on another agent.
  3. Revoking the pre-approval before a run makes the next call held.
  4. Each pre-approved call on a tainted run writes an audit row (DATA-TL-01) and appears in the run summary
     (UX-TL-04).
  5. Interactive turns are unaffected: tainted side effects there still need confirmation.
- **Source.** R9c, R9c-taint (accepted risk, owner: product owner); ADR-006 (to be amended).

### SEC-TL-07: The ADR-006 exception is recorded before it is built (MUST)

- **Requirement.** A new ADR amending ADR-006 is written and Accepted before any code honours a pre-approval on a
  tainted run. It records:
  - the R9c-taint decision;
  - the accepted-risk owner;
  - the minimum guardrails (named tools per agent, audit of every tainted pre-approved call, a flag in the run
    summary);
  - what stays forbidden.
- **Rationale.** ADR-006 is the documented reason the taint rule exists. An unrecorded exception would leave the
  code contradicting its own ADR.
- **Acceptance criteria.** The ADR file exists under `docs/architecture/` with a unique number (see TL-014) and
  status Accepted. The pre-approval code references it. The ADR-006 file links to it.
- **Source.** R9c-taint ("Needs its own ADR"); decisions file, "Where these decisions should be persisted".

### SEC-TL-08: Team-agent tool calls run with the right scope and membership checks (MUST)

- **Requirement**
  - Tools in a team agent's scheduled or triggered run execute with team scope and team data only. The existing
    team-scope personal-data deny (`tools/policy.py:118-123`) applies.
  - A member running a team agent interactively runs tools under the member's own scope.
  - Only team admins can create or change the agent's tool pre-approvals.
  - Membership is rechecked before each run starts, at each approval, and at each retry. A removed member's
    pending team-scoped runs are cancelled.
- **Rationale.** This stops a team agent from becoming a path into one member's personal data, and stops a former
  member from acting through it.
- **Acceptance criteria**
  1. A scheduled team-agent run cannot call `list_tasks` (tagged `personal_data`); the call is denied with
     `team_scope_private_data`.
  2. A non-admin member's attempt to set a pre-approval returns 403.
  3. After member removal, their queued team run is cancelled, and an approval they submit is refused.
- **Source.** R13a, D-4.

### SEC-TL-09: Existing tool security controls do not regress (MUST)

- **Requirement.** The controls verified in this audit stay in place:
  - SSRF controls on `fetch_url` and `web_search`;
  - path containment;
  - non-dispatch of model tool calls;
  - guard fail-closed;
  - confirmation binding;
  - an audit row before each side effect;
  - MCP default-deny;
  - open-exec sandbox gating.
- **Acceptance criteria.** The existing suites (`tests/security/test_ssrf.py`, `test_open_guarded_pinning`,
  `test_concurrent_taint`, `test_tool_result_guard`, `test_tool_failure_guard`, `test_confirmation_binding`,
  `test_tool_audit_effects`) pass on Linux in CI.
- **Source.** ADR-006; CLAUDE.md ("Trust channels", "AIKernel is the only execution path").

## FR: functional

### FR-TL-01: At most 2 of the 4 concurrent tool slots per user (MUST)

- **Requirement.** The production configuration runs with `max_parallel=4` and `user_max_parallel=2`. Today the
  default is `0`, meaning off (`config/settings.py:1248-1254, 1306-1307`). The value is either the shipped
  default for staging and production, or enforced by settings validation.
- **Acceptance criteria**
  1. A third concurrent call from the same user waits while another user's call proceeds. The existing
     `test_per_user_tool_concurrency*` mechanism tests pass with 2/4.
  2. A settings test shows the production profile resolves to 2/4.
- **Source.** R15; ADR-061 (`061-per-user-tool-concurrency.md`; its value is now decided).

### FR-TL-02: Per-plan daily caps on `web_search` and `fetch_url`, shared with unattended runs (MUST)

- **Requirement.** Each plan defines a daily per-user allowance for `web_search` and for `fetch_url`.
  - Every executed call counts against the caller's allowance, whether interactive, delegated, research or
    unattended.
  - Once the allowance is spent, the tool returns a readable `ToolResult(ok=False)` with a distinct error kind.
    It is not hidden, and it is not counted as a tool error.
  - The allowance resets at a defined daily boundary.
- **Acceptance criteria**
  1. With the cap set to N, call N+1 in the same day is refused with the cap error kind, and the next day's first
     call succeeds (tested with `FrozenClock`).
  2. Calls made by an unattended run and by an interactive turn draw from the same counter.
  3. `research_topic`'s internal `web_search` and `fetch_url` calls count.
  4. Different users do not share a counter. Team-agent unattended runs count against the team workspace's plan
     (R13a).
- **Source.** R15, R13a.

### FR-TL-03: Tools needing approval on an unattended run pause, notify and expire (MUST)

- **Requirement.** When `registry.execute` returns `confirmation_required` in an unattended run, and the tool is
  not covered by SEC-TL-06:
  - the run pauses and a push is sent;
  - the held call expires before the next occurrence of the schedule, or after 24 h for triggers;
  - an expired call never runs.
- **Acceptance criteria.** A runner test shows pause, then push, then expiry. A late approval of an expired call is
  refused.
- **Source.** R9c.

### FR-TL-04: Unattended runs apply the same tool policy as interactive turns, apart from SEC-TL-06 (MUST)

- **Requirement.** Unattended runs go through `ToolRegistry.execute` and `ToolPolicy.evaluate` exactly like
  interactive turns. That includes sensitivity ceilings, persona grants, capabilities, per-turn caps, the per-user
  slots (FR-TL-01) and the daily caps (FR-TL-02). There is no separate execution path.
- **Acceptance criteria.** An architecture test shows the unattended runner reaches tools only through
  `AIKernel`/`ExecutionEngine`. A unit test shows a capability-gated tool is denied on an unattended run whose
  owner lacks the capability.
- **Source.** R9, R9b; ADR-006 ("AIKernel is the only execution path").

## NFR: non-functional and operations

### NFR-TL-01: Tool metrics count each call once, and held calls separately (MUST)

- **Requirement.** `tool_calls_total` and `tool_duration` are incremented once per executed call. A held call is
  recorded as its own outcome (for example `needs_confirmation`), not as `error`.
- **Rationale.** The metrics are double counted today (TL-002). Dashboards and alerts on them are wrong.
- **Acceptance criteria.** A unit test: one `calculator` call in one turn gives `tool_calls_total{outcome="ok"} == 1`.
  A held call gives `outcome="needs_confirmation"` and no `error` increment.
- **Source.** TL-002; ADR-049 (ops health relies on these signals).

### NFR-TL-02: Live tool set and tool-relevant configuration are evidenced per target (MUST)

- **Requirement.** For each live target, committed evidence shows `GET /api/v3/tools` for a plain-user token and a
  staff token, and the presence (not the values) of the `AURA_OPS_*`, `AURA_TOOLS_*`, `AURA_MCP_*` and
  `AURA_EXTRACTION_*` variables.
- **Acceptance criteria.** A dated file under `docs/status/` or `docs/reports/` holds that output. TL-001 and TL-005
  exposure on each target can be stated from it.
- **Source.** CLAUDE.md ("built and tested are not proven"); `docs/deployment/tool-inventory.md` (open).

### NFR-TL-03: Readiness shows the registered tool groups (SHOULD)

- **Requirement.** `/health/ready`, or a staff-only status route, lists the registered and unregistered tool
  groups, with the reason each is unregistered (flag off or dependency missing).
- **Acceptance criteria.** A unit test of the readiness payload with a group on and a group off.
- **Source.** TL-006.

### NFR-TL-04: The tool suites are green on Linux in CI (MUST)

- **Requirement.** Batches A to C (71 files) run in Backend CI on Linux and pass. Tests that are POSIX-only by
  design are marked as such, so that Windows dev runs are readable.
- **Acceptance criteria.** A CI run link with zero failures in these files.
- **Source.** CLAUDE.md (CI unavailable: run locally and say so); TL-007.

## UX: what users see

### UX-TL-01: Chips show executed calls with outcome (MUST)

- **Requirement.** A tool chip is shown only for a call that the execution engine actually dispatched or held. It
  shows one of four states: **done**, **failed**, **refused** or **awaiting approval**. Each state has a text label
  that a screen reader announces, not colour alone.
- **Acceptance criteria**
  1. The backend emits a per-call result frame (tool, ok, error kind, needs_confirmation). A backend test asserts
     its payload for each of the four states.
  2. A Flutter widget test renders each state with its semantic label.
  3. A manual device check with a screen reader is recorded (this cannot be shown headless).
- **Source.** R16; ADR-006.

### UX-TL-02: Model-intent `tool_calls` frames never produce a chip (MUST)

- **Requirement.** The client stops building chips from the informational `tool_calls` stream frames
  (`chat_repository.dart:1128-1134`). The non-stream `tools_used` list is either replaced by executed-call
  reports, or rendered with each call's outcome.
- **Acceptance criteria.** A widget or repository test: a stream with a `tool_calls` frame and no result frame shows
  no chip.
- **Source.** R16; ADR-006.

### UX-TL-03: Settings lists the user's enabled tools (MUST)

- **Requirement.** A Settings screen lists the tools available to the signed-in user on this deployment, grouped
  by category. It marks tools that ask for approval. The list reflects server-side grants, capabilities and plan,
  not a client-side catalog.
- **Acceptance criteria**
  1. A backend test: a plain user's list omits ops tools (SEC-TL-01) and Engineer tools; a Developer's list
     includes ops tools.
  2. A Flutter widget test renders the groups and approval markers.
- **Source.** R16.

### UX-TL-04: The run summary flags pre-approved calls made on tainted runs (MUST)

- **Requirement.** The owner-visible summary of an unattended run lists every pre-approved side-effecting call
  that ran while the run was tainted, with the tool and its target.
- **Acceptance criteria.** A runner test plus a client widget test show the flag.
- **Source.** R9c-taint (proposed minimum guardrail).

### UX-TL-05: Cap and concurrency limits are explained, not silent (SHOULD)

- **Requirement.** When a daily cap (FR-TL-02) refuses a call, the assistant's answer and the chip say that the
  daily limit was reached and when it resets.
- **Acceptance criteria.** The kernel turn test sees the cap error kind in the step frame. The chip shows
  "refused" with a limit reason.
- **Source.** R15, R16.

### UX-TL-06: Record-delete wording matches behaviour (SHOULD)

- **Requirement.** The `delete_*` tool descriptions and any confirmation text stop saying "permanently" while the
  server keeps a soft tombstone. The alternative is to make delete permanent.
- **Acceptance criteria.** The tool description test is updated. The confirmation card text matches.
- **Source.** TL-010; R1 (delete protection, UI/UX module).

## DATA: data integrity, audit and storage

### DATA-TL-01: Every pre-approved call on a tainted run is audited (MUST)

- **Requirement.** In addition to the normal `tool.<name>` audit row, a pre-approved call on a tainted unattended
  run records:
  - the pre-approval id;
  - the agent id;
  - the run id;
  - `tainted=true`;
  - the taint source (tool name or quarantine).
- **Acceptance criteria.** A unit test reads the audit sink after such a call and finds those fields. A
  real-Postgres test confirms the row persists.
- **Source.** R9c-taint.

### DATA-TL-02: Pre-approvals and usage counters are stored durably, through Alembic (MUST)

- **Requirement.** Per-agent pre-approvals (SEC-TL-06) and per-user daily tool counters (FR-TL-02) persist across
  restarts and across gateway and worker processes.
  - Every schema change is an Alembic migration with a working `downgrade()`. No adapter DDL (CB-20).
  - Each store has a real in-memory adapter for the default suite.
- **Acceptance criteria**
  1. `tests/architecture/test_no_runtime_ddl.py` passes.
  2. `tests/load/test_migration_roundtrip_postgres.py` passes with the new revision(s).
  3. A real-Postgres test, built with `migrated_database()`, increments a counter concurrently from two
     connections without losing an increment.
- **Source.** R15, R9c; CLAUDE.md (CB-20).

### DATA-TL-03: Erasure and export cover tool-side user data (SHOULD)

- **Requirement**
  - Erasure removes the user's per-user files directory, pre-approvals they own, and their usage counters.
  - Export includes their pre-approvals.
  - Team-owned pre-approvals survive their author leaving (R13a).
- **Acceptance criteria.** An erasure test leaves no row or directory keyed to the user. The team-agent test keeps
  the team's pre-approvals.
- **Source.** R13a, R20, R21 (Storage module owns the erasure/export path).
