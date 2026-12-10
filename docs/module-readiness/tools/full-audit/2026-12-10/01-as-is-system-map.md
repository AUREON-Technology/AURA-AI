# Tools module: as-is system map (DISCOVER, 2026-12-10)

Base: `main` at `a4db16dd`. Backend paths are relative to `aura_backend/`, client paths to `aura_client/lib/`.
Everything here was read from current code, or produced by the probes listed in `00-executive-summary.md` section 2.
Nothing describes a live deployment. The live tool set is **UNVERIFIABLE** from this audit (TL-006).

## 1. Layer map

| Layer | Component | Location | Role |
|---|---|---|---|
| Domain | `ToolSpec`, `ToolSensitivity`, `ToolContext`, tag constants, `may_taint()` | `aura_core/domain/tools.py` (e.g. `may_taint` at 70-73, sensitivity at 76+) | What a tool is: name, schema, sensitivity, side effect, capability, timeout, result cap, tags |
| Engine | `ToolRegistry` | `aura_core/tools/registry.py:359-735` | Resolve, validate, apply policy, hold, run, post-process, audit, metrics |
| Engine | `ToolPolicy.evaluate` | `aura_core/tools/policy.py:100-280` | The ordered allow/deny/confirm decision |
| Engine | Tool groups | `aura_core/tools/builtin.py` (`default_tools` 992-1154), `records.py`, `ops.py`, `ops_deploy.py`, `analysis.py`, `websearch.py`, `graph_tools.py`, `coding.py` (MCP bridge 3835-3911), `confinement.py` | Tool definitions |
| Engine | `ExecutionEngine._dispatch` | `aura_core/execution/engine.py:700-740` | The only caller of `registry.execute` on the chat path |
| Engine | `PendingConfirmationStore`, `ConfirmationGrant` | `aura_core/execution/confirmations.py` (grant at 106) | Held-call lifecycle and approval binding |
| Engine | `AIKernel` | `aura_core/kernel/kernel.py` (tool declarations 2627-2669; model tool calls informational at 1388-1398; per-turn cap 3137-3140) | Plans, executes, generates |
| Wiring | `Container._build_tools`, `Container.startup` | `aura_core/container.py:2387-2491`, MCP at `3061-3081`, open-exec gate `2368-2385` | Registers each group when its flag or dependency is present |
| Config | `ToolsSettings`, `OpsSettings`, validation | `aura_core/config/settings.py` (tools 1248-1310; validation 3435-3470; safety on in prod 3531-3532) | Flags, limits, boot refusals |
| Security | `capabilities_for_role` | `aura_core/security/role_capabilities.py:19-35` | Grants `admin.act`, `admin.super`, `engineer_agent`, `project_data` by role. There is **no ops-read capability** |
| API | `/api/v3/chat`, `GET /api/v3/tools`, `/approvals`, `/agents/stop-all` | `aura_core/api/v3.py` (tools list 2436-2463; stop-all 2969-3044), `aura_core/api/approvals.py:120-140` | HTTP surface |
| Observability | Tool metrics | `aura_core/observability/metrics.py:694-706`, `observe_turn` 912-917 | Counters and histograms |
| Client | Chips, confirmation card, step list, catalog, composer toggle | `features/chat/presentation/widgets/tool_call_chip.dart`, `message_bubble.dart:112-135`, `features/chat/data/turn_meta.dart:351-376`, `features/chat/data/tool_catalog_repository.dart`, `chat_composer.dart:207-212`, `features/approvals/` | What the user sees |
| Console | Approvals, audit, Engineer runs-by-tool | `aura_admin/` | No page for the tool list, denylist, policy rules or tool health |

The hexagonal rule holds for this module. Vendor SDKs and network clients are reached only through adapters or
tool bodies wired in `container.py`, and the architecture tests passed apart from the host-specific failures (TL-007).

## 2. Tool inventory

### 2.1 Counts (from the in-memory inventory probe)

