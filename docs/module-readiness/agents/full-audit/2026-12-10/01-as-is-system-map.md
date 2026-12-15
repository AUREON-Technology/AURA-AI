# Agents module: as-is system map (2026-12-10)

Base `main` at `a4db16dd`. Backend paths are relative to `aura_backend/`, client paths to `aura_client/lib/`.
Everything here was read from code or established by the local test runs listed in
[`00-executive-summary.md`](00-executive-summary.md). Nothing was observed on a live target.

**ID note.** Code comments already use `AG-001` to `AG-036` from an earlier agents audit whose document is not in
`docs/` (for example `AG-021` in `aura_core/tasks/queue.py`, `AG-027` in `aura_core/api/agent_tasks.py`). This
report set starts at **AG-101** to avoid clashes.

## 1. Five runtime objects that all get called "agent", "task" or "run"

| Object | What it is | Storage | Lifetime |
|---|---|---|---|
| **Persona** (`AgentSpec`) | Built-in, defined in code: prompt template, tool grant, risk ceiling, memory scope, loop budgets. Nine: orchestrator, task_planner, finance_advisor, health_companion, research_agent, coding_agent, decision_agent, analyst, engineer | Code: `aura_core/agents/registry.py:280-499` (`build_default_agent_registry`) | Static |
| **Custom agent** | A person's narrowing of a built-in: name, description, extra instruction, a subset of the base's tools, a lower risk ceiling. Never based on `engineer` | Postgres `aura_custom_agents` (`alembic/versions/0036_custom_agents.py`); adapter `aura_core/adapters/postgres_custom_agents.py`; domain `aura_core/domain/custom_agents.py` | Until deleted or the user is erased |
| **Agent run** (`AgentRun` + `AgentStep`) | Durable ledger of one bounded plan-execute loop. No content: digests, counts and short facts (`safe_detail`) | Postgres `aura_agent_runs` / `aura_agent_steps` (`0008_agent_runs.py`, `0037_agent_run_retry_of.py`); adapter `aura_core/adapters/postgres_engineer_runs.py:299-460` | Indefinite; removed only by erasure (`postgres_engineer_runs.py:102-113`) |
| **Agent task** (`tasks/models.py::AgentTask`) | One `/chat` turn run server-side through a queue (ADR-043) | Cache only (Redis in production), `aura_core/tasks/store.py` ("No table, by decision") | Record TTL 7 days (`config/settings.py:2586`) |
| **Background sub-task** (`agents/tasks.py::AgentTask`) | A `delegate_to_agent(background=true)` sub-turn, an asyncio task in the starting process (ADR-040) | Cache only | TTL 1 h; does not survive a restart (by design) |

Not present: any **schedule**, **trigger subscription**, **pre-approval** or **team-owned agent** object. These
are the decided new scope (R9, R9c, R13) and have no code, table or route today.

## 2. Entry points

| Entry | Route or trigger | Evidence |
|---|---|---|
| List personas plus the caller's custom agents | `GET /api/v3/agents` | `aura_core/api/v3.py:2503`; custom summary `v3.py:2474-2480` |
| Custom agent CRUD | `GET/POST/PATCH/PUT config/DELETE /agents/{id}`, `POST /agents/{id}/clone` | `aura_core/api/agents.py:217-352` |
| Interactive run | `POST /chat`, `/chat/stream` with `agent=<builtin id or custom UUID>` | resolved in `v3.py:828-837` (`to_turn`), applied in `kernel/kernel.py:2201-2215` (`_resolve_agent`) |
| Detached interactive run | `/chat/stream detach=true`, `/chat/runs/{id}` (off by default) | `aura_core/api/turn_runs.py` |
| Server-side task, optionally deferred | `POST /agents/tasks` (`run_at` at most 24 h ahead) | `aura_core/api/agent_tasks.py:611-686`; queue `aura_core/tasks/queue.py`; runner `aura_core/tasks/runner.py` |
| Task approve, retry, cancel, plan approve/feedback/reject, artifact | `/agents/tasks/{id}/...` | `agent_tasks.py:755-1137` |
| Run ledger | `GET /agents/runs`, `/agents/runs/{id}`, `/status`, `/logs`, `POST /cancel`, `/runs/search`, `/runs/timeline` | `v3.py:3437-3500`, `api/agent_runs.py:128-188`, `api/usage_history.py:101,133` |
| Controls | `POST /agents/stop-all`, `/agents/pause`, `/agents/resume`, `/agents/redirect` | `v3.py:2974-3060`, `v3.py:3156-3196` (ADR-041 s.6, ADR-059) |
| Background delegation | `delegate_to_agent` tool; `GET /agents/subtasks`, `POST /agents/subtasks/{id}/cancel` | `aura_core/tools/delegation.py`, `v3.py:3079-3105`; off by default (`REASONING_BACKGROUND_DELEGATION`, `settings.py:1451`) |
| Approvals ledger | `GET /approvals`, `GET /approvals/{id}`, `POST /approvals/{id}/reject`; approving = resuming with `approval_ids` | `aura_core/api/approvals.py` |
| Triggers | Event-driven, internal only. Two specs: `document_quarantined` (insight) and `tool_call_records` (audit replay). **None can start an agent run; none is user-subscribable** | `aura_core/triggers/specs.py:73-86`, `triggers/engine.py`, wired in `container.py:178-187` |
| Durable event delivery | Postgres outbox drained by Celery beat every 60 s | `container.py:170-187`, `celery_app.py:186-190` |
| Workers | None dedicated to agents. The task queue is an in-process asyncio loop per gateway worker; cross-worker state lives in the shared cache | `tasks/queue.py:1-30`, `queue.py:486` |

