# As-is system map: multi-agent delegation runtime

Paths: `B/` = `aura_backend/aura_core/`, `CL/` = `aura_client/lib/`. Labels: **[V]** read in code, **[S]** suspected (not confirmed by execution).

## 1. Detected stack and layers

| Layer | Path | Stack | Commands used or relevant |
|---|---|---|---|
| Backend | `aura_backend/` | Python 3.11, FastAPI, hexagonal core, Alembic | `pytest`, `pytest tests/architecture`, `TESTING=True python -m unittest discover` (legacy tree) |
| Flutter client | `aura_client/` | Flutter 3.44.6 / Dart 3.12.2, Riverpod, go_router, Drift | `flutter analyze`, `flutter test` (not run, no SDK) |
| Desktop daemon | `aura_hostd/` | pure Dart | out of scope |
| Admin console | `aura_admin/` | Next.js | no agent or task code at all [V] |
| State | Redis (tasks, handoffs, subtasks) and Postgres (custom agents, run ledger) | | |

Celery is not involved in either task system [V] (ADR-040:182, ADR-043:367, and `architecture/test_celery_workers_run_no_user_tools.py`).

## 2. Components

**Personas.** `B/agents/registry.py`: 9 personas (orchestrator, task_planner, finance_advisor, health_companion, research_agent, coding_agent, decision_agent, analyst, engineer). Grants are data (`allowed_tools`, `allowed_tool_prefixes`, `risk_ceiling`, `memory_scope`, budgets). `resolve()` falls back to the orchestrator when a capability is missing. Only `engineer` requires a capability (`engineer_agent`). Custom agents (`agents/custom.py`, table `aura_custom_agents`) only narrow a base persona and can never be built on `engineer`.

**Delegation.** `B/tools/delegation.py`.
- `delegate_to_agent(target_agent_id, subtask, background?)`. Targets are every persona except the orchestrator. Custom agents are not targets.
- Depth check `delegation_depth >= max_delegation_depth` (default 1, range 0-4). No explicit cycle detection. Only the orchestrator holds the tool.
- Grants are intersected (`domain/tools.py:363-388`). The risk ceiling is the minimum of caller and target. The caller's taint is inherited. A sub-turn that needs confirmation fails.
- Sync child: tool timeout 180 s, charged to the parent's budgets. Background child: a fresh contextvars Context, its own budgets, 900 s deadline, and tokens and messages charged to the caller's plan.

**Handoff.** `B/agents/handoff.py`. A record built from the parent's checkpoint (decisions, completed, blockers, pending, paths) is rendered as one fenced DATA block. Stored in the Cache port with a 24 h TTL, owner-keyed, best effort. Off by default (`REASONING_STRUCTURED_HANDOFF`).

**System A: HTTP task queue (ADR-043).** `B/tasks/{queue,store,runner,models}.py`, `B/api/agent_tasks.py`. On by default. In-process asyncio queue, state in Redis, 7-day record TTL.
- Routes: `POST /agents/tasks` (202, or 200 on idempotent replay), `GET /agents/tasks[/{id}]`, `.../cancel`, `.../approve`, `.../retry`, `.../plan/{approve,feedback,reject}`, `.../artifact`, `POST /agents/tasks/attachments`.
- States: `queued, running, awaiting_approval, succeeded, failed, cancelled, plan_ready, plan_approved, plan_revised, plan_rejected`.
- Restart: queued and scheduled tasks survive. A running task is failed `interrupted` (not retryable if a side effect ran). Approval holds last 24 h.

**System B: background delegation (ADR-040).** `B/agents/tasks.py` (`AgentTaskManager`), routes `/agents/subtasks*`. Off by default. States `queued(unused), running, succeeded, failed, cancelled, interrupted(computed)`. Caps: 3 per user and 16 fleet-wide, via Redis INCR leases that fail open if Redis raises.

**Controls.** `POST /agents/stop-all|pause|resume|redirect` (`api/v3.py:2974-3194`). They act on `kernel.active_turns` and System B only. The queue is untouched [V]. Pause and redirect are user-wide, and pause auto-ends.

**Tool concurrency (ADR-061).** `AURA_TOOLS_USER_MAX_PARALLEL=0` means off. Per process, not per fleet.

## 3. Critical path trace (queue task, happy path)

`Flutter AgentTaskRepository.submit` (client_request_id + Idempotency-Key) → `POST /agents/tasks` → entitlement, consent, rate-limit and idempotency claim (Redis INCR) → `AgentTaskStore.create` (Redis, best effort) → `202` → queue `_execute` → `store.get` (a missing record drops the task) → `runner` runs a `/chat` turn through `AIKernel` → `awaiting_approval` / `plan_ready` / `succeeded` → push (`plan_ready`, `task_finished`; the latter only for the Engineer persona) → client detail page polls every 5 s.

## 4. Client consumers

- Tasks list/detail, plan review, outbox, background sub-tasks, run history (pause/redirect/stop-all), custom agents, usage. All use `AuraApiClient` (JWT, device attestation, correlation id, idempotency key) [V].
- The contract is broadly consistent. The gaps are consumption gaps: no caller for `run_at`, `plan_mode`, `success_criteria`, `unavailable_tools`, `PUT /agents/{id}/config`, or the list filters.
- Desktop Control Center "Agent tasks" is a name collision (local git worktrees, not `/agents/tasks`).
- **Windows/Linux (`isDesktopIde`):** the task routes are excluded by `isReachableRoute` [V].

## 5. Persistence

| Data | Store | Lifetime |
|---|---|---|
| HTTP task record and spec | Redis | 7 d |
| Idempotency claim | Redis | 24 h |
| Attachments / artifacts | Redis | 24 h / 7 d |
| Background subtask record | Redis | 1 h + deadline |
| Handoff and outcome | Redis | 24 h |
| Custom agents | Postgres (0036) | durable |
| Run ledger | Postgres (0008, 0037) | durable, stores a goal digest only |

Prod (VPS) Redis: AOF everysec, `maxmemory 512mb`, `allkeys-lru` [V]. Railway's Redis settings are not visible in the repo [UNVERIFIED]. Production refuses the in-memory cache.

## 6. Observability

Queue metrics and alerts exist (`observability/metrics.py:731-764`, `control/assets/aura-alerts.yml`). `/health/ready` reports `task_queue`. There are no audit events for task submit, cancel, approve, retry or plan decisions [V]. Background delegation has no metrics. Child runs are not linked to parent runs.

## 7. Evidence map

| Area | Evidence inspected | Confidence |
|---|---|---|
| Backend runtime | code read + 2 independent explorer passes, key claims re-checked by me | High |
| Data | store/cache/compose read, no live Redis | Medium |
| AuthZ | owner-keyed stores, test names (`test_idor.py`) | Medium (tests not run by me) |
| Clients | Flutter code read, no SDK so no `flutter test` | Medium |
| Admin | grep, no agent code | High |
| Tests | docstrings and bodies sampled, counts via AST | Medium |
| Operations | settings, compose, metrics, alerts | Medium |
