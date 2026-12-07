# ADR-043 — The agent task gateway, its queue, idempotent replay, voice-to-task, workspace lifecycle, and the usage and run-history APIs

**Status:** Proposed (built, not proven) · **Date:** 2026-11-23 · **Related:** ADR-006 (trust
channels, confirmation), ADR-011 (desktop engineer agent), ADR-013/014 (engineer workspaces),
ADR-029 (service principals) · **Inventory rows:** 71, 72, 84, 87, 88, 89, 91 (backend and API
only; the client consumes these later)

## Context

An agent turn was only ever a `POST /chat/stream` the client held open. Seven gaps followed from
that, and the client team needs one contract for all of them:

- **84 remote task gateway.** A task had no id, no status and no result of its own. A dropped
  connection lost the turn.
- **87 task queue.** `llm/admission.py` queues individual *generations* inside the router. Nothing
  queued *tasks* (whole agent turns), so a person's backlog was not bounded, ordered or fair.
- **91 offline sync (backend half).** An offline client replays queued submissions. Nothing made
  a replay safe: a repeated submission ran twice, and a repeated approval was a 409 on a spent
  one-shot id.
- **88 voice to task.** `/voice/transcribe` returns text. Nothing turned a spoken request into
  something a task can start from, or asked about what was missing.
- **89 remote environment manager.** `WorkspaceManager` pauses and opens workspaces inside a turn;
  the person who owns one could not start, stop or inspect it.
- **71 task history.** A stored run keeps a digest of its goal, so it cannot be searched, and there
  is no timeline.
- **72 usage and cost.** Tokens and cost are computed per turn and exported as metrics, but not
  per user and not readable.

The constraints that shaped every choice: **no new table** (Alembic is the only schema authority
and a new table needs a real-Postgres round trip), **no new dependency**, **additive** (nothing an
existing endpoint does changes), **every new route is owner-scoped**, and **`AIKernel` stays the
only execution path**.

## Decision

### 1. A task is a `/chat` turn that runs server-side (rows 84, 87)

`POST /api/v3/agents/tasks` validates a request with **the code `/chat` uses**, passed in from
`v3.py` rather than re-implemented:

| Check | Where it comes from |
| --- | --- |
| rate limit | `enforce_rate_limit(..., "chat")` (the same budget and cost as a chat turn) |
| capability grant, caller context, session id, team scope | `to_turn` (the very function `/chat` calls) |
| Engineer consent | `AIKernel.preflight` (new, public): the check the kernel makes at the start of a turn, made at submission so the person hears *then* (403 `consent_required`) |
| plan entitlement and the message reservation | `admit_turn`; the reservation is returned if the task produces no answer, as `/chat` does |
| per-user token allowance, tool policy, taint, confirmation gates | enforced by the kernel when the task runs, because it runs through `kernel.run` |

The validated `TurnRequest` is stored as the task's *spec* (identity, capability grant, persona,
flags, evidence) and run later as exactly that: the task runs **as its owner, with the capabilities
they held when they submitted it, never more**. Two things are deliberately not carried because they
are per-request: connector sign-ins (`X-Aura-Connector-Token`) and images/`response_schema`
(refused by the route with a 422). `run_at` may be at most `AURA_AGENT_TASKS_MAX_SCHEDULE_AHEAD_S`
away (24 h), which also bounds how stale the stored grant can get.

**What the spec carries is a decision per field (KAN-197).** Approve, retry and a queued run rebuild
the turn from the spec, so a `TurnRequest` field the spec does not write resets to its default when
the task runs -- for a trust or grant field, a widening (a tainted turn resumes clean). In
`tasks/runner.py` every `TurnRequest` field is in exactly one of `PERSISTED_FIELDS`, `REBUILT_FIELDS`
(from the task record), `NOT_CARRIED_FIELDS` (per-request objects, dropped on purpose, each with its
reason) or `REFUSED_IF_SET_FIELDS`. `turn_to_spec` **refuses to enqueue** (422, `TurnNotQueueableError`,
the reserved message given back) a turn whose refused field is not at its default: `inherited_taint`,
`handoff_context`, `delegated_tool_prefixes`, `delegated_risk_ceiling`, `delegation_depth`,
`host_device_id`, `images`, `response_schema`, `pinned_model`, `confirm_model_override`, `retry_of`,
`route`, `workload`. No current producer sets them (the task route forbids unknown fields and
`build_task_turn` clears connector sign-ins), so today this guards the next producer.
`tests/unit/test_task_spec_roundtrip.py` is a reflection test over `dataclasses.fields(TurnRequest)`:
a new field fails it until someone classifies it, and every persisted field is round-tripped with a
non-default value. **A queued task is charged to the plan like a live turn.** `on_tokens` and `admit_child` are callables
bound to the submitting request, so the spec stores what they were built from instead,
`plan_charge` (`workspace_id`, `period`), and `KernelTaskRunner` rebuilds both with
`PlanService.charge_hooks` when the task runs (retry and approve included). Its tokens count against
the person's monthly allowance, so the next submit is refused once they cross it, and a background
child it starts reserves a message. The period is the one the task was admitted in.