## 3. Definition model, ownership and tenancy

- Built-ins are read-only (`agents.py:203-208`, `refuse_builtin`).
- A custom agent is **owner-scoped by user id**: every statement carries `owner_id`
  (`postgres_custom_agents.py:27-42`). Another person's id returns 404 (`agents.py:194-200`). Service keys are refused
  (`agents.py:118-121`, `v3.py:830-832`).
- **No team or workspace scoping.** "there is no sharing in this version" (`agents.py:24-26`).
- Limits: 20 per owner under an advisory lock (`postgres_custom_agents.py:97-104`); name unique per owner
  case-insensitively (`lower(name)` index); instruction at most 4000 characters, no control characters; a DB CHECK
  forbids the `engineer` base (`0036_custom_agents.py:33-46`).
- Narrow-only: tools intersected with the base on every turn (`agents/custom.py:37-54`) and refused at write time
  (`agents.py:157-171`); the risk ceiling can only go down (`agents.py:173-183`). Persona-scoped policy rules also
  govern custom agents built on that persona (ADR-041 s.1).
- Writes rate-limited to 30 per minute per person (`agents.py:59`).
- Team roles exist in tenancy (`domain/tenancy.py:64-67`: owner, admin, member) but nothing in the agents module
  reads them.
- A task records its team scope as `knowledge_owner` at submit (`tasks/runner.py:63,148,196`, derived in
  `v3.py:252-259,880`). Removing or leaving a team (`tenancy/service.py:212-234`) touches no task.

## 4. Run lifecycle (ledger, `AgentRunStatus`, `domain/agent_runs.py:109-134`)

| From | To | Trigger | Evidence |
|---|---|---|---|
| (none) | `running` | the kernel starts a loop (`AgenticExecutor` via `RunRecorder`) | `execution/run_recorder.py`, `execution/agentic_loop.py:32,301` |
| `running` | `completed` / `partial` / `failed` / `stuck` / `budget_exhausted` | the loop's OBSERVE classification (ADR-039) | `execution/state_graph.py` |
| `running` | `awaiting_approval` | a confirm-gated call is held. **Terminal for the run**; the resume is a new turn | `agent_runs.py:120,129-131` |
| `running` | `cancelled` (`stop_reason` set) | owner's `POST /agents/runs/{id}/cancel`; cooperative, at the next step boundary | `api/agent_runs.py:163-188` |
| `running`, no save for more than `STALE_RUN_S` (900 s + `MAX_PAUSE_S`) | `cancelled` / `orphaned` | **only** if the owner calls cancel. No sweep (AG-104) | `api/agent_runs.py:47,176-184` |
| `partial` / `failed` / `budget_exhausted` / `cancelled` | new run with `retry_of` | owner resends with `retry_of` | `v3.py:839-855`; `RETRYABLE` at `agent_runs.py:134` |
| any terminal | no change | cancel answers 409 `already_finished` | `agent_runs.py:166-171` |

