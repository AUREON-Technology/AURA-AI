# Gap and risk register

Status words follow the skill: GAP, PARTIAL, UNVERIFIABLE. "Verified" means read in code or docs; nothing here was run against a deployed gateway.

| ID | Sev | Finding | Evidence | Status | Recommended correction | Verification |
|---|---|---|---|---|---|---|
| TB-01 | P1 | **Live tool set unknown.** About 60 tools depend on env flags that default off (`files_root`, HTTP hosts, web search URL, sandbox, GitHub, ops). A missing dependency silently drops the tool; docs/personas still name them. | `tools/builtin.py::default_tools`; `container.py::_build_tools`; `config/settings.py` 1240-1284, 1988-1998; compose files pass these empty by default | UNVERIFIABLE | Record `GET /api/v3/tools` output per target (Railway, VPS) in `docs/status/`; add a readiness block listing registered vs unregistered tool groups and why | Diff of catalogue against persona grants on each target |
| TB-02 | P1 | **Registered-but-unusable or granted-but-absent tools are not surfaced.** Persona grants name tools that may not exist on a target (e.g. `web_search`, `fetch_url`, Engineer tools); the model is offered a grant it cannot use. | `agents/registry.py` grants; `ToolRegistry.available()` | UNVERIFIABLE | A test/health check comparing persona grants to registered tools per config profile | New architecture/unit test; `/health/ready` info block |
| TB-03 | P2 | `get_weather` and the six delegation tools are not named in any persona grant; only the unrestricted persona (`allowed_tools=None`) can use `get_weather`. Delegation is reachable through prefix/other grants not verified here. | grep of `agents/registry.py` | PARTIAL | Confirm intent; grant or document | Unit test on grant resolution |
| TB-04 | P2 | **Backend-only APIs with no client**: approvals list/reject, agent runs/tasks, usage, plans, runtime status, workspace start/stop/stats, notifications inbox, plan-feedback. Users cannot reach them from the app. | `docs/guides/api-reachability.md` triage rows; `BACKEND_STATUS.md` 2026-11-22/23 | GAP | Prioritise: approvals list/reject and plan-feedback (they gate tool safety) first | Client tests, reachability regen |
| TB-05 | P2 | **Reachability matrix over-credits** (path-only match): wrong "called" for `GET /models/{id}`, `GET /approvals/{id}`, `POST /engineering/workspaces`; `workspaces/*` 16 "none" are likely false negatives. Stale `/api/v3/tools` triage text. | `BACKEND_STATUS.md`; `scripts/api_reachability.py` TRIAGE | GAP | Match by method; fix triage note | Regenerate and diff |
| TB-06 | P2 | **Tool modules with no exposure**: 2 deferred need hostd RPCs (`dev_server.*`, `browser.run`) that are not built; 5 not_exposed for safety. | `tools/open/_classification.py` | PARTIAL (intentional) | Keep; decide whether to build the hostd RPCs | ADR-036 tests already pin the list |
| TB-07 | P3 | Static count (123) excludes `extract_structured` (`tools/extract.py`), MCP-bridged tools and any tool built without a literal name. | `tools/extract.py`; `container.py` 2640-2670 | UNVERIFIABLE | Generate the inventory from a booted container | Script using `container.tools.describe()` |
| TB-08 | P2 | CI is unavailable for Backend (CB-44), so no suite result backs any claim above. | `CLAUDE.md` | UNVERIFIABLE | Run `pytest tests/architecture tests/unit -q` on the locked env | Command output |

## Not investigated
Live Railway/VPS environment values; `aura_admin` and `aura_hostd` call sites beyond the generated matrix; per-tool authorization tests; v2 route details.