| Profile | Registered | Side-effecting | Static `requires_confirmation` | `workspace_local` | `engineer_agent`-gated |
|---|---|---|---|---|---|
| Test defaults | **96** | 38 | 5 | 13 | 22 |
| Plus `AURA_TOOLS_FILES_ROOT`, `AURA_TOOLS_HTTP_ALLOWED_HOSTS`, `AURA_TOOLS_WEATHER_ENABLED`, `AURA_WEB_SEARCH_URL` | **114** | 38 | 5 | 13 | 22 |

Some tools are in neither profile, because their config or adapter was absent:

- `github_*`
- `check_platform_health` and `query_telemetry` (need `AURA_OPS_*`)
- `list_workflow_runs`, `deploy_release` and `rollback_release`
- `extract_structured`
- `generate_and_run_tests` and `analyze_test_quality`
- OCR, vision and speech media tools that need engines
- `mcp_*`

Counts by module in the full profile:

| Module | Tools |
|---|---|
| records | 16 |
| coding (Engineer) | 15 |
| open_pure | 14 |
| open_workspace | 14 |
| analysis | 13 (18 without a files root: workspace-backed versions replace some) |
| builtin | 9 |
| personal_os | 5 |
| media | 4 |
| devtools (Engineer) | 4 |
| eval_tools | 4 |
| desktop_ops (Engineer) | 3 |
| graph_tools | 3 |
| planning | 2 |
| drift | 2 |
| session_tools | 2 |
| delegation, research, release, websearch | 1 each |

**Registration is silent.** A group whose flag or dependency is missing is never registered, and nothing logs
that per tool. The one exception is `_open_exec_registrable`, which logs a warning (`container.py:2368-2385`). This is
deliberate: for example, `build_http_tool` returns `[]` for an empty allowlist (`builtin.py:816-818`).

### 2.2 Groups, effect classes and enablement (non-Engineer)

| Group | Tools | Sensitivity / effect | Enabled by | Notes |
|---|---|---|---|---|
| Utility | `calculator`, `current_datetime` | PUBLIC read | always | AST allowlist, no `eval` (`builtin.py:113-222`) |
| Planning | `prioritize_tasks`, `find_calendar_slots` | PERSONAL read | always | pure |
| Personal-OS proposals | `propose_task/event/expense/income/health_log` | PERSONAL, side-effecting (client applies) | always | No server write; the client approves the `actions` frame |
| Personal-OS CRUD | create/list/update/delete for task, calendar_event, finance_record, health_record (16) | PERSONAL; writes side-effecting, **no static confirmation** | `personal_os_store` present | Owner-scoped (`records.py:176-334`). `list_*` is tagged `personal_data, may_taint` and taints on third-party sync rows (`records.py:255-264`). Delete is a soft tombstone in Postgres |
| Memory | `recall_memory`, `remember_fact` | PERSONAL; `remember_fact` is side-effecting, no confirmation | memory engine | Secret guard, user-stated predicate, grounding (`builtin.py:362-419`) |
| Knowledge | `search_knowledge` | PERSONAL read, **no taint tag** | knowledge engine | Owner = `knowledge_owner or user_id` (`builtin.py:269-290`) |
| Session | `save_session_checkpoint`, `recall_session_checkpoint` | PERSONAL | episodic memory | Owner-scoped |
| Files/media | `list_files`, `read_file`, `parse_document`, `inspect_spreadsheet`, `compare_images`, `transcribe_audio` (+OCR/vision) | PERSONAL read | `AURA_TOOLS_FILES_ROOT` | `resolve_within` after symlink resolution. **One shared directory unless `AURA_TOOLS_FILES_PER_USER`** (`settings.py:1262-1267`) |
| Workspace readers (ADR-045) | 14 tools (`analyze_change_impact` ... `project_status`) | PERSONAL read | files root | Most are `untrusted_content` |
| Network | `fetch_url`, `web_search`, `get_weather`, `verify_release_health` | PUBLIC read | host allowlist / SearXNG URL / weather flag | `fetch_url` and `web_search` taint; `get_weather` does not |
| Analysis / pure (ADR-036, 044, 046, 053) | analysis, open_pure, eval tools, `record_model_metric` (side-effecting), `compare_model_metric` | PUBLIC/PERSONAL | `AURA_ANALYSIS_TOOLS_ENABLED`, `AURA_OPEN_PURE_TOOLS_ENABLED` (both on by default) | CPU work in `asyncio.to_thread` (`analysis.py:153-155`) |
| Graph (ADR-054) | `graph_find_entities/neighbours/path` | PERSONAL read, `untrusted_content` | graph enabled | Owner taken from context only |
| Delegation / research | `delegate_to_agent`, `research_topic` | read; nested dispatch | always | Children use the same registry and policy |
| Ops (ADR-049) | `check_platform_health` (PUBLIC), `query_telemetry` (CONFIDENTIAL), `list_workflow_runs` (PERSONAL); `deploy_release`/`rollback_release` (CONFIDENTIAL, side-effecting, `engineer_agent`, confirm) | mixed | `AURA_OPS_*` (+GitHub) | **The three read tools declare no `required_capability`** (`ops.py:292-305`, `353-369`; `ops_deploy.py:96-104`) |
| Extraction (ADR-038) | `extract_structured` | PERSONAL, `untrusted_content, network` | `AURA_EXTRACTION_ENABLED` + Cloudflare credentials | The only tool with a daily cap and a per-user share |
| MCP bridge | `mcp_{server}_{tool}` | CONFIDENTIAL + side-effecting by default (so confirmed), `engineer_agent`, always `untrusted_content` | MCP client configured | `AURA_MCP_SAFE_TOOLS` downgrades a tool to PERSONAL read |

