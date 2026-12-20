# Tools module: gap and risk register (DISCOVER, 2026-12-10)

Base: `main` at `a4db16dd`. Backend paths are relative to `aura_backend/`, client paths to `aura_client/lib/`.
Decisions are cited by ID from
[02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).

**Severity scale**

| Level | Meaning |
|---|---|
| P0 | Critical. Exploitable now, or data loss. |
| P1 | High. Blocks release under the gate. |
| P2 | Medium. Fix before GA. |
| P3 | Low. |

**Status values**

| Status | Meaning |
|---|---|
| OPEN | No approved correction yet. |
| OPEN, CORRECTION APPROVED | The owner chose the fix today; it is not built. |
| VERIFICATION GAP | No defect is shown, but the evidence is missing. |

"Reproduced" means a probe or test in this audit showed the behaviour. "Read in code" means it was established by
reading code only.

## 1. Summary

| ID | Sev | Title | Status | Decision |
|---|---|---|---|---|
| TL-001 | **P1** (P0 if live-configured) | Ops read tools have no capability gate and are offered to every user | FIXED IN CODE, tested locally, not deployed (2026-12-13) | D-2 |
| TL-002 | P2 | Tool metrics double counted; held calls counted as errors | FIXED IN CODE, tested locally (2026-12-13) | none needed |
| TL-003 | P2 | Chips show model intent, not executed calls, and no outcome | FIXED in code, tested locally; device screen-reader check open (2026-12-13) | R16 |
| TL-004 | P2 | Third-party knowledge output does not taint the turn | FIXED IN CODE (`4225959e`), tested | D-8 |
| TL-005 | P2 (P1 if live-configured) | One shared files directory across users by default | FIXED IN CODE, isolation proven locally (2026-12-13) | R14 |
| TL-006 | P2 | No evidence of the live tool set or live behaviour | VERIFICATION GAP | none (owner step) |
| TL-007 | P3 | Tool suites not portable to Windows hosts or `.claude/` worktrees | OPEN | none needed |
| TL-008 | P2 (was P3) | No list of enabled tools for users or operators | backend, readiness block and console Tools tab done (tested locally; e2e on the mock gateway); the app's Settings screen is Flutter, not built (2026-12-17) | R16 |
| TL-009 | P2 (was P3) | Per-user tool concurrency is off | FIXED IN CODE (production default 2), tested | R15 |
| TL-010 | P3 | Minor hardening items | OPEN | none needed |
| TL-011 | **P1** (new) | No per-agent tool pre-approval and no ADR for the R9c-taint exception | BRANCH BUILT AND TESTED, dormant (2026-12-17; ADR-077 accepted); live only once the unattended runner sets `unattended` | R9, R9c, R9c-taint |
| TL-012 | P2 (new) | No per-plan daily caps on `web_search` / `fetch_url` | MECHANISM BUILT, per-plan figures not set (2026-12-13) | R15 |
| TL-013 | P2 (new) | No tool scoping for team-owned agents and their unattended runs | OPEN, blocked on team-owned agents (WP-AG-10); criterion 1 already enforced and pinned (2026-12-17) | R13a, D-4 |
| TL-014 | P3 (new) | ADR number 061 is used by two different ADRs | CLOSED, not renumbered: R10 decided both keep their number (owner confirmed again 2026-12-20, also for 073 and 074); `00-overview.md` disambiguates and a test blocks new pairs (2026-12-17) | none needed |

Counts: P0 0 confirmed, **P1 2**, P2 9, P3 3.

## 2. Findings

### TL-001: Ops read tools are offered to every user's default persona with no capability gate (P1; P0 if live-configured)