A task submitted as a **custom agent** keeps it. The spec stores the agent's *id* (not the agent),
and `KernelTaskRunner` looks it up again, under the task's owner, when the task runs, so an edit made
after submission applies and the agent only ever narrows its base persona. If the agent no longer
exists the task fails (`agent_not_found`, not retryable) rather than run as the wider base persona;
approving a task whose agent is gone answers 404. A task stored before the spec carried the id still
has it as `persona`, which is enough to run it as that agent.

`AgentTaskQueue` (`aura_core/tasks/queue.py`) decides *when* a task may start and hands it to
`KernelTaskRunner`, which calls `kernel.run`:

- **Priority** `high`/`normal`/`low`, with **aging**: a waiting task rises one level per
  `AURA_AGENT_TASKS_AGING_S`, so `low` is not starved.
- **Fairness**: among equal priority the user running the fewest tasks goes first, then arrival
  order.
- **Caps**: `max_concurrent` overall and `max_concurrent_per_user` running; `max_queued` and
  `max_queued_per_user` waiting. Past a waiting bound `POST` answers **429 `task_queue_full`** with
  `Retry-After` and creates nothing (its idempotency key is released).
- **`run_at`**: invisible to the picker until its time; a past time means now.
- **Lifecycle**: started in `Container.startup()`, stopped first in `Container.shutdown()`. `stop`
  cancels running work and marks it `failed` / `server_shutdown` (`retryable: true`), so none is
  left reading `running` for a process that is gone. A task it had **not started** (including a
  scheduled one with a future `run_at`) is not failed: it stays `queued`, marked held by nobody
  (`orphaned`), with its reservation kept on the side (KAN-191).
- **Recovery** (KAN-191): `start()`, and then the heartbeat loop every `stale_after_s / 2`, scans an
  all-owners index of the newest `AURA_AGENT_TASKS_RECOVER_WINDOW` tasks for queued or running ones
  that no process vouches for (handed back by a clean stop, or heartbeat older than
  `AURA_AGENT_TASKS_STALE_AFTER_S`). One worker wins each claim (an atomic `incr`). A **waiting**
  one is put back in that worker's queue (its `run_at` still applies; at most
  `AURA_AGENT_TASKS_MAX_RECOVERIES` times, then it is failed). A **running** one is never re-run --
  it may already have acted -- it becomes `failed` / `interrupted` (`retryable: true`), its
  reserved message is given back once, and the finished notification is sent, with no one having
  to poll it. A read of a stale task (`GET`) does the same through the same code.
- **Bounded retries (KAN-192)**: a task may have `AURA_AGENT_TASKS_MAX_ATTEMPTS` runs (default 5).
  A failure on the last one is recorded non-retryable with `details.dead_letter`, and `/retry`
  past the cap is `409 task_not_retryable` (`details.reason: max_attempts`). A retry runs the whole
  turn again, so it is refused when the failed attempt already let a side-effecting tool through:
  the tool registry notes that (`domain/side_effects.py`) at the write-ahead audit point, the queue
  stores `side_effects` on the task as it happens (a crash cannot lose it) and records the failure
  non-retryable with `details.side_effects_ran` / `side_effect_tools`; `/retry` answers 409
  (`reason: side_effects_ran`). **Automatic retry** is opt-in (`AURA_AGENT_TASKS_AUTO_RETRIES`,
  default 0): after a *transient* failure (`rate_limited`, `overloaded`, `all_providers_failed`,
  `server_shutdown`; never a timeout, a refusal or a budget stop) that changed nothing outside AURA
  and is still under the attempt cap, the queue puts the task back as `queued` with a `run_at`
  one jittered backoff away (base doubled each time, capped, never sooner than the provider's
  `retry_after`), keeping its reserved message; it fires no finished notification until the last
  run. A restart hands the task to the next process instead of waiting in this one. A person's
  `POST /retry` is not counted against the automatic bound.