## 3. Execution path

```
POST /api/v3/chat ─► AIKernel.run
   ├─ _tool_declarations (kernel.py:2627-2669): filters by caps, sensitivity ceiling, hidden tools,
   │   team scope, withheld caps, agent grant
   ├─ planner composes steps   (model-emitted tool_calls are informational only: kernel.py:1388-1398)
   └─ ExecutionEngine._dispatch (execution/engine.py:700-740)
        └─ ToolRegistry.execute (registry.py:359-735)
             1 resolve        unknown/denylisted → refused (name cut to 120 chars, metric label _unknown)
             2 validate       unknown keys rejected; schema echoed to the model
             3 policy         ToolPolicy.evaluate (policy.py:100-280), in this order:
                              team-scope personal-data deny (118-123) → declarative rules (ADR-041) →
                              strict profile denies network → deny/allowlist → agent grant →
                              persona-bound capability (ADR-058) → sensitivity ceiling →
                              required_capability → already confirmed → workspace_local exemption →
                              tainted + side-effecting ⇒ confirm (265-268) → requires_confirmation ⇒ confirm →
                              CONFIDENTIAL+ side effect ⇒ confirm → policy_ok (280)
             4 hold           confirmation_required + args + optional preview diff; side-effecting calls
                              write an `attempted` audit row first (KAN-204)
             5 run            per-user slot (off: user_max_parallel=0) → global semaphore (max_parallel=4)
                              → wait_for(min(spec.timeout_s, deadline_s)) (+330 s if host-routed)
             6 post-process   escalate turn to SENSITIVE (registry.py:602) → output schema (ADR-025) →
                              cap max_result_chars → SafetyPipeline.guard_tool_result (redact; quarantine
                              withholds and taints; guard error fails closed) → untrusted_content tag taints
                              (registry.py:716-728)
             7 errors         ToolResult(ok=False); failure text guarded (AG-009); untrusted tools taint on
                              failure too (registry.py:565-570)
             8 audit/metrics  tool.<name> audit row (argument digest, target, effect); _observe metrics
                              (registry.py:813-822); ToolInvoked event to the outbox
```

Two counts matter here. The per-turn tool cap is 6 when a persona declares none (`kernel.py:3137-3140`). The global
kill switch is `POST /api/v3/agents/stop-all` (`v3.py:2969-3044`).

## 4. End-to-end trace 1: a read tool (`search_knowledge`, orchestrator persona)

1. The client sends `POST /api/v3/chat` (`use_tools` is true by default; the composer toggle is at
   `chat_composer.dart:207-212`). This reaches `AIKernel.run`.