- **Evidence (read in code and reproduced)**
  - `aura_core/tools/ops.py:353-369`: `query_telemetry` is declared CONFIDENTIAL and read-only, with **no
    `required_capability`**. It reads Loki, Prometheus, Tempo and Railway with the operator's token
    (`ops.py:287-289`).
  - `check_platform_health` (`ops.py:292-305`) and `list_workflow_runs` (`tools/ops_deploy.py:96-104`) also have
    no capability.
  - The orchestrator persona has `allowed_tools=None` and `risk_ceiling=SYSTEM` (`agents/registry.py:350-352`).
  - The policy's CONFIDENTIAL rule applies only to side effects (`tools/policy.py:273-278`).
  - Probe: with `AURA_OPS_LOKI_URL` set, a caller with no capabilities is offered both `query_telemetry` and
    `check_platform_health`. Policy returns `allowed=True, requires_confirmation=False, policy_ok`.
  - The only guard is the boot refusal at `config/settings.py:3439-3443`, and it runs only under
    `AURA_ENGINEER_FOR_CUSTOMERS`.
  - `security/role_capabilities.py:19-35` defines no capability that the SuperAdmin and Developer roles share
    and other roles lack. `Developer` exists as a role (`plans/service.py:47`).
- **Impact.** On any deployment with an ops source configured, any signed-in user can ask AURA to read the
  operator's logs, metrics and traces. Those hold every tenant's data. The calls also spend operator API quota.
  This is a cross-tenant disclosure.
- **Live exposure: UNVERIFIABLE.** Both compose files pass `AURA_OPS_LOKI_URL` through
  (`deploy/docker-compose.prod.yml:837-841`). The Railway values are unknown. **Treat as P0 on any multi-user
  target where an ops source is set.**
- **Root cause.** The ops read tools were scoped by persona grant (`_ENGINEER_OPS_TOOLS`,
  `agents/registry.py:305-307`). The unrestricted orchestrator bypasses persona grants by design, and the tools
  carry no capability. `docs/deployment/desktop-engineer-customers.md:19` frames the risk as Engineer-only.
- **Correction (approved, D-2)**
  - Add a new capability (name to be chosen, for example `ops.read`) granted in `capabilities_for_role` to
    `SuperAdmin` and `Developer` only.
  - Set it as `required_capability` on all three tools.
  - Add a settings refusal for a configured ops source whose capability no staff role holds (SEC-TL-02).
  - Immediate containment, an owner step: unset `AURA_OPS_*` on multi-user targets until the fix ships.
  - See O-3 on whether `Developer` is staff-only everywhere.
- **Verification**
  - Unit and security tests per SEC-TL-01 (offered/denied by role; a direct execute is denied and audited).
  - Re-run the ops-exposure probe and expect `offered: False False` for a plain user.
  - Capture live config presence (NFR-TL-02).

### TL-002: Tool metrics are double counted, and held calls are counted as errors (P2)

- **Evidence (reproduced)**
  - `ToolRegistry._observe` increments `tool_calls_total` and observes `tool_duration` per call
    (`tools/registry.py:813-822`).
  - `Metrics.observe_turn` increments them again for every tool in the turn telemetry
    (`observability/metrics.py:912-917`). It is called every turn (`kernel/kernel.py:4391-4396`) with the same
    `Metrics` object.
  - Probe: one `calculator` call gives `tool_calls_total{tool="calculator",outcome="ok"} = 2.0`.
  - `observe_turn` maps `ok=False, allowed=True` to `error`, and a held call has exactly that shape.
- **Impact.** Rate, error-ratio and latency panels and alerts on tool calls are wrong. Every approval prompt
  inflates the error rate.
- **Root cause.** Two independent counting sites for one metric.
- **Correction.** Count only in the registry, or rename the turn-level series. Map `needs_confirmation` to its own
  outcome.
- **Verification.** NFR-TL-01 unit test. Re-run the metric probe and expect `1.0`.

### TL-003: Chat chips show model intent, not what ran, and never show the outcome (P2)