Bounds: a single-pass persona runs exactly one pass (`registry.py:152-161`); the Engineer gets 9 passes, 216 tools,
864 risk and an optional token budget (`registry.py:472-490`).

## 5. Task lifecycle (`TaskStatus`, `tasks/models.py:38-66`)

| From | To | Trigger | Evidence |
|---|---|---|---|
| (none) | `queued` | `POST /agents/tasks` after rate limit, `to_turn`, consent preflight, plan admission, queue bounds (`max_queued` 200, 20 per user) | `agent_tasks.py:611-686`, `queue.py:238-255,277-333` |
| `queued` | `running` | picker (priority with aging, fairness, arrival) once `run_at` passed and a per-user slot is free (1 per user, 2 per process) | `queue.py:446-534`, `settings.py:2571-2576` |
| `running` | `succeeded` / `failed` / `awaiting_approval` / `plan_ready` (analyst) | outcome of `kernel.run` | `runner.py:300-380`, `queue.py:730-787` |
| `running` | `failed: timeout` | after `task_timeout_s` (1200 s) | `queue.py:550-555` |
| `running` | `cancelled` | owner cancel: cooperative, grace, then hard cancel; cross-worker via `cancel_requested` + heartbeat | `queue.py:975-1039`, `queue.py:832-840` |
| `running` (kill switch) | `cancelled` | stop-all cancels the turn; runner maps `turn_stopped` to `cancelled` | `runner.py:311-315` |
| `queued` / `awaiting_approval` / `plan_ready` | `cancelled` | owner cancel (**not** stop-all: AG-101) | `queue.py:1019-1032` |
| `awaiting_approval` | `queued` | `POST .../approve` with a subset of pending ids; capabilities re-intersected (`_regranted`), turn re-admitted | `agent_tasks.py:803-874` |
| `awaiting_approval` | `failed: approval_expired` (retryable) | on read, once the hold is gone | `agent_tasks.py:245-282` |
| `failed` (retryable, attempts below 5, no side effects) | `queued` | `POST .../retry` | `agent_tasks.py:876-955` |
| `failed` (transient) | `queued` | auto-retry, off by default (`auto_retry_attempts=0`) | `queue.py:686-728`, `settings.py:2616` |
| `queued` / `running`, silent heartbeat (90 s) | requeued (up to 3) / `failed: interrupted` | `recover()` or `settle_stale` on read | `queue.py:877-972`, `agent_tasks.py:284-321` |
| `plan_ready` | `plan_approved` / `plan_revised` / `plan_rejected` | plan routes; one decision per plan under a claim lock | `agent_tasks.py:964-1137` |

Known weak edges: the move into `queued` on approve/retry and the `queued` to `running` write are plain `save`s, not
compare-and-set (AG-103, AG-111).

## 6. Approvals, end to end

1. The kernel holds a confirm-gated call. `ConfirmationStore` writes a one-shot record (1 h default; tasks use
   `approval_ttl_s` 24 h) and a ledger row in `aura_tool_approvals` (0038) (`execution/confirmations.py:188-262`).
2. The task becomes `awaiting_approval` with `result.pending_tool_calls[].approval_id` (`runner.py:366`).
3. Client: `AgentTaskDetailPage._approveCall` sends a deterministic `clientRequestId` `approve-<task>-<id>`
   (`features/engineering/presentation/agent_task_detail_page.dart:295-304`). In chat the approval card resumes `/chat`
   with `approval_ids`; rejection goes through `/approvals/{id}/reject` (`features/chat/data/chat_repository.dart:804-840`).
4. Server: ownership, then status, then subset check; rebuild the turn; re-attach the custom agent (fail closed if
   gone); re-intersect capabilities; re-admit; requeue (`agent_tasks.py:803-874`). **Team scope is not rechecked**
   (AG-102).
5. Kernel: `peek` the hold, refuse if the custom agent is gone (`kernel.py:3508-3518`), re-check Engineer consent
   (`kernel.py:3519-3526`), then `claim` (one-shot) and run only the approved calls (`kernel.py:3535-3545`).
6. Notification: `TASK_FINISHED` inbox entry and push only for `engineer` tasks; `PLAN_READY` only for `analyst`
   (`container.py:2870-2878`). Otherwise the client polls `GET /agents/tasks/{id}`.