2. `_tool_declarations` offers `search_knowledge`, after filtering by caps, ceiling, team scope and grant.
3. The planner composes a step. `ExecutionEngine._dispatch` resolves the arguments and calls `registry.execute`.
4. Policy returns `policy_ok`: the tool is PERSONAL, read-only, and needs no capability.
5. `knowledge_engine.retrieve(owner_id=knowledge_owner or user_id)` runs (`builtin.py:283-286`). Then the result
   cap, the result guard (redact or quarantine) and an audit `success` row.
   - **The turn is not tainted**, even when the chunks came from Drive or a URL. The chunk metadata does carry
     `source_type` (`domain/knowledge.py:570-572`; values at 55-65), but the tool never reads it (TL-004, D-8).
6. `outcome.summary_for_context()` keeps only succeeded steps (`execution/engine.py:218-228`).
7. `ContextEngine._tool_items` puts the result in `TOOL_OUTPUT` on `TrustChannel.DATA`, fenced with the per-turn
   nonce (`context/engine.py:419-435`).
8. Generation produces the response: `tools_used` (names only), `plan`, and `step` frames on the stream.
9. The client shows `ToolCallChip`s and the step list.
   - The chips come from `tool_calls` frames (`chat_repository.dart:1128-1134`). Those frames are the model's
     informational deltas, not executed calls.
   - On the non-stream path, `tools_used` also includes denied, failed and held calls (`kernel.py:1078`;
     `v3.py:1089`).
   - The chip has no outcome state (`tool_call_chip.dart:30-141`). The step list does
     (`turn_meta.dart:351-376`). See TL-003.

## 5. End-to-end trace 2: a side-effecting tool (`create_task`, Task Planner persona)

**Untainted turn**

1. Policy returns `policy_ok`: a PERSONAL side effect with no static confirmation (`policy.py:270-280`).
2. An `attempted` audit row is written, then `store.put` runs, then a `success`/`executed` audit row is written.
3. The task appears in the user's app after sync.

**Tainted turn.** This means `fetch_url`, `read_file`, `web_search` or a third-party `list_*` ran earlier, or the
guard quarantined something.

1. Policy returns `confirm("side_effect_in_tainted_context")` (`policy.py:265-268`). The registry returns
   `confirmation_required`.
2. `_hold_for_confirmation` stores the turn in `PendingConfirmationStore`. Each call gets an opaque `approval_id`
   and a digest of the tool and its resolved arguments.
3. The response carries `pending_tool_calls`. The client shows the confirmation card, which is generic and not
   Engineer-only (`message_bubble.dart:112-135`).
4. **Approve** resends `/chat` with `approval_ids`.
   - `claim` is atomic, owner- and session-checked, and one-shot.
   - The stored plan resumes without re-planning.
   - `ConfirmationGrant.admits` requires the same call id, tool and argument digest.
5. **Deny** calls `POST /approvals/{id}/reject` (`chat_repository.dart:804-815`; `approvals.py:120-140`). This
   route uses the `"read"` rate-limit bucket (`approvals.py:123`; TL-010).
6. The ledger is visible at `/approvals` in the client (`features/approvals/`) and in the console.

**What does not exist yet (needed by today's decisions)**

- **Unattended runs (R9).** No recurring or scheduled run exists in `aura_core/tasks`, `aura_core/agents` or
  `api/agent_tasks.py`. `aura_core/triggers/engine.py` is an outbox reaction loop, not a user-defined agent trigger.
- **Pre-approvals (R9c).** There is no per-agent tool pre-approval (no `pre_approv` match in `aura_core`).
- **Team agents (R13a).** There is no team-owned agent (no `team_agent`/`team_owned` match).
- **Usage caps (R15).** There is no per-plan tool usage counter. `PlanLimits` (`domain/plans.py:46-60`) has no
  tool fields.

## 6. Clients and console

- **Flutter.**
  - `tool_catalog_repository.dart` reads `GET /api/v3/tools` only to decorate chips and cards. **No screen lists
    the enabled tools** (TL-008).
  - `GET /tools` is display-only. It omits sensitivity, capability and availability, and it does not follow the
    selected persona or team scope (`v3.py:2436-2463`).
- **Console.** It has approvals, audit, and Engineer runs by tool. There is **no operator view** of the registered
  tools, the denylist, the policy rules or per-tool health.
