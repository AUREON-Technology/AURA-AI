# Tools module: requirement traceability and test matrix (DISCOVER, 2026-12-10)

**Status values**

| Status | Meaning |
|---|---|
| PASS | Shown by a test or probe run in this audit. All runs were local, on a Windows host, against in-memory adapters; none against a live target |
| PARTIAL | Part of the requirement exists and is evidenced; the rest is missing |
| GAP | Not built, or shown not to hold |
| UNVERIFIABLE | Cannot be settled with the access this audit had |
| NOT APPLICABLE | Does not apply |

Backend paths are relative to `aura_backend/`, client paths to `aura_client/lib/`. Requirements are defined in
`03-requirements-and-acceptance-criteria.md`, findings in `04-gap-and-risk-register.md`, and work packages in
`05-implementation-plan.md`.

## 1. Traceability

| Requirement | Current evidence | Status | Gap (finding) | Verification (WP) |
|---|---|---|---|---|
| SEC-TL-01 Ops read tools only for Super-Admin and Developer | `tools/ops.py:353-369` and `292-305`, `tools/ops_deploy.py:96-104` declare no capability. `security/role_capabilities.py:19-35` has no ops capability. Probe: a no-capability caller is offered the tools and gets `policy_ok` | **GAP** | TL-001 | Role-matrix unit tests; direct-execute security test; probe re-run (WP-TL-01) |
| SEC-TL-02 Boot refuses ungated ops config | The only refusal is at `config/settings.py:3439-3443`, under `AURA_ENGINEER_FOR_CUSTOMERS` only | **GAP** | TL-001 | Settings-validation test (WP-TL-01) |
| SEC-TL-03 Third-party knowledge results taint | `tools/builtin.py:269-282`: no tag, origin not read. Chunk `source_type` exists (`domain/knowledge.py:570-572`) | **GAP** | TL-004 | Poisoned-`drive`-chunk security test; `upload` control; ordering test (WP-TL-05) |
| SEC-TL-04 Write after third-party content asks once; own content prompt-free | Tainted side effect gives confirm (`tools/policy.py:265-268`). One-shot digest-bound approval (`execution/confirmations.py:106`; `test_confirmation_binding` passed in batch A). Untainted CRUD is prompt-free (`policy.py:280`). Missing: the knowledge-side trigger | **PARTIAL** | TL-004 | Same test as SEC-TL-03, asserting one hold and one execution (WP-TL-05) |
| SEC-TL-05 Per-user files root; shared root refused in production | Per-user mode exists (`config/settings.py:1262-1267`). Validation checks shape only (`3460-3464`). No production refusal. No two-user Linux test | **PARTIAL** | TL-005 | Settings tests; two-user API test on Linux (WP-TL-06) |
| SEC-TL-06 Pre-approved tools on tainted unattended runs, with guardrails | No pre-approval code in `aura_core`. No unattended runner | **GAP** | TL-011 | Policy matrix tests; runner tests (WP-TL-03) |
| SEC-TL-07 ADR for the ADR-006 exception | No such ADR under `docs/architecture/` | **GAP** | TL-011, TL-014 | ADR Accepted with a unique number (WP-TL-02) |
| SEC-TL-08 Team-agent tool scope and membership rechecks | The team-scope personal-data deny exists (`tools/policy.py:118-123`). No team agents and no unattended team runs exist | **PARTIAL** | TL-013 | Runner and policy tests; API 403 and member-removal tests (WP-TL-09) |
| SEC-TL-09 Existing controls do not regress | Batch A and B security suites passed locally (SSRF, open_guarded pinning, concurrent taint, result and failure guard, confirmation binding, audit effects, MCP). None of these were among the failures | **PASS** (local Windows only; Linux UNVERIFIED) | TL-007 (evidence) | Linux CI run (WP-TL-04) |
| FR-TL-01 2 of 4 tool slots per user | The mechanism exists (`config/settings.py:1248-1254`). The value is `0` (off) | **PARTIAL** | TL-009 | Existing concurrency tests at 2/4; production-profile settings test (WP-TL-07) |
| FR-TL-02 Per-plan daily caps on `web_search` / `fetch_url`, shared with unattended runs | `PlanLimits` has no tool fields (`domain/plans.py:46-60`). `PlanService` admits messages and tokens only | **GAP** | TL-012 | `FrozenClock` cap tests; shared-counter test; real-Postgres increment test (WP-TL-08) |
| FR-TL-03 Unattended approval: pause, push, expire | The interactive hold and expiry exist (`PendingConfirmationStore`; TTL 1 h default). No unattended runner exists | **GAP** | TL-011 | Runner pause/push/expiry test (WP-TL-03) |
| FR-TL-04 Unattended runs use the same tool policy | No unattended runner exists to check. The single execution path holds for interactive turns (`kernel.py:1388-1398`; `execution/engine.py:700-740`) | **GAP** | TL-011 | Architecture test; capability-denial test on an unattended run (WP-TL-03) |
| NFR-TL-01 Metrics count once; held calls separate | Probe: one call gives `2.0` (`registry.py:813-822` plus `metrics.py:912-917`). Held calls map to `error` | **GAP** | TL-002 | Unit test; probe gives `1.0` (WP-TL-12) |
| NFR-TL-02 Live tool set and config evidenced | No committed `GET /api/v3/tools` output. `docs/deployment/tool-inventory.md` is open | **GAP** | TL-006 | Dated evidence file per target (WP-TL-00, WP-TL-13) |
| NFR-TL-03 Readiness lists tool groups | `/health/ready` has no tool block. Registration is silent per tool (`container.py:2368-2385` is the only warning) | **GAP** | TL-006 | Readiness payload test (WP-TL-13) |
| NFR-TL-04 Tool suites green on Linux in CI | 2689 tests: 2564 passed, 71 failed, 37 errors, 17 skipped, all attributed to the host or location. No Linux run; CI unavailable (CB-44) | **UNVERIFIABLE** | TL-007 | Linux CI run link (WP-TL-04) |
| UX-TL-01 Chips from executed calls, with 4 outcome states | `tool_call_chip.dart:30-141` has no outcome state. Step frames carry real status (`turn_meta.dart:351-376`) | **GAP** | TL-003 | Backend frame test; Flutter widget tests; manual screen-reader check (WP-TL-10) |
| UX-TL-02 No chip from model-intent frames | Chips are built from `tool_calls` frames (`chat_repository.dart:1128-1134`), which are informational (`kernel.py:1388-1398`) | **GAP** | TL-003 | Repository/widget test (WP-TL-10) |
| UX-TL-03 Settings lists enabled tools | No screen lists tools. `GET /tools` is display-only (`api/v3.py:2436-2463`) | **GAP** | TL-008 | Backend list-by-role test; widget test (WP-TL-11) |
| UX-TL-04 Run summary flags tainted pre-approved calls | No unattended runs and no run summary for them | **GAP** | TL-011 | Runner and widget tests (WP-TL-03) |
| UX-TL-05 Cap refusal explained | No caps exist | **GAP** | TL-012 | Kernel turn test; chip state (WP-TL-08, WP-TL-10) |
| UX-TL-06 Delete wording matches behaviour | The tool says "permanently delete"; the server keeps a soft tombstone (`tools/records.py:308-334`) | **GAP** | TL-010 | Description test (WP-TL-14) |
| DATA-TL-01 Audit of each tainted pre-approved call | The audit row has digest, target and effect (`registry.py:1017-1070`; `test_tool_audit_effects` passed in batch A). Pre-approval, run and taint-source fields are absent | **PARTIAL** | TL-011 | Audit-sink unit test; real-Postgres persistence (WP-TL-03) |
| DATA-TL-02 Pre-approvals and counters durable through Alembic | Neither store exists. The Alembic-only rule is enforced (`tests/architecture/test_no_runtime_ddl.py`) | **GAP** | TL-011, TL-012 | Migration roundtrip; real-Postgres concurrency test (WP-TL-03, WP-TL-08) |
| DATA-TL-03 Erasure and export cover tool-side data | Erasure of the per-user files directory was not traced in this audit (Storage owns it). Pre-approvals and counters do not exist yet | **UNVERIFIABLE** | TL-011, TL-012 (and the Storage report) | Erasure and export tests (WP-TL-03, WP-TL-08, Storage) |

