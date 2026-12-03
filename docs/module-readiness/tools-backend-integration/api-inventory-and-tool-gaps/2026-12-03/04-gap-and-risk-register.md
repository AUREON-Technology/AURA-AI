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
