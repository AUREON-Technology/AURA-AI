# As-is map

## Layers
| Layer | Path | Stack |
|---|---|---|
| Gateway + engines | `aura_backend/` (`aura_service.py`, `aura_core/api/*`, `aura_core/tools/*`) | Python 3.11, FastAPI |
| Platform adapters (v2) | `aura_backend/api/{v2,me,chats,account,automation,learning,admin_platform}.py` | FastAPI routers mounted outside `aura_core` (ADR-002) |
| Client | `aura_client/` | Flutter (mobile, desktop, web) |
| Console | `aura_admin/` | Next.js |
| Desktop daemon | `aura_hostd/` | Dart; WS `/api/v3/host/agent` |

## 1. API register (source: `docs/guides/api-reachability.md`, generated, not re-run)
309 routes = 204 called + 97 no caller found + 8 infra. Counts per area (called / none):

| Area | Called | None | Note |
|---|---|---|---|
| `/api/v3/admin/*` | 84 | 38 | none = blueprints, connectors, twin (Track AP9), model-monitor, billing run-cycle |
| `/api/v3/auth/*` | 15 | 0 | |
| `/api/v3/knowledge/*` | 13 | 0 | |
| `/api/v3/agents/*` | 23 | 6 | runs/tasks history is backend-only |
| `/api/v3/engineering/*` | 10 | 3 | workspace start/stop/stats |
| `/api/v3/chats/*` | 0 | 13 | app keeps chats in Drift and syncs; server list/pin/messages unused |
| `/api/v3/workspaces/*` | 4 | 16 | **likely false negatives**: client builds these paths from strings (triage note) |
| `/api/v3/me/*` | 9 | 2 | |
| `/api/v3/memory` | 6 | 0 | |
| `/api/v3/notifications` | 3 | 2 | server inbox not shown in app |
| `/api/v3/learning/*` | 0 | 4 | GAP-013, "wire or remove" |
| `/api/v3/billing/*` | 0 | 3 | server-only webhooks (Fawry/Apple/Google) |
| `/api/v3/integrations/*` | 4 | 2 | one is an OAuth redirect (server-only) |
| `/api/v3/sessions/*` | 1 | 3 | export, checkpoint |
| `/api/v3/voice/*` | 3 | 1 | `voice/task` not wired |
| `/api/v3/host/*` | 3 | 1 | `host/status` not wired |
| `/api/v3/{approvals, models, usage, push, sync, insights, automation, keys, runtime, capabilities, complete, feedback, account}` | 41 | 0 | status doc says several are "called" only by path match |
| `/api/v3/{plans, turns}` | 0 | 2 | not wired |
| `/api/v3/chat` | 2 | 1 | `/chat` non-streaming is for service keys; `plan-feedback` not wired |
| `/api/v3/tools` | 1 | 0 | catalogue; client `tool_catalog_repository.dart` calls it (but `TRIAGE` in `scripts/api_reachability.py` still has a stale "not shown anywhere" note) |
| infra (`/health/*`, `/metrics`, `/docs`, `/redoc`, `/openapi.json`) | – | – | 8 |

Caveats recorded in the source file and `BACKEND_STATUS.md`: path-only matching credits every method on a path; at least `GET /models/{id}`, `GET /approvals/{id}` and `POST /engineering/workspaces` are credited "called" wrongly. Treat the **called** count as an upper bound.

## 2. Tool → back-end wiring
Tools are plain `@tool` functions registered in a `ToolRegistry` (`Container._build_tools()`); execution goes `/chat → AIKernel → plan → ToolRegistry.execute` behind `ToolPolicy`, capability grants and taint checks. Registration is conditional:

| Tool group (count) | Registered when | Default | Back-end service it needs |
|---|---|---|---|
| Core: calculator, current_datetime, planning (2), personal-OS `propose_*` (5) | always | on | none; `propose_*` return client-applied JSON |
| search_knowledge, remember/recall | knowledge / memory engine present | on | knowledge, memory engines |
| Personal-OS CRUD | `personal_os_store` | on in prod stores | synced tables + data key (ADR-032) |
| Session checkpoint (2) | `episodic_memory` | on | episodic memory |
| list_files, read_file, media (6), open_workspace readers (8 of 9) | `files_root` set | **off** | gateway filesystem + OCR/vision/STT engines |
| project_status | always (run stores) | on | engineer_runs / agent_runs |
| fetch_url, verify_release_health | `AURA_TOOLS_HTTP_ALLOWED_HOSTS` | **off** | outbound HTTP allowlist |
| get_weather | `AURA_TOOLS_WEATHER_ENABLED` | **off** | external weather API; **not granted to any named persona** |
| web_search | `AURA_WEB_SEARCH_URL` | **off** | operator's SearXNG |
| Engineer: coding.py (26: files, git, workspaces, GitHub) | `sandbox_runner` / GitHub resolver | **off** (`AURA_SANDBOX_ENABLED=false`) | Docker sandbox / paired hostd / GitHub OAuth |
| Open analysis (18), open pure (14), eval (4), drift (2), devtools (4) | `analysis_enabled` / `pure_enabled` | on | none (pure), drift uses cache |
| open_exec (2) | `exec_enabled` + sandbox | **off** | sandbox runner |
| desktop_ops (3) | `desktop_ops_enabled` | on in settings, but runs only on a paired desktop | hostd |
| ops (2), ops_deploy (3) | `AURA_OPS_*`, GitHub resolver | **off** | Loki/Prometheus/Tempo/Railway/GitHub Actions |
| graph tools (3) | graph store | depends on `knowledge.graph_enabled` | Postgres graph |
| delegation (6) | registered after kernel in `container.py` | on | agent task store, kernel |
| research_topic | registered after registry built | on | the registry itself |
| MCP bridge | `MCP_ENABLED` | **off** | external MCP servers |

## 3. `tools/open` modules with no tool (`open/_classification.py`)
- not_exposed (5): archive_extractor, background_task_manager, push_notification_dispatcher, remote_session_controller, ui_visual_verifier (each with a recorded safety reason) + performance_profiler (replaced).
- deferred (2): dev_server_manager, browser_subagent: need hostd RPCs that do not exist.
- superseded (9): knowledge_graph_manager, model_registry…, workflow_dependency_validator, agent_tool_test_harness, data_lineage…, gpu_resource_scheduler, and others.
- Guarded by `tests/architecture/test_open_tools_classification.py`.

## 4. How tools reach each client
- App: `GET /tools` (catalogue, filtered by caller capabilities) plus tool-call chips and confirmation cards in `/chat` frames; held calls resume by `approval_ids` on `/chat`.
- Server-side approvals ledger, agent runs/tasks, usage, runtime status: API exists, no app screen.
- Desktop: tools marked host-routed run on the user's machine through `/api/v3/host/agent`; there is deliberately **no route that proxies file or command calls** (BACKEND_STATUS 2026-11-23).
- Console: no tool catalogue page.
