# Tools module: production-readiness report, executive summary (DISCOVER, 2026-12-10)

**Mode:** DISCOVER (read-only). **Base:** `main` at `a4db16dd`, worktree branch `Anas/module-readiness-tools-c2745a`.
**Verdict: NO-SHIP.** Two P1 findings are open (TL-001, TL-011). Details below.

Backend paths are relative to `aura_backend/`; client paths to `aura_client/lib/`. Owner decisions are cited by ID from
[02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).

## 1. Scope

In scope: every tool that the chat/agent kernel can call through `ToolRegistry.execute`
(`aura_core/tools/registry.py:359-735`). That covers utility, planning, Personal-OS proposals and CRUD, memory,
knowledge, session, files/media, workspace readers (ADR-045), network tools, analysis and open-pure tools, graph,
delegation/research, ops (ADR-049), extraction (ADR-038) and the MCP bridge. It also covers the shared machinery:
registration, policy, confirmation, audit, metrics, and the client surfaces that show tool use.

Out of scope: Engineer-only tools (sandbox, git, GitHub, host daemon, cloud workspaces). They are audited in
`docs/audits/engineer-module-readiness.md` and appear here only where they share the registry, policy, audit or
confirmation path.

The 2026-12-03 audit (`docs/module-readiness/tools-backend-integration/api-inventory-and-tool-gaps/2026-12-03/`) was
used only as hints (decision D-1). Every point taken from it was re-checked against current code.

## 2. What was run

All commands ran on the Windows 11 dev host from `aura_backend/` in this worktree, with the local `.venv`
interpreter, `PYTHONUTF8=1` and `TMP`/`TEMP` on `E:`. **Nothing was run against a live target.** Backend CI is not
available (CB-44), so no Linux run exists for this audit.

| Batch | Files | Tests | Passed | Failed | Errors | Skipped | Time |
|---|---|---|---|---|---|---|---|
| A: core tool infrastructure (policy, registry, confirmation, audit, guard, SSRF, architecture) | 34 | 983 | 976 | 7 | 0 | 0 | 202.4 s |
| B: tool modules (web search, ops, records, graph, extract, media, MCP, analysis, open tools, approval hold, ...) | 29 | 954 | 850 | 52 | 37 | 15 | 183.6 s |
| C: open-tools suites and two architecture tests | 8 | 752 | 738 | 12 | 0 | 2 | 162.1 s |
| **Total** | **71** | **2689** | **2564** | **71** | **37** | **17** | |

**Every failure and error traces to the Windows host or to the worktree location, not to product code** (TL-007):

- `os.O_DIRECTORY` is POSIX-only (`aura_core/adapters/sandbox_fs.py:50,81`). This breaks `write_file` and the
  Engineer sandbox path.
- `/bin/true` and `python3` are absent on Windows.
- A cwd containing a space (`E:\AURA AI\...`) breaks the sandbox shell.
- A filename containing `\n` is invalid on Windows.
- Backslash path separators break one architecture test.
- One `WinError 32`: a file is locked during process-group kill.
- One architecture test skips paths containing `.claude`, and this worktree lives under `.claude/worktrees/`.
- Four timeout assertions probably fail because of Windows' coarse clock. This is **inferred, not proven**.

One Batch B failure (`TestStaleContext::test_write_files_does_not_leave_a_stale_baseline_behind`) had a truncated
message. It is probably the same `O_DIRECTORY` path, but that is **not confirmed**. None of these tests were re-run
on Linux. Their Linux result is **UNVERIFIED**.

Three probes ran against an in-memory booted container. No network call was made.

| Probe | Result |
|---|---|
| Ops exposure (`AURA_OPS_LOKI_URL` set to an example host) | `query_telemetry` and `check_platform_health` are registered, **offered to a caller with no capabilities**, and policy returns `allowed=True, requires_confirmation=False, policy_ok` (TL-001) |
| Metrics (one `calculator` call in one turn) | `tool_calls_total{tool="calculator",outcome="ok"} = 2.0` (TL-002) |
| Inventory | 96 tools registered with test defaults; 114 with files root, HTTP allowlist, weather and web search set |

## 3. Findings by severity

| Severity | Count | IDs |
|---|---|---|
| P0 Critical | 0 confirmed | TL-001 becomes **P0** if any multi-user target sets an `AURA_OPS_*` telemetry URL or Railway ids (UNVERIFIABLE from here) |
| P1 High | 2 | TL-001 (ops tools have no capability gate), TL-011 (no per-agent tool pre-approval and no ADR for the R9c-taint exception, while unattended runs are in this release) |
| P2 Medium | 9 | TL-002, TL-003, TL-004, TL-005, TL-006, TL-008, TL-009, TL-012, TL-013 |
| P3 Low | 3 | TL-007, TL-010, TL-014 |

TL-008 and TL-009 were P3 in discovery. They are raised to P2 because R16 and R15 make the missing behaviour a
committed requirement for this release. TL-011 to TL-014 are new: decisions taken today require behaviour that does
not exist yet, or (TL-014) a documentation defect found while checking ADR numbers.

Verified OK, and not raised as findings:

- SSRF controls on `fetch_url` and `web_search`.
- Path containment after symlink resolution.
- Argument and output-schema validation, and size caps.
- The output guard fails closed, and failure text is guarded.
- Model-emitted tool calls are never dispatched (ADR-006).
- Confirmation binding: one-shot atomic claim with an argument digest.
- An `attempted` audit row is written before every side effect.
- MCP tools are default-deny, and open-exec tools are gated by the sandbox.
- Records, memory, graph, session and drift are owner-scoped.
- Safety cannot be turned off in staging or production.