There is no notion of a **pre-approved** tool. The closest mechanism is the per-user review profile (ADR-041 s.2,
`tools/autonomy.py`); its `autonomous` mode "never skips a taint" confirmation and, on today's tool set, waives
nothing. Taint itself is ADR-006: a quarantined-context turn cannot run a `side_effecting` tool without explicit
confirmation.

## 7. Delegation between agents

- `delegate_to_agent` is a tool dispatched through the registry and policy (ADR-006, ADR-040). Only the orchestrator
  holds it; depth limit 1 (`settings.py:1353`). The child's grant is the intersection of tools and prefixes, risk
  ceiling the minimum (`tools/delegation.py:192-257`). Taint is inherited (`delegation.py:254-257`). The target must
  be a built-in.
- Background mode (off by default): `AgentTaskManager`, 3 per user plus fleet-wide places (KAN-193), 30 s heartbeat
  lease, 900 s deadline, `interrupted` / `failed: lost` after a crash (`agents/tasks.py:325-357`), cross-worker cancel
  by flag (`agents/tasks.py:434-458`). Stop-all cancels these (`v3.py:2996-3003`).

## 8. Persistence and retention

| Data | Where | Retention today | Decided |
|---|---|---|---|
| Custom agents | `aura_custom_agents` | Until deleted or erased | Unchanged; team agents survive their author (R13a) |
| Run ledger | `aura_agent_runs`, `aura_agent_steps` (cascade) | **Indefinite**; no purge job (`scripts/run_retention_now.py` covers audit, telemetry, idempotency keys) | **90 days**, purged by beat; erasure removes all (R12) |
| Agent tasks, specs, idempotency keys | Redis | 7 days records; 24 h keys and attachments | Unchanged (7-day task history to be stated in the app) |
| Background sub-tasks, handoffs | Redis | 1 h | Unchanged |
| Approvals | cache record (1 h / 24 h) + `aura_tool_approvals` | ledger owned by the Tools audit | n/a |

A production guard refuses a `memory` cache in staging and production, and refuses `memory` with more than one
worker (`settings.py:3507-3513,3586,3608-3610`). The Dockerfile defaults to `AURA_WORKERS=4`
(`aura_backend/Dockerfile:197`).

Celery beat already schedules several jobs (`celery_app.py:174-261`: insights, memory consolidation, outbox drain,
daily briefing, workspace reaper and others). **Railway runs no Celery worker or beat** (Storage ST-002), so on
the production target none of these run.

## 9. Clients

- **Flutter**
  - Custom agents: `/custom-agents`, from Settings and the command palette; loading, error and empty states; handles
    409 name and limit (`features/agents/presentation/custom_agents_page.dart:24-31,114-129`). Pickable in chat
    (`features/chat/data/agents_repository.dart:161-175`).
  - Agent tasks: only the Engineer and the analyst submit them (`describe_task_page.dart:225`,
    `new_project_page.dart:149`). Tasks, run history, stop-all, pause, resume and redirect live under Engineer paths
    (`core/routing/router.dart:123-142,1038-1058`, `features/engineering/presentation/run_history_page.dart:94-192`).
  - Approvals history is read-only (`features/approvals/presentation/approvals_page.dart`).
  - Background sub-tasks: `features/engineering/data/background_subtasks_repository.dart`.
  - `features/tasks/` and `features/automations/` are personal to-dos and connectors (Gmail, Drive, GitHub), **not**
    agent automations. Per R7 the Automations page is hidden and stays hidden.
  - No per-agent page exists where schedules, triggers or pre-approvals could live (R7 places them there).
- **Console (`aura_admin`)**: no page for agents, runs, tasks or the queue. `approvals/` is Track AP admin
  approvals, not agent tool approvals. `engineer/` reads `/admin/engineer/activity` (`api/admin_engineer.py:47`).
  Queue figures appear only in `/health` (`container.py:3453`) and Prometheus (`v3.py:4121-4128`).

## 10. What could not be verified

- Any production or staging behaviour (AG-115).
- Whether Linux CI passes the test that fails on this Windows host (AG-107).
- The custom-agent and run-ledger Postgres adapters against a real Postgres (advisory-lock limit, cross-user upsert
  guard read but not exercised).
- Whether non-Engineer users can reach run history and the kill switch in the app (AG-113).
- The races AG-102, AG-103, AG-111: read from code paths, not reproduced by a test.
- Run-history and task-detail UX on device, screen-reader output, performance.
- The admin console was not built or run; the absence of agent pages comes from listing directories.