- **Stopped mid-tool (KAN-199)**: cancel and the task timeout are hard stops. The tool registry
  notes a side-effecting call when it starts and clears it when the call answers (it returns, or
  fails cleanly). A call a cancel or timeout interrupts stays *in flight*, so the record says what
  it cannot know: a cancelled task's `result.outcome_unknown` lists those tools, a timeout or
  shutdown failure carries `error.details.outcome_unknown` and `in_flight_tools`, and a task whose
  process died after a side effect reads `interrupted` with `outcome_unknown`, not retryable. The
  `/retry` refusal repeats the list. A **cancel asks first**: the queue sets a stop token the agent
  loop's gate reads before it admits each step (`domain/cooperative_stop.py`), so the step in
  flight finishes, nothing further starts, and the task ends `cancelled` with
  `result.stopped_at: "step_boundary"` and what it had done. Only if the task is still running
  `AURA_AGENT_TASKS_CANCEL_GRACE_S` (default 3; 0 = cut off at once) later is it cancelled hard,
  and that is the case the `outcome_unknown` record above is for. A task that is in a model call
  or a tool longer than the grace period, or that runs no agent loop, is still cut off after it.
  A stop that arrives after the last step does not turn a completed task into a cancelled one.
- **Queue health is visible (KAN-198)**: every final state of a task is counted once, where its
  record is written -- `aura_agent_tasks_total{status,error_kind}` (a timeout, an `interrupted`
  restart, a cancel, a dead letter, a failure each have their own series; `error_kind` is the
  recorded `error.kind`, and anything outside `[a-z][a-z0-9_]*` is `other`, so a label can never
  carry free text). An attempt that is retried automatically is not a failed task: it counts in
  `aura_agent_task_retries_total{error_kind}` and the task counts again only when it finishes.
  `aura_agent_task_queue_wait_seconds` is the wait before a run starts (from creation, or from the
  retry's `run_at`), `aura_agent_tasks_dead_lettered_total` the tasks that used their attempts.
  The fleet's picture is read from the shared store at scrape time (`refresh_scrape_gauges`), so every
  worker reports the same fleet: `aura_agent_tasks_queued`, `aura_agent_tasks_running`,
  `aura_agent_tasks_stale` (running, heartbeat silent, not yet settled by recovery) and
  `aura_agent_task_oldest_queued_age_seconds` (a task waiting out a retry backoff is not counted).
  `/health/ready` carries the same numbers as `task_queue` (with this process's `running`/`queued`),
  informational only: a backlog never takes a healthy gateway out of rotation. The fleet view is
  bounded by `AURA_AGENT_TASKS_RECOVER_WINDOW` newest tasks, so a very deep backlog reads as a floor.
  This process's own counts are `aura_agent_tasks_running_here` / `_queued_here`, refreshed each turn
  of the run loop, for telling which worker is stuck. Alert rules (`deploy/monitoring/alerts/aura.yml`,
  copied to `control/assets/aura-alerts.yml`): `AuraTaskQueueBacklog` (oldest wait over 10 min),
  `AuraTaskRunnerSilent`, `AuraTasksInterrupted`, `AuraTasksDeadLettered`, `AuraTasksTimingOut`.
  Their thresholds are first guesses, unproven against real traffic.
- **Per-user cap across workers (KAN-195)**: `AURA_AGENT_TASKS_MAX_CONCURRENT_PER_USER` is held in
  the shared cache, not per process. Each of a user's running places is a lease on its own key
  (an atomic `incr`; `1` means the caller took it), refreshed by the owner's heartbeat and expiring
  `stale_after_s` after the last refresh, so a worker that died does not hold one for ever. A
  worker that picks a task whose owner's places are all held puts it back for about a second
  instead of running it. If the cache cannot be reached the task runs under that process's own cap
  (a cache outage should not stop every task). `AURA_AGENT_TASKS_MAX_QUEUED_PER_USER` is counted
  across workers too: a submit reads the owner's waiting tasks from the shared store (a task whose
  worker went silent does not count) and is refused `429 task_queue_full` (`scope: user`) at the
  limit. It is a read before a write, so workers admitting at the same instant can overshoot by up
  to the number of workers; it does not drift. **`MAX_CONCURRENT` and `MAX_QUEUED` are one worker's
  capacity by default** (its CPU, its memory, the entries it holds), so with N workers the fleet's
  totals are N times those values. `AURA_AGENT_TASKS_SHARED_LIMITS=true` makes them the fleet's:
  running places are leases in the shared cache (as the per-user ones are) and a submit counts every
  owner's waiting tasks among the newest 1000 created. It is opt-in because it changes capacity:
  4 workers at the default `MAX_CONCURRENT=2` run up to 8 tasks today and would run 2, so raise
  the values when turning it on. A submit then reads up to 1000 records, so it costs more than
  the per-user count.
- **Heartbeat**: the owning process refreshes `heartbeat_at` for tasks it holds. This is how a
  crash shows up, since a crash cannot mark anything.
- **Cancel across workers**: a cancel that reaches a worker that is not running the task flags the
  shared record; the owner's heartbeat loop stops the work within `heartbeat_s`.

**Where state lives.** Task records, specs, a per-owner index and idempotency claims are in the
**cache port** (Redis in production), under keys that carry a digest of the owner, TTL'd
(`AURA_AGENT_TASKS_RECORD_TTL_S`, 7 days). The index is a counter plus numbered slots (`incr` is
atomic across workers; a read-modify-write list would lose entries), so `GET /agents/tasks` lists
the newest 200 tasks per user.

**What a dropped connection does not lose, and what a restart does.** The task runs inside the
gateway process; the connection that submitted it is not involved, and the record is shared, so any
worker can answer a poll. A **server restart** keeps queued and scheduled tasks (see Recovery above);
a **crash or restart** while a task is *running* fails it `interrupted` and the client resubmits. The
cache is Redis in production; with the in-memory cache nothing outlives the process. The recovery scan
reads an index of the newest tasks, not every key, so a task older than that window is not recovered
(it still reads `failed` / `interrupted` when polled).

### 2. Idempotent replay (row 91)

`POST /agents/tasks` and `POST /agents/tasks/{id}/approve` accept a client-generated key as
`client_request_id` (alias `idempotency_key`) in the body **or** an `Idempotency-Key` header; the
three are the same key and must agree if more than one is sent (else 422). 1–255 printable ASCII
characters.

| Situation | Result |
| --- | --- |
| first request with this key | processed normally: `202`, `idempotent_replay: false` |
| same key, same person, same request | `200`, the **same task** (`task.id`), `idempotent_replay: true`, header `Idempotent-Replayed: true`; nothing runs again, nothing is metered, no rate-limit charge |
| same key, same person, **different request** | `409 idempotency_key_reused`, not retryable |
| same key arrives while the first is still being accepted | waits up to 2 s for it; else `409 idempotency_in_progress`, retryable: send the same request again |
| the first attempt was refused (422, 403, 429, queue full) | the key is **released**: fixing the request and resending under the same key works |
| same key, **different person** | unrelated: keys are scoped by owner |

"Same request" is a SHA-256 of the canonical validated body without the key fields (for approval:
the sorted set of approval ids). Keys are remembered for `AURA_AGENT_TASKS_IDEMPOTENCY_TTL_S` (24 h);
after that the key is new. The claim is an atomic `incr`, so concurrent retries across workers
create one task (tested with six at once).

**Approval.** A confirm-gated tool call parks the task in `awaiting_approval` with
`result.pending_tool_calls[]` (each with an `approval_id`). `POST /agents/tasks/{id}/approve
{approval_ids, client_request_id}` requeues it; the kernel resumes the *stored plan* and runs only
the approved calls, once (ADR-006). An approval id the task is not waiting on is `409
confirmation_invalid`; a task not awaiting approval is `409 task_not_awaiting_approval`. With a key,
an offline client's replay of the same approval returns the task (`200`) instead of the `409` a spent
one-shot id would otherwise give. A refused attempt releases the key.

### 3. Voice to task (row 88)

`POST /api/v3/voice/task` (`multipart/form-data` or urlencoded): exactly one of `file` (audio,
transcribed by the same helper `/voice/transcribe` uses) or `text`; optional `language` (`en`/`ar`)
and `refine` (default true). It returns:

```json
{ "goal": "fix the login bug in acme/web and open a PR",
  "constraints": ["don't touch the payments code"],
  "repository": "acme/web", "deliverable": "pull_request", "deliverable_text": "PR",
  "priority": "low",
  "ambiguities": [], "needs_clarification": false, "questions": [],
  "assumptions": [], "repository_hint": null, "code_task": true,
  "transcript": "...", "language": "en", "source": "deterministic",
  "refinement": {"requested": true, "status": "not_requested|applied|unavailable|invalid_output|disabled"},
  "suggested_request": {"goal": "...\nRepository: acme/web\nDeliverable: PR", "priority": "low",
                        "persona_hint": "engineer"},
  "started": false }
```

**It never starts anything** (`started` is always false); the client confirms with the person and
then calls `POST /agents/tasks`. **It does not guess.** A missing goal, a goal that is only a
pronoun, a code task with no repository, a repository named without its owner (`repository_hint`
keeps the name; `repository` stays null), two repositories, alternatives ("either ... or"), and a
work request with no stated deliverable each become an entry in `ambiguities` and a localized
(`en`/`ar`) entry in `questions`, and `needs_clarification` is true; `suggested_request` is null
until nothing needs asking. The only inferences made are recorded in `assumptions` (a question's
deliverable is an answer; "summarize" delivers a summary).

Stage one is deterministic (English and Arabic cues; `aura_core/voice/task_extractor.py`). Stage two
(`AURA_VOICE_TASK_REFINE`, default on) asks a model through the router for strict JSON, repairs
once, and otherwise keeps stage one. A model's output is **checked against the transcript before it
is believed** -- a repository, constraint or deliverable the person did not say is dropped -- and
`needs_clarification` is always recomputed from the merged fields, never taken from the model. The
call is unclassified, which the router treats as *sensitive*: a hosted provider never receives a
transcript (on a deployment with only a hosted provider the refinement reports `unavailable` and
stage one stands). The route has the same body ceiling and nginx locations as `/voice/transcribe`.

### 4. Workspace lifecycle and stats (row 89)

Owner-scoped `POST /engineering/workspaces/{id}/start|stop|restart` and `GET .../stats`, on
`WorkspaceManager` (`start` is `open()`, `stop` is `pause()`): they add no policy. `start` and
`restart` go through `open()`'s admission, so the running limit and the host-memory guard apply and a
refusal is `409 workspace_capacity` (`retryable: true`; a refused restart leaves the workspace
stopped). Starting may pause the least-recently-used workspace to fit; the response says how many
(`paused_to_make_room`) and which of *the caller's own* (`paused_yours`) -- never another person's
repository. `stats` never starts a stopped workspace; it reports `state`, `uptime_s`, `disk`
(`used_mb`, `quota_mb`, `percent`, `over_quota`) and CPU/memory from the runner's new
`workspace_stats` (one `stats` sample from the daemon, covered by the socket proxy's existing
`CONTAINERS` allowance, no exec), else `null` with `resources.reason`.

`GET /host/status` is read-only: whether the caller's paired desktop daemon is connected, whether it
allows control from other devices, and its granted folders. **Starting or stopping a person's desktop
remotely is impossible by design**: `aura_hostd` is their own process on their own computer and
connects out to the gateway; the server offering to spawn or kill software on someone's machine would
be remote control of a personal computer. `controllable_remotely` is always `false`, and a test
asserts no such route exists.

### 5. Run search and timeline (row 71)

`GET /agents/runs/search?q=&agent=&status=&since=&until=&limit=` and `GET /agents/runs/timeline`
(grouped by UTC day: runs, counts by status, plan steps, tool calls, iterations, tokens, elapsed
seconds, and the day's runs). Both scan the caller's newest `AURA_AGENT_RUNS_SEARCH_SCAN` (300) runs
and say so (`search_scope.scan_truncated`).

`q` is an AND of words matched against agent, status, stop reason, run id and the **names of the
tools the run called**. Goal text is *not stored* by default (the run store's content rule), so by
default it is not searchable, and `search_scope.goal_text_searchable: false` plus a note say so.
`AURA_AGENT_RUNS_STORE_PREVIEW` (default **off**) keeps a 200-character preview of each run's goal,
first passed through `SecretGuard` over the *whole* goal (so a key straddling the cut cannot leave
half behind), under an owner-digest key in the **cache**, TTL'd. The Postgres run store has no column
for it and the schema is Alembic's, so the limitation is documented: previews exist only for runs
made while the switch was on and only until their TTL.

### 6. Usage (row 72)

The kernel keeps one compact record per finished turn per user (turn id, time, persona, route,
outcome, provider, model, tokens in/out, cost, elapsed, cached, task id) in a bounded, TTL'd cache
log (newest `AURA_USAGE_LEDGER_MAX_PER_USER` = 5000 turns, 35 days). No message or answer text. A
failed turn that spent nothing is not kept, so a client retrying a refused request cannot push real
turns out of the window.

`GET /usage/summary?period=day|week|month&group_by=day|agent|task` -- totals and per-group totals
over the **trailing** 24 h / 7 d / 30 d (not calendar buckets); `truncated: true` means the window
did not reach back to the start of the period and the totals are a floor. `GET /usage/turns?limit=`
-- recent turns with their usage. `group_by=task` groups by the task id carried on the turn
(`(none)` for turns outside a task), so a task's spend is visible per task.

## API contract for the client team

All under `/api/v3`, bearer-authenticated like every v3 route, errors in the usual envelope
(`error`, `message`, `retryable`, `details`). A **service key** reaches none of these routes (the
route allowlist is closed by default).

**Task object**

```json
{ "id": "uuid", "goal": "...", "persona": "orchestrator", "status": "queued|running|awaiting_approval|succeeded|failed|cancelled",
  "priority": "high|normal|low", "created_at": "...", "updated_at": "...", "run_at": null,
  "started_at": null, "finished_at": null, "heartbeat_at": "...", "run_id": null, "turn_id": null,
  "correlation_id": "...", "session_id": null, "attempts": 1, "cancel_requested": false,
  "result": null, "error": null }
```

`result` (once there is one): `{message, summary, truncated, citations[], tools_used[],
needs_confirmation[], pending_tool_calls[], plan[], usage{prompt_tokens, completion_tokens, cost_usd},
provider, model, degraded, resolved_agent, agent_run_id}`. `error`: `{kind, message, retryable,
details}`; `kind` is the `/chat` error kind (`consent_required`, `user_quota_exhausted` with
`details.reset_at`, `safety_violation`, ...) or one of `timeout`, `interrupted`, `server_shutdown`,
`task_expired`, `internal_error`. `run_id` is for `GET /agents/runs/{run_id}`; it is known when the
turn finishes. `awaiting_approval` is an addition to the five statuses and means "needs a person",
not "failed".

| Route | Request | Response |
| --- | --- | --- |
| `POST /agents/tasks` | `{goal, persona?, priority?, run_at?, session_id?, use_knowledge?, use_memory?, use_tools?, plan?, strategy?, routing_policy?, require_local?, max_output_tokens?, temperature?, desktop_task_isolation?, workspace_root?, context?[], client_request_id?}`; unknown fields are 422 | `202 {task, queue{position,...}, idempotent_replay:false}`; `200 {..., idempotent_replay:true}` on replay; `402 plan_limit`, `403 consent_required`, `409 idempotency_*`, `422`, `429 rate_limited / task_queue_full` (+`Retry-After`), `503` if disabled |
| `GET /agents/tasks?status=&persona=&since=&limit=` | | `{tasks[], count}` -- rows carry `result_summary`, not `result` |
| `GET /agents/tasks/{id}` | | `{task, queue{position,running,queued,...}}`; `404` for an id that is not the caller's |
| `POST /agents/tasks/{id}/cancel` | | `{task, cancel{accepted, note}}`; idempotent; a finished task stays as it is |
| `POST /agents/tasks/{id}/approve` | `{approval_ids[], client_request_id?}` | `202 {task (queued), ...}`; `409 confirmation_invalid / task_not_awaiting_approval / idempotency_*` |
| `POST /voice/task` | form: `file` xor `text`, `language?`, `refine?` | the structured task above |
| `POST /engineering/workspaces/{id}/start\|stop\|restart` | | `{workspace, action, changed, paused_to_make_room, paused_yours[]}`; `409 workspace_capacity` |
| `GET /engineering/workspaces/{id}/stats` | | `{workspace, state, running, uptime_s, disk{}, cpu{percent}, memory{used_mb,limit_mb}, resources{available,reason}, capacity{}}` |
| `GET /host/status` | | `{connected, daemons[{kind,connected,remote_control,roots[],reachable}], controllable_remotely:false, note}` |
| `GET /agents/runs/search`, `/agents/runs/timeline` | see section 5 | `{runs[]\|days[], search_scope{...}}` |
| `GET /usage/summary`, `/usage/turns` | see section 6 | `{totals, groups[], truncated, ...}` / `{turns[]}` |

**What the client should do.** Generate a UUID per *user intent* and send it as
`client_request_id`; keep it with the queued submission and reuse it on every replay. Poll `GET
/agents/tasks/{id}` (a 2-5 s interval is fine; `queue.position` and `status` are enough for a progress
view). On `failed` with `error.retryable: true` and `kind` `interrupted`/`server_shutdown`/`timeout`,
offer a retry under a **new** key (the old key returns the failed task). On `429` honour
`Retry-After`. On `awaiting_approval`, show `result.pending_tool_calls[]` (tool, arguments,
`diff_preview`), then `approve`.

## Alternatives rejected

- **A durable job table now.** The right home for tasks that survive a restart, and the first thing
  to build when that is needed; but a new table needs a migration with a working downgrade and a
  real-Postgres round trip, which this change was explicitly not allowed to attempt.
- **Reusing `Idempotency-Key` alone (the existing `build_idempotency` guard).** It replays a stored
  *response* and answers a reused key with 422; the contract here is "same key, same task", a 409
  for a changed request, and the body field the offline sync layer wants. It also could not make
  approval idempotent, because a spent approval fails inside the kernel.
- **Running tasks in a Celery worker.** A worker would need the whole request, including the
  capability grant, serialised through a broker, and would add a second place that decides when a
  user's work may start. The in-process queue reuses `kernel.run` unchanged.
- **Storing the goal text on the run for search.** Breaks the run store's content rule for
  everyone to help the few who search; a separate, opt-in, redacted, expiring preview does not.
- **Letting the model's judgement decide `needs_clarification`.** It would let a plausible-sounding
  model paper over a missing repository. Recomputing it from checked fields keeps "ask, don't
  guess" a property of the code.
- **Remote start/stop of the desktop daemon.** See section 4.

## Consequences

- A task that was *running* does not survive a restart (it fails as `interrupted`/`server_shutdown`,
  retryably); a queued or scheduled one does (KAN-191).
- Queue and concurrency limits are **per gateway process**; with N workers the effective ceilings are
  N times the setting. The shared record is what lets any worker answer a poll.
- Task records, usage records, idempotency claims and previews share the cache with the LLM cache. On
  Redis that is fine; on the in-memory cache (single process, 4096 entries, LRU) a busy LLM cache can
  evict them early. Production uses Redis.
- A task's goal and result text sit in the cache for `AURA_AGENT_TASKS_RECORD_TTL_S` (7 days), owner
  keyed. That is the cost of "the result is still there when the client comes back".
- Usage totals are floors when `truncated` is true; a person with more than 5000 turns in a month
  sees a partial month.
- The Postgres engineer/agent run store is untouched.

## Not yet proven

Built and tested on the in-memory substrate (the default suite, the real kernel, the real queue and
store, the scripted echo provider). **Nothing here has run against Redis, a real Docker daemon, a
real STT model or a live deployment.** Specifically unproven: the cache-log and idempotency-claim
behaviour under real Redis concurrency across workers (the `incr` atomicity is Redis's, the test of
it is a thread pool on one process); the Docker `stats` reader against a real daemon (it is tested
against a stand-in for the client); `/voice/task` audio through the nginx location on the VPS
(pinned by the config test, not exercised); the model-refinement stage against a real model; and
that a client built to this contract behaves. The client screens for rows 71, 72 and 91 are built (Engineer history, app bar: Agent tasks with an offline queue, Run history with timeline, Usage and cost; `aura_client/lib/features/engineering/`) and tested against a fake gateway; they have not been run on a device or against a live server.
