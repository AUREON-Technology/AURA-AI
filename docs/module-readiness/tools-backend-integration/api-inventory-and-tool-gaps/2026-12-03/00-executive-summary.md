# Tools ↔ Back-end integration and API inventory — executive summary

Mode: DISCOVER (read-only; no application code changed). Branch `ziad`, head `975d035`, 2026-12-03.
Scope: (1) record every HTTP/WS API the gateway serves; (2) how tools (`aura_backend/aura_core/tools/`) connect to back-end services and to the API, and which tools have no API or no back-end service behind them.

## Result
**Readiness: not assessable for production.** Nothing was run against a deployed gateway, so no readiness verdict is issued. Discovery found 2 P1, 5 P2 and 1 P3 finding (see 04).

## What is true (verified from code, not run)
- 309 routes are mounted by `aura_service.app` (204 called by a client, 97 with no caller, 8 infrastructure) per the generated `docs/guides/api-reachability.md`. That file is a path-string heuristic and was **not regenerated** here (no FastAPI in this container).
- There is **no HTTP route that executes a tool**. Tools run only inside `AIKernel` during `/chat`, `/chat/stream` or an agent run (ADR-006). `GET /api/v3/tools` is a read-only catalogue.
- 123 tools are declared statically in 21 modules (plus MCP-bridged tools discovered at startup, plus `extract_structured` from `tools/extract.py`, which is not in that count). Most are **registered only when the service they need is injected or configured** (`default_tools()` in `tools/builtin.py`, `Container._build_tools()`); a missing dependency removes the tool silently rather than failing.
- Defaults leave these tool groups **off** (`config/settings.py`): file/media/workspace-read tools (`AURA_TOOLS_FILES_ROOT`), `fetch_url` (`AURA_TOOLS_HTTP_ALLOWED_HOSTS`), `get_weather`, `web_search` (`AURA_WEB_SEARCH_URL`), the Engineer sandbox/git/GitHub tools (`AURA_SANDBOX_ENABLED`, GitHub client), ops/deploy tools (`AURA_OPS_*`), the two code-running tools (`OPEN_EXEC_TOOLS_ENABLED`), graph tools (graph store). Live Railway env values for these were **not inspected**.

## Key risks
1. Whether the live tool set is what users and docs expect is **UNVERIFIABLE** from the repo (needs `GET /api/v3/tools` on the target).
2. Several tools have no client or console surface for their back-end side (approvals ledger, agent tasks, usage, runtime status, workspaces).
3. Several modules are written but unreachable by design (`tools/open`: 5 `not_exposed`, 2 `deferred`, 9 `superseded`).

See `01-as-is-system-map.md` (API register + tool wiring) and `04-gap-and-risk-register.md`.