- **Evidence (read in code)**
  - Streaming chips come from `tool_calls` frames (`features/chat/data/chat_repository.dart:1128-1134`). The
    kernel emits those from the model's native tool-call deltas, which are "informational only" and never
    dispatched (`kernel/kernel.py:1388-1398`).
  - On the non-stream path, `tools_used` is names only, including denied, failed and held calls
    (`kernel.py:1078`; `api/v3.py:1089`).
  - `ToolCallChip` has no outcome state (`features/chat/presentation/widgets/tool_call_chip.dart:30-141`). Real
    step status exists only in the step list (`turn_meta.dart:351-376`).
- **Impact.** A user can see a "Delete Task" chip for a call that never ran or was refused. That contradicts the
  ADR-006 promise that model tool calls do not act. It is a truthfulness defect.
- **Root cause.** The chips were built on the earliest available stream signal, not on execution reports.
- **Correction (approved, R16)**
  - Emit a per-call result frame from the execution engine (tool, ok, error_kind, needs_confirmation).
  - Build chips only from executed or held calls, with four states: done, failed, refused, awaiting approval.
  - Each state gets a semantic label.
  - Stop building chips from `tool_calls` frames (UX-TL-01, UX-TL-02).
- **Verification.** Backend frame test, Flutter widget tests, and a manual screen-reader check on a device (it
  cannot be done headless).

### TL-004: Third-party knowledge output does not taint the turn, while unconfirmed record writes and deletes are allowed (P2)

- **Evidence (read in code; the attack is reasoned, not reproduced)**
  - `search_knowledge` has no `untrusted_content` or `may_taint` tag (`tools/builtin.py:269-282`) and never reads
    chunk origin. Each chunk does carry `metadata["source_type"]` (`domain/knowledge.py:570-572`), with values
    `upload`, `drive`, `web`, `rss`, `api`, `repository`, `conversation`, `internal` and `connector`
    (`domain/knowledge.py:55-65`).
  - Taint therefore depends only on the heuristic guard quarantining the text (`tools/registry.py:675-679`).
  - Untainted PERSONAL side effects run without confirmation (`tools/policy.py:270-280`), including `delete_*`
    (`tools/records.py:308-334`).
  - The same pattern already exists for synced records. `list_*` sets `context.tainted` when a row came from a
    third-party sync (`records.py:255-264`, AG-033).
- **Impact.** A Drive or URL-ingested document whose wording evades the heuristic could steer a plan to update or
  delete the user's records with no prompt.
- **Root cause.** Retrieval is trusted unless detected, and unconfirmed CRUD was accepted on 2026-12-03 (TB-01).
- **Correction (approved, D-8).** Apply the AG-033 pattern to `search_knowledge`:
  - add `MAY_TAINT_TAG`;
  - set `context.tainted = True` when any returned chunk's `source_type` is third-party;
  - keep `upload` prompt-free;
  - the existing `side_effect_in_tainted_context` rule then holds the write once (SEC-TL-03, SEC-TL-04).

  See O-1 (which source types count) and O-2 (the automatic RAG stage).
- **Verification.** SEC-TL-03 criterion 4: poisoned `drive` chunk, then `search_knowledge`, then `delete_task`,
  which must be held. An `upload`-only control case must run.

### TL-005: File and workspace tools share one directory across all users by default (P2; P1 if live-configured)

- **Evidence (read in code)**
  - `files_root` is one directory for all users unless `files_per_user=true` (`config/settings.py:1262-1267,
    1309-1310`).
  - Validation checks only path shape and that per-user mode has a root (`settings.py:3460-3464`).
  - The boot refusal for a root exists only under `AURA_ENGINEER_FOR_CUSTOMERS` (`settings.py:3448`).
  - Per-user mode is built, but was tested locally only (2026-12-03 audit, backlog 12). No two-user API test on
    Linux was found.
- **Impact.** When an operator sets a files root on a multi-user target, every user can list and read every other
  user's files through `list_files`, `read_file`, the media tools and 14 workspace readers.
- **Live exposure: UNVERIFIABLE** (NFR-TL-02).
- **Root cause.** Shared mode is the default, and nothing refuses it outside the Engineer-for-customers profile.
- **Correction (approved, R14).** Refuse `files_root` without `files_per_user` in staging/production unless an
  explicit acknowledgement flag is set (SEC-TL-05).