**Totals over 26 requirements**

| Status | Count | Caveat |
|---|---|---|
| PASS | 1 | Local only |
| PARTIAL | 5 | |
| GAP | 18 | |
| UNVERIFIABLE | 2 | |
| NOT APPLICABLE | 0 | |

## 2. Test matrix

### 2.1 Existing tests that already carry weight (run in this audit)

| Area | Tests | Result here |
|---|---|---|
| Policy and confirmation | `test_tool_policy_rules`, `test_autonomy_profile`, `test_host_routed_policy`, `test_workspace_local_policy`, `test_confirmation_binding`, `test_confirmation_custom_agent`, `test_approval_hold` | Passed, except 5 Windows `O_DIRECTORY` failures in `test_tool_policy_rules` (2) and `test_autonomy_profile` (3) |
| Network and taint | `tests/security/test_ssrf.py`, `test_open_guarded_pinning`, `tests/security/test_concurrent_taint.py`, `test_history_summary_taint` | Passed |
| Output and audit | `test_tool_result_guard`, `test_tool_failure_guard`, `test_tool_audit_effects`, `test_mcp_bridge_audit_target` | Passed |
| Grants and registration | `test_tool_inventory_script`, `test_agent_tool_integrity`, `test_tools_review_engine`, `test_tools_listing_filters`, workspace-local and open-tool architecture pins | Passed, except `test_celery_workers_run_no_user_tools` (Windows path separators) |
| Tool modules | web_search, ops, personal-OS records and tools, graph, extract, media, drift, eval, research, delegation, planning, timezone, MCP, analysis, open_pure | Passed (skips for optional dependencies only) |