## Decisions and fixes after discovery (2026-12-03)
- **Delete without confirmation (personal records): accepted as designed.** Gating `delete_*` conflicts with the rule that personal-data personas hold no confirmation-gated tool (`test_tools_review_engine.py::test_confirmation_gated_and_network_tools_are_not_granted_to_personal_data_personas`); owner chose to keep the design (option A). Recorded in a comment in `tools/records.py`.
- **Fixed:** `web_search` and `extract_structured` now carry `NETWORK_TAG`; file readers refuse credential and repository-internals paths (`tools/confinement.py`). Tests: `test_tool_safety_flags.py`, `test_builtin_tools.py`.
- **Added:** `scripts/tool_inventory.py` (registered tools vs persona grants). Default profile: 96 tools registered; `engineer` names 37 unregistered tools, `research_agent` 9.
- **TB-01 progress (item 4):** the live tool set could not be captured from here. `aureon-ai.tech` answered `404 Application not found` (Railway fallback) on `/health/live` and `/health/version`; runbook and the owner's command are in `docs/deployment/tool-inventory.md`. TB-01 stays UNVERIFIABLE until that output is committed.
- **TB-02 mitigated (item 5):** `tests/unit/test_tool_inventory_script.py` fails when a persona grant names a tool no configuration registers (with every opt-in flag on, 128 tools register; the only grants still missing are 6 that need an OCR/vision engine, a workspace manager or a telemetry URL, listed with their reason in the test). It does **not** show what a given deployment registers: that is still TB-01.

## Backlog items 6-20 (2026-12-03)
- **6, 7 (done):** the Flutter client reads the loop frames, `error.retryable` and the agentic `done` fields (`sse_agent_client.dart`, `turn_meta.dart`, `loop_frames_test.dart`). `LoopNotesRow` now shows them under a finished answer (`loop_notes_row_test.dart`).
- **8 (done):** the frame list in `api/v3.py` and `docs/guides/api-reference.md` names the six loop frames and the extra `done` fields.
- **9 (documented, not changed):** a list read answers `200` with `enabled:false`, a write or single read answers `503`. That split is deliberate and the client reads `enabled`; the convention is now in the API reference. The `503` body shape still differs between routes (`memory_disabled` object vs plain string) and was left alone.
- **10 (fixed):** `force` on `POST /admin/models/{id}/transition` now needs a Super Admin (`test_admin_console_contract.py::TestForcedModelTransition`). `decide_approval` was already safe: an unknown id is a 404 from the service, and a test pinned it.
- **11 (partly done):** `deploy_release` and `rollback_release` record `workflow` and `ref` / `sha` as the audit target. `profile_python` has none on purpose: its only identifying argument is source code, and the audit never records contents.
- **12 (documented, not built):** `AURA_TOOLS_FILES_ROOT` stays one directory for all users; the limit is stated in `settings.py` and `docs/deployment/tool-inventory.md`. Per-user roots would be a feature.
- **13 (warned, not blocked):** the shared-token path logs a warning at boot. Blocking it would break a legitimate single-operator install.
- **14 (done):** an Approvals row in the You page opens `/approvals`, a read-only list of the ledger (`GET /approvals`) with status filters and load-more (`features/approvals/`, `test/approvals/approvals_page_test.dart`). Refusing a held call stays in the chat that holds it. Not seen on a device.
- **15 (premise wrong, no change):** `tools/drift.py` already stores in the `Cache` port, which is Redis when Redis is configured. What is unknown is whether Redis is configured on Railway.
- **16 (not done):** `check_url` resolves a name and `urllib` resolves it again. It is a known limit stated in its docstring; pinning it touches 23 callers and proxy handling, which was judged riskier than the gap.
- **17 (fixed):** `extract_structured` keeps its shared daily cap (it bounds spend on a paid service) and adds a per-user share, three quarters of it by default (`test_extract_tool.py`).
- **18 (not done):** the reachability script already states that it matches by path only; making it method-aware is a separate piece of tooling.
- **19 (no change):** `dev_server` and browser tools stay classified `deferred`.
- **20:** see the verification note below.