- **Verification.** Settings-validation tests, plus a two-user API test on Linux.

### TL-006: No evidence of the live tool set or live tool behaviour (P2, verification gap)

- **Evidence**
  - `docs/deployment/tool-inventory.md` and the earlier TB-01 item are still open.
  - No committed `GET /api/v3/tools` output exists for any target.
  - `/health/ready` has no tool block.
  - Backend CI is unavailable (CB-44).
  - ADR-036, 041, 044, 045 and 046 are "Proposed (built, not proven)".
- **Impact.** Whether TL-001 or TL-005 is live, and which tools users have, cannot be stated. Every behaviour
  claim in this report is local, in-memory evidence.
- **Correction.** The owner captures `GET /api/v3/tools` (plain-user and staff tokens) and variable presence per
  target (NFR-TL-02). Add a readiness block (NFR-TL-03).
- **Verification.** The output is committed under `docs/status/` or `docs/reports/`.

### TL-007: Tool suites are not portable to Windows hosts or to `.claude/` worktrees (P3)

- **Evidence (reproduced).** Across batches A to C: 71 failed and 37 errors out of 2689 tests. All of them were
  attributed to the host or location:
  - `os.O_DIRECTORY` (`adapters/sandbox_fs.py:50,81`);
  - `/bin/true` and `python3` absent;
  - a cwd containing a space;
  - a `\n` in a filename;
  - backslash separators (`tests/architecture/test_celery_workers_run_no_user_tools.py`);
  - `WinError 32`;
  - the `.claude` path skip in `tests/architecture/test_no_external_inference.py:205-207`.

  Four clock-related timeouts are inferred, not proven. One truncated failure is unconfirmed.
- **Impact.** No production impact is inferred, because production runs on Linux. That is **UNVERIFIED on Linux
  in this run**. Windows developers get red runs that hide real regressions.
- **Correction.** Mark POSIX-only tests, and normalise paths in the architecture test. Add a Windows fallback for
  `O_DIRECTORY` only if the sandbox is ever meant to run there.
- **Verification.** The same batches pass on Linux (NFR-TL-04). On Windows, only the marked tests skip.

### TL-008: Users and operators cannot see which tools are enabled (P2, raised from P3 by R16)

- **Evidence (read in code)**
  - `tool_catalog_repository.dart` only decorates chips and cards. No screen lists tools.
  - `GET /tools` omits sensitivity, capability and availability, and ignores persona and team scope
    (`api/v3.py:2436-2463`; `tests/unit/test_tools_listing_filters.py`).
  - The console has no tool or policy view.
- **Impact.** Users cannot tell what AURA can do here. Operators need shell access to see the registered set,
  denylist or rules.
- **Correction (approved, R16).** Add a Settings list of the user's enabled tools, built from server-side grants,
  with approval markers (UX-TL-03). The console tools/policy page stays a SHOULD, after launch.
- **Verification.** Backend list test by role, and a Flutter widget test.

### TL-009: Per-user tool concurrency is off (P2, raised from P3 by R15)

- **Evidence (read in code).** `user_max_parallel` defaults to `0`, meaning off (`config/settings.py:1249-1254,
  1307`). ADR-061 left the production value open. One user's burst can hold all 4 global slots in a worker.
- **Correction (approved, R15).** Production runs with `user_max_parallel=2` and `max_parallel=4` (FR-TL-01).
- **Verification.** The existing `test_per_user_tool_concurrency*` tests, plus a settings test for the production
  profile.

### TL-010: Minor hardening items (P3)

- **Timed-out work keeps running.** CPU-bound pure tools run in `asyncio.to_thread`, which cannot be cancelled
  (`tools/analysis.py:6, 153-155`). Inputs are bounded, so the risk is thread-pool saturation only.
- **`get_weather` does not taint.** It is not `untrusted_content`, and it does not use the pinned transport
  (`tools/builtin.py:929-984`). The hosts are fixed, so SSRF does not apply, but third-party text reaches DATA
  without taint.