### 2.2 Tests to add

| # | Test | Type | Requirement | WP |
|---|---|---|---|---|
| T-01 | Ops tools are offered and allowed only to SuperAdmin and Developer, on every persona | Unit (real registry, `_tool_declarations`) | SEC-TL-01 | WP-TL-01 |
| T-02 | A direct `registry.execute` of `query_telemetry` by a plain user is denied and audited | Security | SEC-TL-01 | WP-TL-01 |
| T-03 | Settings refuse an ops source with no staff capability holder | Unit (settings) | SEC-TL-02 | WP-TL-01 |
| T-04 | A poisoned `drive` chunk without trigger phrases, then `search_knowledge`, then `delete_task`, is held; an `upload`-only control runs | Security | SEC-TL-03, SEC-TL-04 | WP-TL-05 |
| T-05 | Production with a shared files root is refused; per-user or acknowledged is accepted | Unit (settings) | SEC-TL-05 | WP-TL-06 |
| T-06 | Two users, per-user mode: no cross-listing or reading through any file or workspace tool, including `..` and symlinks | API, on Linux | SEC-TL-05 | WP-TL-06 |
| T-07 | Pre-approval policy matrix (pre-approved or not, tainted or not, unattended or interactive, revoked, other agent) | Unit | SEC-TL-06 | WP-TL-03 |
| T-08 | An unattended hold pauses, pushes and expires; a late approval is refused | Unit (`FrozenClock`) | FR-TL-03 | WP-TL-03 |
| T-09 | Unattended runs reach tools only through `ExecutionEngine` | Architecture | FR-TL-04 | WP-TL-03 |
| T-10 | The audit row of a tainted pre-approved call has pre-approval, run and taint-source fields | Unit, plus real-Postgres | DATA-TL-01 | WP-TL-03 |
| T-11 | Pre-approval store and usage-counter migrations roundtrip; concurrent increment loses nothing | Real-Postgres (`migrated_database()`) / load | DATA-TL-02 | WP-TL-03, WP-TL-08 |
| T-12 | Team-agent unattended run: personal-data tool denied; non-admin pre-approval gets 403; removed member's run is cancelled | Unit and API | SEC-TL-08 | WP-TL-09 |
| T-13 | Production profile resolves to `user_max_parallel=2`, `max_parallel=4` | Unit (settings) | FR-TL-01 | WP-TL-07 |
| T-14 | Daily cap: N+1 refused with its own error kind, reset next day, shared across interactive and unattended, `research_topic` counted | Unit (`FrozenClock`) | FR-TL-02, UX-TL-05 | WP-TL-08 |
| T-15 | One call gives one increment; a held call gives the `needs_confirmation` outcome | Unit (metrics on) | NFR-TL-01 | WP-TL-12 |
| T-16 | Per-call result frame payload for done, failed, refused and awaiting approval | Unit (kernel turn) | UX-TL-01 | WP-TL-10 |
| T-17 | Chip renders 4 states with semantic labels; no chip from a bare `tool_calls` frame | Flutter widget | UX-TL-01, UX-TL-02 | WP-TL-10 |
| T-18 | Enabled-tools listing by role, and the Settings screen | Unit, plus Flutter widget | UX-TL-03 | WP-TL-11 |
| T-19 | Readiness payload lists tool groups and why each is off | Unit | NFR-TL-03 | WP-TL-13 |
| T-20 | ADR numbers are unique | Doc/architecture | SEC-TL-07 | WP-TL-02, WP-TL-14 |

### 2.3 Evidence that cannot come from `pytest`

| Evidence | Requirement | Who |
|---|---|---|
| `GET /api/v3/tools` (plain-user and staff) and tool-variable presence per live target | NFR-TL-02 | Owner (WP-TL-00, WP-TL-13) |
| Linux CI run of batches A to C | NFR-TL-04, SEC-TL-09 | CI, or a Linux host (WP-TL-04) |
| Screen-reader announcement of chip states on a device | UX-TL-01 | Manual device check (WP-TL-10) |
| A real planner model choosing tools sensibly | not a requirement here; noted | Not tested in this audit (scripted planner only) |