All of these rest on local, in-memory evidence only.

## 4. Verdict against the release gate

The gate is **NO-SHIP while any P0 or P1 is open.**

- **TL-001 is open.** `query_telemetry` declares no `required_capability` (`aura_core/tools/ops.py:353-369`). The
  only guard is a boot refusal that runs solely under `AURA_ENGINEER_FOR_CUSTOMERS`
  (`aura_core/config/settings.py:3439-3443`).
- **TL-011 is open.** Unattended runs (R9) ship in this release, and R9c/R9c-taint require per-agent tool
  pre-approval. That approval must be honoured on tainted runs as an ADR-006 exception. No pre-approval mechanism
  exists in `aura_core` (no match for `pre_approv` or `preapprov`), and no ADR records the exception.

**Verdict: NO-SHIP.**

## 5. What would change the verdict

1. **WP-TL-00, now, an owner step:** confirm whether any multi-user target sets `AURA_OPS_LOKI_URL`,
   `AURA_OPS_PROMETHEUS_URL`, `AURA_OPS_TEMPO_URL` or `AURA_OPS_RAILWAY_*`. If one does, unset them until WP-TL-01
   lands (TL-001 would be P0 there).
2. **WP-TL-01 (TL-001, D-2).** A server-side capability on `query_telemetry`, `check_platform_health` and
   `list_workflow_runs`, granted only to the SuperAdmin and Developer roles. A test must show a plain user is
   neither offered nor allowed these tools.
3. **WP-TL-02 and WP-TL-03 (TL-011, R9c, R9c-taint).** The ADR amending ADR-006 must be written and accepted
   first. Per-agent pre-approval must then be built with its guardrails: named tools only, an audit row for every
   pre-approved call on a tainted run, a flag in the run summary, and a pause/push/expire flow for anything not
   pre-approved. The alternative is to take unattended runs out of this release; that is an owner decision.
4. **WP-TL-04.** A Linux run (CI or a Linux host) of batches A to C. It must show that the 71 failures and 37 errors
   are host-only.

P2 items do not block under the gate. Several are committed by today's decisions, though, and the implementation plan
puts them before GA: D-8 knowledge taint, R14 per-user files, R15 limits, R16 chips and tool list. The live evidence
gap (TL-006) must be closed before VERIFY mode can mark anything PASS on a live target.

## 6. Decisions that apply

| ID | What it decides for Tools | Findings / requirements |
|---|---|---|
| D-2 | Ops read tools go to **Super-Admin and Developer**, enforced by a capability on the tools | TL-001; SEC-TL-01, SEC-TL-02 |
| D-8 | Third-party knowledge results (Drive, URL ingestion) mark the turn `may_taint`; a later create/update/delete asks once; the user's own uploads stay prompt-free | TL-004; SEC-TL-03, SEC-TL-04 |
| R9, R9a, R9b | Recurring and event-triggered (AURA-internal and GitHub) unattended runs exist in this release, with guardrails | TL-011, TL-012; FR-TL-03, FR-TL-04 |
| R9c | The owner pre-approves specific tools per agent; any other approval pauses, pushes and expires | TL-011; FR-TL-03, SEC-TL-06 |
| R9c-taint | Pre-approvals are honoured on tainted unattended runs. This is an **ADR-006 exception and an accepted risk (owner: product owner)**, and it needs its own ADR | TL-011; SEC-TL-06, SEC-TL-07, DATA-TL-01, UX-TL-04 |
| R13a | Team agents are team-owned; only team admins pre-approve; scheduled/triggered runs use team data only; members run under their own scope with D-4 rechecks | TL-013; SEC-TL-08 |
| D-4 | Membership is rechecked at every start, approve and retry | TL-013; SEC-TL-08 |
| R14 | Files root split per user; a shared root in production refuses to start unless acknowledged | TL-005; SEC-TL-05 |
| R15 | At most 2 of the 4 tool slots per user; per-plan daily caps on `web_search` and `fetch_url`, shared with unattended runs | TL-009, TL-012; FR-TL-01, FR-TL-02, DATA-TL-02, UX-TL-05 |
| R16 | Chips show executed calls with outcome; Settings lists the user's enabled tools | TL-003, TL-008; UX-TL-01 to UX-TL-03 |

Open questions E-1 to E-5 from discovery are all resolved by these decisions (see `04-gap-and-risk-register.md`
section 3). Three new questions are recorded there (O-1 to O-3). The most material is O-1: which knowledge
`source_type` values count as "third-party" under D-8.

## 7. Report set

| File | Content |
|---|---|
| `00-executive-summary.md` | This file |
| `01-as-is-system-map.md` | Layers, inventory, execution path, two end-to-end traces |
| `03-requirements-and-acceptance-criteria.md` | SEC/FR/NFR/UX/DATA requirements with testable criteria |
| `04-gap-and-risk-register.md` | TL-001 to TL-014, accepted risk, resolved and open questions |
| `05-implementation-plan.md` | WP-TL-00 to WP-TL-14 by release stage |
| `06-requirement-traceability-and-test-matrix.md` | Requirement, evidence, status, verification |

`07-production-readiness-report.md` is not written, because VERIFY mode was not run.

## Update after this report was written (2026-12-10)

The owner answered the open questions O-1, O-2 and O-3 the same day: see F-3, F-2 and F-1 in [the decision log](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md). In short: telemetry tools are gated on a dedicated `AURA_OPS_READ_ROLES` list (F-1); D-8 applies to automatic retrieval as well as `search_knowledge` (F-2); every knowledge source type except `upload`, `conversation` and `internal` counts as third-party (F-3). Where the register below still lists these as open, the decision log wins. Verdict unchanged: NO-SHIP.