- **Reject uses the read rate-limit bucket.** `POST /approvals/{id}/reject` uses the `"read"` bucket
  (`api/approvals.py:123`) for a state change.
- **Deletes look permanent but are soft.** `delete_*` says "permanently delete", but the server keeps a soft
  tombstone. The app offers no undo (UX-TL-06).
- **Correction.** Each is a small change. Bundle them after launch.

### TL-011: No per-agent tool pre-approval, and no ADR for the R9c-taint exception, while unattended runs are in this release (P1, new)

- **Evidence (read in code)**
  - No `pre_approv`/`preapprov` match exists anywhere in `aura_core`.
  - No recurring or scheduled user-agent run exists in `aura_core/tasks`, `aura_core/agents` or
    `api/agent_tasks.py`. `aura_core/triggers/engine.py` is an outbox reaction loop.
  - No ADR under `docs/architecture/` amends ADR-006. ADR numbers run to 073. (2026-12-13: ADR-077 is written, Proposed, awaiting the owner.)
  - Today's policy always holds a tainted side effect (`tools/policy.py:265-268`), so an unattended run that read
    any third-party content could not act at all.
- **Impact.** R9 puts unattended runs in this release. Without pre-approvals, those runs cannot take any
  side-effecting step unattended. Building pre-approval without the ADR would leave the code contradicting
  ADR-006, with no recorded guardrails.
- **Root cause.** These are new decisions (R9, R9c, R9c-taint); nothing was built for them yet.
- **Correction (approved)**
  1. Write and accept the ADR amending ADR-006 (SEC-TL-07).
  2. Build per-agent, per-named-tool pre-approvals, stored through Alembic (DATA-TL-02).
  3. Add a policy branch for unattended runs: a pre-approved tool runs even when the run is tainted
     (SEC-TL-06); anything else is held, then paused, pushed and expired (FR-TL-03).
  4. Write audit rows (DATA-TL-01) and the run-summary flag (UX-TL-04).
- **Verification.** SEC-TL-06, FR-TL-03 and DATA-TL-01 tests. A real-Postgres test of the pre-approval store.
- **Gate note.** The owner may instead take unattended runs out of this release. That would downgrade TL-011, but
  it would contradict R9.

### TL-012: No per-plan daily caps on `web_search` and `fetch_url` (P2, new)

- **Evidence (read in code)**
  - `PlanLimits` (`domain/plans.py:46-60`) holds messages, seats, storage, `engineer` and tokens. It has no
    per-tool field.
  - `PlanService` (`plans/service.py`) admits messages and tokens only.
  - The only per-tool daily cap in the codebase is `extract_structured`'s (ADR-038).
  - `research_topic` calls web search and fetch internally, with no counter.
- **Impact.** External search and fetch use is unbounded per user, except through turn-level quotas. Unattended
  runs (R9) would add usage that nobody counts.
- **Correction (approved, R15)**
  - Add per-plan daily allowances for the two tools.
  - Keep a per-user daily counter checked in the registry, before dispatch, for every caller path, unattended
    runs included.
  - A team agent's unattended run counts against the team workspace's plan (R13a).
  - Return a distinct, readable refusal (FR-TL-02, UX-TL-05).
- **Dependency.** The plan catalogue and `PlanService` (owned by billing/plans) must expose the new limits.
- **Verification.** FR-TL-02 tests with `FrozenClock`, and a real-Postgres concurrent increment test
  (DATA-TL-02).

### TL-013: No tool scoping for team-owned agents and their unattended runs (P2, new)

- **Evidence (read in code)**
  - No `team_agent` or `team_owned` concept exists in `aura_core`.
  - The team-scope personal-data deny already exists (`tools/policy.py:118-123`). Nothing sets team scope for a
    scheduled or triggered run, because such runs do not exist.
  - Membership rechecks (D-4) belong to the Agents module. The tool side must receive the right `ToolContext`.
- **Impact.** Without explicit scoping, a team agent's unattended run could inherit its author's personal scope
  and data. A removed member's run could still act through tools.
- **Correction (approved, R13a, D-4)**
  - Unattended team runs build a team-scoped `ToolContext` that carries no personal owner.
  - Only team admins may set pre-approvals.
  - Membership is rechecked before dispatch at start, approve and retry (SEC-TL-08).
- **Verification.** SEC-TL-08 tests. This is shared with the Agents report, which owns the runner.

### TL-014: ADR number 061 is used by two ADRs (P3, new)

- **Evidence.** `docs/architecture/061-per-user-tool-concurrency.md` and
  `docs/architecture/061-project-tasks-analyst-handoff.md` both exist. This is the same defect the decisions file
  raised for 073.
- **Impact.** Citations of "ADR-061" are ambiguous. This report always means the tool-concurrency one. The new
  R9c-taint ADR must not reuse a number.
- **Correction.** Renumber one of the two, and update the references.
- **Verification.** An architecture/doc test that ADR numbers are unique, or a manual check.

## 3. Discovery questions E-1 to E-5: resolved

| Q | Question | Resolved by | Outcome |
|---|---|---|---|
| E-1 | Who may read operator telemetry and platform/CI status through chat | **D-2** | Super-Admin **and Developer**, by capability on the tools. The recommendation was Super-Admin only; the owner widened it |
| E-2 | Should third-party knowledge content taint the turn | **D-8** | Yes for third-party sources (Drive, URL ingestion); the user's own uploads stay prompt-free; TB-01 narrowed, not reversed |
| E-3 | Is a shared files directory acceptable on multi-user | **R14** | No: per-user split, and production refuses a shared root unless explicitly acknowledged |
| E-4 | Per-user concurrency share and network quotas | **R15** | 2 of 4 slots per user; per-plan daily caps on `web_search` and `fetch_url`, shared with unattended runs. `research_topic` and `get_weather` are not named; their internal calls count (FR-TL-02) |
| E-5 | Tool list and chip outcomes | **R16** | Yes to both: chips show executed calls with outcome; Settings lists enabled tools |

## 4. Accepted risk

| Risk | Decision | Owner | Status | Mitigation recorded |
|---|---|---|---|---|
| **Pre-approved tools run on tainted unattended runs**, so content written by a third party can influence a pre-approved side effect without a live confirmation. This is an explicit exception to ADR-006 | **R9c-taint** | Product owner | **ACCEPTED RISK.** Not yet recorded in an ADR, and not built (TL-011) | Needs an ADR before build (SEC-TL-07). Proposed minimum, made MUST here: named tools per agent only (SEC-TL-06); every pre-approved call on a tainted run audit-logged (DATA-TL-01); flagged in the run summary to the owner (UX-TL-04). Additional advice, not decided: keep record `delete_*` and anything CONFIDENTIAL+ out of what may be pre-approved |

The other two accepted risks in the decisions file (R3 pairing key, R19 backup region) do not touch the Tools
module.

## 5. New open questions (for the owner)

| ID | Question | Why it matters | Recommendation |
|---|---|---|---|
| O-1 | Which knowledge `source_type` values count as "third-party" under D-8? D-8 names Drive and URL ingestion | `rss`, `api`, `connector` and `repository` are also external | Taint on everything except `upload`, `conversation` and `internal` |
| O-2 | Does D-8 also apply to the automatic retrieval stage, not only the `search_knowledge` tool? | The kernel's pre-turn retrieval taints only when the guard detects something (`kernel/kernel.py:3791`). A Drive chunk injected there would not taint a later write in the same turn | Yes, apply the same `source_type` rule there, so the protection does not depend on whether the planner used the tool |
| O-3 | Is the `Developer` role staff-only on every target? | D-2 grants ops telemetry to `Developer`. If a customer account can hold that role, TL-001's exposure returns | Confirm. If not staff-only, gate on a dedicated role list (`AURA_OPS_READ_ROLES`) instead |
