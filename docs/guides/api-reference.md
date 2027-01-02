# API Reference

The `/api/v3` gateway. Every route requires a bearer token; admin routes additionally require an
`Admin` or `SuperAdmin` role and write an audit record.

```bash
AURA=https://aura.example.com
AUTH="Authorization: Bearer $TOKEN"
```

Production (`aura_service`) serves `/api/v3` only. Unversioned and `/api/v2` paths are not
mounted. New work must target v3.

**Service keys.** Another *system* (not a person) authenticates with a service key,
`Authorization: Bearer aurask_<key_id>_<secret>`, issued by a Super Admin
([Service keys](#service-keys)). A key reaches only the routes it was issued for (403 elsewhere,
WebSockets included), has its own per-minute rate, and a service turn never uses memory, tools or
a session. See [ADR-029](../architecture/029-service-principals-and-caller-context.md). The one key that
reaches tools is a company's, on that company's `ask` address
([ADR-097](../architecture/097-company-questions-from-its-own-apps.md)).

---

## Conventions

**Correlation.** Every response carries `X-Correlation-Id`. Supply your own on the request and it
is honoured, so a client-side trace and a server-side one describe the same turn. It appears in
every log line and every audit record for that turn.

**Errors** are a consistent shape:

```json
{ "error": "validation_error",
  "message": "human-readable, safe to display",
  "retryable": false,
  "details": { "…": "machine-readable context" } }
```

`retryable` is the field to branch on. A `false` means the same request will fail the same way;
retrying wastes a round trip and, on a metered provider, money.

Errors raised while authenticating or admitting a request (401, 403, a service key's 429,
idempotency's 409/422) carry the same fields at the top level plus a `detail` object holding a
copy of them. `detail` is kept for older clients that read it; new code reads the top level.

| Status | When |
| --- | --- |
| 400 | The turn was blocked by a safety guard |
| 401 | Missing, malformed, or expired credential |
| 403 | Authenticated but not permitted (admin routes, missing capability) |
| 404 | Unknown route — including the SEC-01 routes, which are gone |
| 422 | Request failed validation before any work was done |
| 429 | Rate limited (carries `Retry-After`) or the turn's cost budget was exhausted |
| 503 | Every provider failed, or a dependency is unavailable |

**A capability this install has not switched on** answers by what the call does. A read that lists
something (`GET /memory`, `/workspaces`, the usage routes) returns `200` with an empty list and
`"enabled": false`, so a screen can show an empty state instead of an error. A write, or a read of one
named thing, returns `503` with the standard envelope: `error` is `feature_disabled`, `retryable` is
`false`, and `details.feature` names the capability (`memory`, `cag`, `adaptation`, `track_ap`,
`local_models`, `consent`). Branch on those, not on the wording. A `503` with `retryable: true` is
different: something is down (`dependency_unavailable`, `all_providers_failed`), so try again.
Gateways older than this change sent `{"detail": {"error": "memory_disabled"}}` for memory and a plain
string elsewhere; the Flutter client still reads the old memory spelling.

**Rate limiting** is cost-weighted, not per-request: a chat turn costs 10 and an agent turn 20
against a health check's 0. Limits are layered per user then per IP.

### Idempotency-Key (optional)

Side-effecting routes accept an optional `Idempotency-Key` request header, following the IETF
draft `draft-ietf-httpapi-idempotency-key-header`. Send a fresh random value (a UUIDv4) per
logical operation and **reuse it verbatim on every retry of that operation** — after a timeout, a
dropped connection, an app restart with a queued write. Omit the header and nothing changes: the
request runs every time, exactly as it did before this existed.

```bash
curl -X POST "$AURA/api/v3/memory" -H "$AUTH" \
  -H "Idempotency-Key: 5b0e9a4e-3c52-4f7e-9d0a-8f1f2a4c7e11" \
  -H "Content-Type: application/json" -d '{"content": "I take my tea with milk."}'
```

| Situation | Answer |
| --- | --- |
| First request with this key | Runs normally |
| Retry, same key and same request, first one finished | The first response, replayed byte for byte (same status and body) with `Idempotent-Replayed: true`. The operation does **not** run again |
| Retry after a failure the server says to retry (any 5xx, a `429`, or a body with `retryable: true`) | Nothing was stored: the retry runs again. Deterministic refusals (`retryable: false`, e.g. `422 output_invalid` or a safety block) are stored and replayed |
| Retry while the first is still running | `409 idempotency_key_in_progress`, `retryable: true`, `Retry-After: 1`. Retry and you get the replay |
| Same key, different request | `422 idempotency_key_reused`, `retryable: false` — a client bug; generate a new key |
| Malformed key (empty, over 255 chars, spaces or non-ASCII) | `400` |

What counts as "the same request": the method, the concrete path (so `DELETE /memory/a` and
`DELETE /memory/b` differ), the query string, and the body — JSON is compared after sorting keys,
so a client that rebuilds its payload on retry still matches; a multipart upload is compared by
its fields and each file's name, type and bytes. The key may be sent bare or as a quoted
structured-field string (`"5b0e…"`); both are the same key.

- **Scope.** A key is scoped to the authenticated user *and* the route (`POST /api/v3/memory` is
  a different namespace from `DELETE /api/v3/memory/{id}`). Two users sending the same key never
  see each other's responses or collide.
- **What is stored.** A response the route *returned* with a status below 500. A 5xx, or an error
  the route *raised* (a typed `4xx` such as `404 not_found`, a `422` body-validation error, a
  `429`, a `503`), is not stored: the key is released and a retry runs the operation again.
- **Lifetime.** A completed key replays for `AURA_IDEMPOTENCY_TTL_HOURS` (default 24); after that
  the same key is a new key. If a request's process dies mid-flight, its claim is taken over by a
  retry after `AURA_IDEMPOTENCY_LEASE_S` (default 900 s) rather than answering 409 for the whole
  TTL. Expired rows are deleted hourly by the `purge-idempotency-keys` beat task.
- **Durability.** With `AURA_DOCUMENT_BACKEND=postgres` keys live in `aura_idempotency_keys`
  (Alembic `0006`), shared by every gateway worker and surviving restarts; the in-memory backend
  is per-process.

Routes that honour the header:

| Route | Why |
| --- | --- |
| `POST /api/v3/chat` | A retried turn would re-run planning and any confirmed side-effecting tool |
| `POST /api/v3/knowledge/documents`, `POST /api/v3/knowledge/documents/upload` | A retry otherwise re-embeds (and, if the content changed in between, versions) |
| `DELETE /api/v3/knowledge/documents/{id}` | The retry gets the first answer instead of `chunks_removed: 0` |
| `POST`/`DELETE /api/v3/knowledge/documents/{id}/cag-pin` | |
| `POST /api/v3/memory`, `DELETE /api/v3/memory/{id}` | A retried delete otherwise answers 404 |
| `POST /api/v3/feedback` | Each call otherwise records a separate rating |
| `DELETE /api/v3/engineering/workspaces/{id}` | |
| `POST /api/v3/admin/index/rebuild`, `POST /api/v3/admin/sources`, `POST /api/v3/admin/approvals/{id}/decide`, `POST /api/v3/admin/learning/jobs`, `POST /api/v3/admin/models/import`, `POST /api/v3/admin/models/{id}/request-promotion` | Expensive or once-only operator actions |

**Not covered, deliberately:** `POST /api/v3/chat/stream` and the WebSocket routes
(`/voice/live`, `/host/agent`) ignore the header. A stream is delivered incrementally to a caller
that has already rendered it; there is no single response to store, and replaying a recorded
stream would re-render text the user already saw. Use `POST /api/v3/chat` with a key when a turn
must run at most once. `POST /api/v3/sync` (cursor sync) does not need it: each mutation carries a
client-minted UUID and a `client_updated_at`, so a replayed batch reports `conflict` per row
instead of writing twice.

---

## Chat

### `POST /api/v3/chat`

One complete turn.

```json
{ "message": "How many days of annual leave do I get?",
  "session_id": "s-42",
  "use_knowledge": true,
  "use_memory": true,
  "use_tools": true,
  "require_local": false,
  "max_output_tokens": 1024,
  "temperature": 0.3 }
```

| Field | Type | Default | Notes |
| --- | --- | --- | --- |
| `message` | string | — | 1–32000 characters |
| `session_id` | string | none | Omit for a stateless turn. Ownership is re-checked on load; a session id is not a capability. |
| `agent` | string | `orchestrator` | An unknown name falls back to the orchestrator prompt rather than running with none |
| `use_knowledge` / `use_memory` / `use_tools` | bool | `true` | Opt out per turn |
| `plan` | bool | auto | Forces planning on or off. The default answer is *no*: decomposing a simple question wastes a generation. |
| `strategy` | string | auto | `direct`, `chain_of_thought`, `self_consistency`, `tree_of_thoughts` |
| `routing_policy` | string | deployment default | `local_first`, `cheapest`, `fastest`, `quality_first`, `balanced` |
| `require_local` | bool | `false` | Forces on-premise inference regardless of policy. On a deployment with no local provider the turn is refused — see *When no provider may answer* |
| `approval_ids` | string[] | `[]` | The `approval_id`s, from one turn's `pending_tool_calls`, of the calls the user approved — see `needs_confirmation`. (`confirmed_tools`/`confirmed_call_ids` are no longer read.) |
| `max_output_tokens` | int | 1024 | 16–8192 |
| `temperature` | float | 0.3 | 0.0–2.0. Only `0.0` is cacheable. |
| `context` | `{id, text, source}[]` | `[]` | Caller-supplied evidence, at most 16 entries. Carried on the DATA channel, never as instructions — see below |
| `response_schema` | object | none | Ask for one JSON value matching this schema. `/chat` only — see below |

Response:

```json
{ "message": "Permanent staff receive 21 days of annual leave per year.",
  "citations": ["handbook@v1 (Employee Handbook > Leave > Annual Leave)"],
  "confidence": 0.82,
  "tools_used": [],
  "needs_confirmation": [],
  "plan": [],
  "correlation_id": "c-7f3a…",
  "turn_id": "t-9b21…",
  "usage": { "prompt_tokens": 412, "completion_tokens": 38, "cost_usd": 0.0 },
  "provider": "local",
  "model": "qwen2.5:7b-instruct-q4_K_M",
  "cached": false,
  "degraded": [] }
```

Four fields are worth handling deliberately:

**`citations`** — empty means the answer is not grounded in the user's documents. Render that
difference; it is the difference between a quoted fact and a plausible one.

**`needs_confirmation`** — a side-effecting tool was selected in a turn whose context contained
quarantined content ([ADR-006](../architecture/006-safety-pipeline.md)). It did **not** run.
`pending_tool_calls` lists each held call (`call_id`, `tool`, `arguments`, `diff_preview`,
`approval_id`). Show the user the arguments, then resend in the same `session_id` with the
approved calls' ids in `approval_ids`. The server resumes the turn it stored — it does not
re-plan — and runs only a call identical to an approved one, once. An unknown, expired, reused, or
another session's id is a `409 confirmation_invalid`; ask the turn again. Auto-confirming defeats
the control that breaks the prompt-injection chain.

**`degraded`** — a list of what fell back this turn (`dense_retrieval`, `memory`, `reranker`, …).
The answer is still usable; the list says what it was produced without.

**`confidence`** — calibrated from observable signals (groundedness, verification, retrieval
strength, self-consistency), not by asking the model how sure it is. Below ~0.45 is worth
surfacing to the user.

#### When no provider may answer

`503 capability_unavailable` with `"retryable": false` means resending the same request will not
help. It covers two cases:

- No provider allowed to receive the turn's content answered (its data classification, or an image
  a third party may not see).
- The turn set `require_local: true` and no local provider is configured. `details.reason` is
  `no_local_provider`. Check `local_healthy` on `GET /health/ready`, or the `local` field on
  `GET /api/v3/models`, before sending it.

```json
{ "error": "capability_unavailable", "message": "The turn did not complete.",
  "retryable": false, "details": { "reason": "no_local_provider" }, "correlation_id": "c-7f3a…" }
```

A local provider that is configured but down is a different answer: `503 all_providers_failed` with
`"retryable": true`.

When a provider could have answered but is at its request limit, or the chat backups are at their daily
amount, the kind is the same and `details` says so: `"reason": "limit_reached"`, with `retry_at` (UTC) and
`retry_after` (seconds) for the first of them to be free again. The app shows the time and offers Retry then.

`POST /chat/stream` has already answered `200` by then, so the same `error`, `retryable` and
`details.reason` arrive in its terminal `error` frame. Its `details` also lists the providers it
excluded.

#### When the picked model cannot answer

`model` on `POST /chat` takes an `id` from `GET /models`, which lists only the models on offer. No other model answers in its
place. `409 model_unavailable` with `details.reason: not_offered` means that the model is unknown, hidden or above
the price line: read the list again. `503 model_unavailable` means that it is on offer but cannot answer now; with
`details.reason: limit_reached` it also carries `retry_at`.

#### Caller context (`context`)

Send the evidence an answer must rest on here, never in `message`. `message` is the USER channel
and is read as instructions.

```json
{ "message": "Interpret analysis 01J8ZQ….",
  "context": [
    { "id": "ev_01J8ZQ3K", "source": "flame/evidence", "text": "FLEX-042: n-heptane, O2 0.142, extinction at 41.2 s" }
  ] }
```

| Field | Rules |
| --- | --- |
| `id` | 1–128 of `A-Z a-z 0-9 _ - . :`, unique within the turn. Becomes the citation. |
| `text` | 1–2000 characters. Sanitised: NFKC, no control or bidi characters. |
| `source` | Optional label, ≤ 128 of `A-Z a-z 0-9 _ - . : /` and space. |

Each entry is handled like a retrieved chunk:

- **Guarded:** it is scanned by the same context guards, and a quarantined entry is dropped.
- **Fenced:** it is fenced with the turn's nonce, and an entry that does not fit the budget is
  dropped whole.
- **Taints the turn:** sending any context taints the turn, so a side-effecting tool goes to
  `needs_confirmation` instead of running.
- **Cited by id:** `citations` contains an entry's `id` verbatim when it reached the context. An id
  you did not send can never appear.

`citations` from `POST /chat` are user-facing only. They name documents and your context ids,
never internal `memory:`, `tool:` or `goal:` provenances.

#### Structured output (`response_schema`)

```json
{ "message": "Interpret analysis 01J8ZQ….", "plan": false, "use_tools": false, "max_output_tokens": 400,
  "response_schema": { "type": "object", "required": ["statements"], "properties": {
    "statements": { "type": "array", "maxItems": 5, "items": { "type": "object",
      "required": ["text", "claim_class", "evidence_ids"],
      "properties": {
        "text": { "type": "string" },
        "claim_class": { "type": "string", "enum": ["inferred", "hypothesized", "unsupported"] },
        "evidence_ids": { "type": "array", "items": { "type": "string" } } } } } } } }
```

**The schema.** It must use the subset in `domain/output_schema.py` ([ADR-025](../architecture/025-tool-output-schema.md)):

- `type`, `properties`, `required`, boolean `additionalProperties`;
- `items`, `maxItems`;
- `enum`, `format`, `description`.

The top level must be an object, and the schema may be at most 8000 characters. Anything else is
a 422 before any generation.

**On success** the response gains `data`, the parsed value that matched the schema. `message`
still carries the raw text.

**On a mismatch** AURA repairs once. The repair is told the error paths only, and it is skipped
if the turn's generation budget is spent. If the answer is still invalid:

```json
{ "error": "output_invalid", "retryable": false,
  "details": { "errors": ["$.statements[0].claim_class: not one of the declared values"], "repaired": true } }
```

with status **422**. Errors name paths, never values. Unvalidated JSON is never returned as
`data`.

**Cost.** A structured turn can cost two generations. On a CPU deployment, keep
`max_output_tokens` small so both fit in your timeout.

`POST /chat/stream` refuses `response_schema` with a 422, because a streamed answer reaches you
before it can be checked.

### `POST /api/v3/chat/stream`

Same request body. Returns `text/event-stream` with **typed** frames, so the client never has to
string-split a marker out of a token stream.

```
data: {"type":"citations","citations":["handbook@v1 (…)"]}
data: {"type":"token","text":"Permanent "}
data: {"type":"token","text":"staff receive "}
data: {"type":"done","tainted":false,"guards_complete":true,"citations":[…],"turn_id":"t-9b21…","correlation_id":"c-7f3a…","confidence":null,"degraded":false,"usage":{"prompt_tokens":412,"completion_tokens":38,"cost_usd":0.0},"needs_confirmation":[]}
```

| Frame | Fields | Meaning |
| --- | --- | --- |
| `citations` | `citations` | Emitted before the first token, so sources can render immediately |
| `token` | `text` | Append |
| `tool_calls` | `calls` | Tools the model selected (informational; not executed) |
| `step` | `step_id`, `status`, `description` | Plan progress on an agentic turn |
| `actions` | `actions` | Personal-OS proposals (`add_task`, `add_event`, …) for client confirmation |
| `revision` | `reason`, `text` | The answer was redacted *after* streaming — replace what you displayed |
| `done` | `tainted`, `guards_complete`, `citations`, `needs_confirmation`, `turn_id`, `correlation_id`, `confidence`, `degraded`, `degraded_reasons`, `usage` | Terminal, success. `confidence` is null on the stream path (the reasoner does not run). `degraded_reasons` lists why `degraded` is true, from a fixed set: `provider_fallback`, `tainted_context`, `empty_retrieval`, `tool_failure`, `planning_failed` (planning or tool execution failed and no tool ran), `empty_generation_fallback`, `private_context_skipped` (no provider could take the person's documents or memories at their sensitivity, so the turn answered without them; `aura_core/kernel/kernel.py`), `chat_backup` (a hosted chat backup wrote the answer), `chat_backup_small` (AURA's own small model did). Use `turn_id` for `POST /feedback`. |
| `error` | `error`, `message`, `retryable`, `post_hoc` | Terminal, failure |
| `backup` | `role` | Only when AURA's own small model is about to answer (`role: "small"`), before the first `token`: it needs a minute or two. |

**Agent-loop frames** (ADR-039). An agentic turn also sends these between `step` frames and `done`; a
client that does not know one must ignore it, and a plain chat turn never sends them. Field names are read
from `aura_core/execution/agentic_loop.py` and `token_monitor.py`.

| Frame | Fields | Meaning |
| --- | --- | --- |
| `critic` | `stage` (`plan` or `outcome`, `answer` for the closing check), `findings[]` (`code`, `severity`, `message`, `step_id`, `blocking`, `source`) | The critic found something in the plan, the results or the answer |
| `stuck` | `rule`, `detail`, `count`, `tool`, `escalation`, `iterations` | The loop stopped because it was repeating itself; `escalation` is what the person is told |
| `budget` | `budget`, `used`, `remaining`, `percent`, `generation_tokens`, `held_output_tokens`, `iteration` | The run's token budget after a pass (sent every pass of a run that has a budget) |
| `context_pressure` | `percent`, `used`, `budget`, `threshold`, `recommendations[]`, `action`, `characters_saved`, `iteration` | The context crossed the pressure threshold; `action` says whether anything was compressed |
| `pause_timeout` | `detail` | A paused run was not resumed in time |
| `redirected` | `instructions[]`, `ids[]`, `iteration` | The run took what the person sent while it worked; `ids` are the `instruction_id`s they were sent with |
| `redirect_failed` | `ids[]`, `iteration` | These were not used (the new plan could not be made, or a guard refused the text): send them as the next message |

`POST /api/v3/agents/redirect` takes `instruction`, and optionally `session_id` (only the turn answering in that
session takes it; without it, every running turn of the person) and `instruction_id`. It answers before the turn
has read the message: if no `redirected` frame names the id before the turn ends, it was not used.

**A task divided between agents** (ADR-090, cloud coding sessions, off by default). A part is a `step` frame of kind
`delegate`. Its `part` has `job`, `model` (its everyday name), `difficulty` (`simple`, `reading`, `medium`, `hard`),
`why`, `files[]` (what it may write), `activity`, `did[]`, `steps_done`, `steps_total`, `tries`, `changed[]` (`path`,
`added`, `removed`), `limit_percent` (of the whole task) and `waiting[]` (`step_id`, `title` of parts nobody has
started). The frame comes again as the part moves; the last one says how it ended, with `error_kind` `part_failed` or
`part_stopped`. `done` has `parts`: `null`, or `limit_percent`, `limit_reached` and a count for each way parts ended.
`stopped_early` is then `task_limit` when the task reached what one task may use.

`POST /api/v3/agents/stop-part` takes `step_id` and optionally `session_id`, and stops that part alone.

`GET /api/v3/cloud/sessions/{id}` carries the conversation in `events` (a `message` or a `reply` each, oldest
first; the first one says `trimmed` when older ones are gone) and the turn that is running now in `run`
(`{run_id, status}` or `null`), to follow with `GET /api/v3/chat/runs/{run_id}/events?after=0`.
A session (also in the list) has `stopped_early` beside `status`: `null`, or, once a turn has ended, why the newest
reply left work undone, as the turn's `done` frame said it. That reply's entry in `events` carries it too. One
word is the session's own: `allowance`, for a turn refused with `user_quota_exhausted` (`status` is then `failed`), with
`allowance_resets_at` in the entry.

`done` also carries, on an agentic turn: `agent_run_id` (the run's id for `/agents/runs/{id}`), `agent_loop`
(`stop_reason`, `trace`, `stuck`, `escalation`, `findings`, `budget`, `critic_active`, `pressure`,
`history_compacted`; `null` with no loop), `plan_summary`, `plan_mode`, `pending_tool_calls` and
`resolved_agent`. `stopped_early` says whether the turn left work undone: `null`, `withheld` (a safety guard kept a result back), `limit` (time, tokens
or tries ran out), `unfinished` (stuck, refused, not repairable or not plannable) or `cut` (the steps are done and only
the answer's text stops short). It is `null` for a turn that waits for an approval. Treat a word you don't know as
`unfinished`. A coding turn that can't be planned because the person's daily allowance is used up has no `done` frame: it
ends with the `user_quota_exhausted` error and its `reset_at`, even when a backup model could still have written an answer.

A coding answer that hits its size limit is carried on by the server, up to two times, as more `token` frames of the
same answer. `max_output_tokens` of 1024, the ordinary default the app always sends, counts as "not said" for the
Engineer: the person's own preference applies, else 4,096.

**Skill step** (ADR-076). With `AURA_SKILL_MATCH` on, a turn sends a `step` frame with `step_id: "skill"`,
`kind: "skill"` before the context is gathered: `running`, then `succeeded` (a skill is used, or one was
found online) or `skipped` (none). `detail` holds `method` (`model`, `words`, `words_fallback`), `searched`,
and the skill's `id`, `name`, `origin` (`library`, `approved`, `project`) or a found skill's `proposal_id`
and `name`. `done` (and `POST /chat`, when set) carries `skill` (`{id, name, origin, method}` or `null`)
and `skill_proposal` (a skill found online, waiting for the person's approval, with its full `body`, or
`null`). A found skill is not used in the turn that found it.

**A picked skill** (2026-12-21). `skill_id` on `/chat` and `/chat/stream` names a skill the person chose
for this message: a library skill's id (`meeting-notes`) or one of their approved skills' uuid. It is
used as it is, with no matching (`method: "picked"`, step text "Using the skill: X (you picked it)"); an
id that names no skill of theirs falls back to matching. A library skill that lists `agents` moves the
turn to the first of them unless the request's agent is one of them (an `auto` turn is then not routed).
A library skill that lists `agents` is matched only on those agents' turns; one with none fits every
agent. `skill` in `done` and in the step's `detail` gains `name_ar` when the skill has one.

> **A limitation stated in the contract, not hidden.** Guards that need the complete answer —
> system-prompt leakage, groundedness — cannot run before the first token is emitted. They run at
> the end, and `guards_complete` on the `done` frame reports whether they did. Guards over a
> bounded window (secrets) run per chunk. A `revision` frame or an `error` with `post_hoc: true`
> means something was caught after display. A deployment that cannot accept post-hoc detection
> should use `POST /chat` instead.

---

### Server-run turns: `detach`, follow, status, stop (ADR-072, off by default)

With `AURA_SERVER_RUN_TURNS_ENABLED=true`, `POST /chat/stream` accepts `"detach": true`. The server then runs
the turn in its own task and your response is only a **follower** of it: closing the connection (a locked
phone) does not stop the turn. With the flag off, `detach: true` is a `400 server_run_disabled` (never run
attached behind your back), and a request without `detach` behaves exactly as before.

* The response carries `X-Run-Id`, and every SSE message an `id: <seq>` line (1, 2, 3, ...). Frame types and
  `data` are the ones above. A `: keepalive` comment is sent every 15 s.
* When `session_id` is one of the caller's own cloud sessions, the turn works in that session's repository, whatever
  `repo` says.
* A second detached send for the same `session_id` while its run is going is `409`
  `{"error":"turn_in_progress","run_id":...}`; the first run is untouched. Sessions are per person.
* A turn that ends holding calls for approval ends the *run* as `waiting_approval`; approve with a new request
  carrying `approval_ids`, as today.

| Route | Returns |
| --- | --- |
| `GET /chat/runs/{run_id}` | `{run_id, status, last_seq, first_seq, created_at, updated_at}` |
| `GET /chat/runs/{run_id}/events?after=<seq>&limit=<n>&wait_s=<s>` | `{status, frames:[{seq, at, type, data}], last_seq, gap, done}`. Long-polls up to `min(wait_s, 25)` s when nothing newer exists. `last_seq` is the cursor to send as the next `after`. `gap` is true when frames between `after` and the oldest kept one were dropped by the cap (the SSE follower sends one `event: gap`). `done` is true when the run has ended and nothing is left after `last_seq` |
| `POST /chat/runs/{run_id}/stop` | `{stopped, status}`. Idempotent: `stopped` is false when the run was not running. `POST /agents/stop-all` also ends server-run turns |

`status` is one of `running`, `waiting_approval`, `done`, `failed`, `stopped`, `interrupted`. `interrupted` means
the worker running the turn went away (a deploy, a crash): the run ends with a `run_interrupted` error frame
instead of hanging. Another person's run id answers `404 run_not_found`, exactly as a missing one. Frames (which
can contain code and command output) are encrypted in the cache when `AURA_DATA_ENCRYPTION_KEYS` is set and
expire `AURA_SERVER_RUN_TURNS_LOG_TTL_S` (48 h) after the last activity. A shared cache (Redis) is needed for a
run to be followed from another worker; with the in-memory cache one process serves it.

## Skills (ADR-076)

All owner-scoped (another person's id answers 404); a service key gets 403.

| Route | What it does |
| --- | --- |
| `GET /api/v3/skills` | `library` (AURA's skills, each with `group`, `agents` (empty: any agent), `name_ar`, `description_ar`), `approved` (the person's), `settings` (`match`, `online_search`) |
| `GET /api/v3/skills/proposals` | Skills found online, waiting: `id`, `name`, `description`, `source`, `preview`, full `body` |
| `POST /api/v3/skills/proposals/{id}/approve` | Store that text as an approved skill, used from the next turn. 404 if not pending |
| `POST /api/v3/skills/proposals/{id}/dismiss` | Drop it; the same source is not proposed again. 404 if not pending |
| `DELETE /api/v3/skills/{id}` | Remove an approved skill |

Writes are limited to 30 a minute per person and accept `Idempotency-Key`.

## Chat files (ADR-082)

Files attached to one chat, kept in its context. Off unless `AURA_CHAT_FILES_ENABLED=true`
(`GET /capabilities` → `chat_files.enabled`); while off these routes answer 503
`dependency_unavailable`. `session_id` is the chat's key, as on `/chat`.

| Route | What it does |
|---|---|
| `POST /api/v3/chats/{session_id}/files` | Multipart `file`. 201 `{file, files, room, max_files}`. With `?any_type=true` a file AURA cannot read is kept by its name (`status: unreadable`, `details.reason`); without it that is 422 `chat_file_unreadable`. 413 past `max_file_bytes`; 402 `plan_limit` with `limit: chat_files` (chat full) or `limit: storage` |
| `GET /api/v3/chats/{session_id}/files` | `{files, room: {used_share, budget_chars}, max_files}`; each file has `mode`: `whole`, `parts` or `left_out`, `state` (`ready`, `reading`, `failed`) and `details` (below) |
| `GET /api/v3/chats/{session_id}/files/{file_id}` | What AURA read from it: `{file, text, offset, next_offset}`, 50,000 characters at a time (`?offset=`) |
| `DELETE /api/v3/chats/{session_id}/files/{file_id}` | Removes the file and gives its storage back. 404 for a file this chat does not have |
| `POST /api/v3/chats/{session_id}/files/{file_id}/knowledge` | Also saves the text to Knowledge (idempotent) |

`details` (ADR-095) says what a file is and what was not read, for an app to word: `type`, `label`, `family`; `reason`
(`program`, `password`, `needs_converter`, `no_text`, `damaged`, `unsupported`, `empty`, `too_large`, `time`, `pages`,
`members`, `rows`, `cut`); `claimed` when the name promised another type; and the counts that apply (`pages`, `unread_pages`,
`rows`, `sheets`, `files`, `files_read`, `members` ...).

`/chat` and `/chat/stream` take `use_chat_files` (default `true`) and `images[].name`. The
stream's `done` frame carries `chat_files: [{id, name, mode, chars_used}]`, with `reason` (`name_only`, `reading`, `failed`)
on one left out for another cause than room, and
`degraded_reasons` gains `chat_files_skipped` when no provider may take the files. Deleting a
chat or a session deletes its files.

## Knowledge

### `POST /api/v3/knowledge/documents`

```json
{ "title": "Employee Handbook", "content": "# Leave\n…", "document_id": "handbook" }
```

Returns `{ "document_id", "version", "chunks", "created", "quarantined_chunks", "skipped_reason" }`.

`created: false` with `chunks: 0` means identical content was already ingested — re-ingestion is
a no-op keyed on a content hash, which keeps nightly refreshes from churning the index. The hash
is compared against the caller's *active* documents only, so re-uploading a deleted document, or
reverting a document to earlier content, indexes it again.

Without `document_id`, the id is derived deterministically from the caller and the title, so the
same upload retried on another worker or after a restart lands on the same document (and
overwrites any partially written chunks) instead of creating a duplicate. A `document_id` that
already belongs to another user is refused with `409 conflict`.

### `POST /api/v3/knowledge/documents/upload`

Multipart `file` and `title`. Takes every file type, by its content (ADR-095), up to
`capabilities.knowledge.max_upload_bytes`. The answer adds `pages`, `unreadable_pages`, `notes` and `file` (name, size, type,
how much was read; the same words as `details` above). A file with no text AURA can read is 422 `file_unreadable`, or is kept
by its name and details with `?any_type=true`. `GET /api/v3/knowledge/documents` returns each document's `file`.

### Files that take long to read (ADR-096)

With the file reader service on, `reads_media` is true in `capabilities` under `chat_files`, `knowledge` and `agent_tasks`, and
recordings, film, older Office files, RAR, 7Z and iPhone photos are read. An upload that is not finished in about 12 seconds
comes back with `state: reading`, and `details.progress_done`, `progress_total` and `progress_unit` where there is a length to show:

- **Chat:** the file is in the list at once. Ask the list again until `state` is `ready` or `failed`.
- **Library** (`any_type=true` only): `202 {reading: {id, name, bytes, state, details, created_at}}`. It is not a document yet.
  The first page of `GET /api/v3/knowledge/documents` has `reading`, the files on their way or not finished.
- **Projects:** `GET /api/v3/agents/tasks/attachments/{attachment_id}` returns `{attachment}`. Starting a build with one that is
  still being read is 409 `attachments_reading`.

`reason: time` means the reader ran out of time, `reason: allowance` that the person's listening time for today is used up. 503
`file_reader` means the service could not be reached and the file needs it; add it again later.

`quarantined > 0` means chunks contained instruction-shaped content and were fenced. They are
still retrievable; they cannot issue instructions, and a turn that retrieves one cannot run a
side-effecting tool unconfirmed.

### `POST /api/v3/knowledge/search`

```json
{ "query": "annual leave policy", "limit": 6 }
```

```json
{ "query": "annual leave policy",
  "strategy": "hybrid",
  "candidates_considered": 24,
  "results": [ { "content": "…", "citation": "handbook@v1 (…)",
                 "score": 0.87, "document_id": "handbook", "version": 1 } ],
  "searched_but_empty": false }
```

**`searched_but_empty: true` with `results: []` is a real answer**: the corpus was searched and
nothing cleared the relevance floor. Render it as "not found", not as an error. `strategy:
"unavailable"` with an empty list is different — nothing was searched, because no index was
ready.

### `GET /api/v3/knowledge/documents`

Owner-scoped library. Query: `limit` (1–100, default 50), `offset`.

```json
{ "documents": [ { "document_id": "handbook", "title": "Employee Handbook",
                   "version": 1, "status": "active", "created_at": "2026-08-23T08:00:00+00:00" } ] }
```

### `DELETE /api/v3/knowledge/documents/{id}`

Returns `{ "deleted": true, "chunks_removed": N }`. Deleting an unknown document returns
`chunks_removed: 0` rather than 404 — the end state the caller wanted is reached either way.

---

## Memory

### `GET /api/v3/memory?query=&limit=`

Omit `query` to list recent records; supply one to search semantically.

### `POST /api/v3/memory`

```json
{ "content": "The user is vegetarian.", "subject": "diet", "kind": "semantic" }
```

Kinds: `working`, `episodic`, `semantic`, `entity`, `procedural`, `reflection`
([ADR-004](../architecture/004-memory-taxonomy.md)). A near-identical existing record is returned
rather than duplicated.

### `DELETE /api/v3/memory/{id}`

Owner-scoped. Deleting another user's record returns a failure, not a silent success.

To honour a broader deletion request, `memory.forget_source(owner_id=…, source=…)` removes
everything learned from one source — possible only because every write carries provenance.

---

## Feedback

### `POST /api/v3/feedback`

```json
{ "turn_id": "t-9b21…", "rating": 1, "correction": "It is 21 days, not 20." }
```

`rating` is 1–5. A **correction** is the highest-signal training example the system can obtain,
which is why the endpoint accepts one — it feeds the curation pipeline
([ADR-008](../architecture/008-human-in-the-loop-learning.md) Loop B). Nothing trains on it
without a recorded human approval.

---

## Introspection

`GET /api/v3/tools` — tools available to *this* caller, filtered by their capability grants.
`GET /api/v3/agents` — configured agents and their prompts.

---

## Admin

Admin+ routes require `Admin` or `SuperAdmin`. SuperAdmin-only routes require `SuperAdmin`.
Mutations write an audit record.

Browser operators exchange a Google ID token at `POST /api/v3/auth/web/token` (no device
attestation). That path is fail-closed: only Developer+ receive a session. Mobile
`POST /api/v3/auth/token` still requires Play Integrity / App Attest.

| Route | Role | Purpose |
| --- | --- | --- |
| `GET /admin/status` | Admin+ | Health, providers, prompts, tools, settings, learning slice, last refresh |
| `POST /admin/index/rebuild` | Admin+ | Build a candidate index and promote it if the gates pass |
| `POST /admin/index/rollback` | Admin+ | O(1) alias repoint to a previous generation |
| `GET /admin/indexes` | Admin+ | Listed generations and the active alias |
| `POST /admin/prompts/{id}/pin` | Admin+ | Pin a prompt version |
| `POST /admin/providers/{name}/reset-circuit` | Admin+ | Close a circuit breaker |
| `GET /admin/sources` | Admin+ | Approved knowledge sources |
| `PATCH /admin/sources/{id}` | Admin+ | Enable or disable a source |
| `POST /admin/sources` | SuperAdmin | Register a source (id: letters, digits, `.`, `_`, `:`, `-`; starts with a letter or digit). Optional provenance: `name`, `publisher`, `domains`, `language`, `license_spdx`, `attribution`. A `license_spdx` outside `AURA_KNOWLEDGE_ALLOWED_LICENSES` is a 422; none leaves the source registered but not `ingestible`. With `force: true` and a `force_reason`, a missing or unlisted licence is accepted as `overridden` and recorded in `license_override` and the audit log (ADR-078) |
| `POST /admin/sources/force-all` | SuperAdmin | Force every global source the licence checks keep out, with one `force_reason` (3 to 500 characters). Each is forced as a single forced provenance edit would be; an allowed but unapproved licence is approved; taken-down, per-user and already-ingestible sources are left, listed with why. Returns `{forced, approved, left}`; enabled is unchanged (ADR-078 amendment) |
| `PUT /admin/sources/{id}/provenance` | SuperAdmin | Add or correct a source's provenance and licence. Naming an allowed licence approves it; another is a 422 and nothing changes. `force: true` with a `force_reason` skips the licence checks as on create; a restricted source also needs `restricted=false` (ADR-078) |
| `PUT /admin/sources/{id}/topics` | SuperAdmin | `{topics: [...]}`, at most 12 of 60 characters: what a Wikipedia source with no article, category or search reads from the next refresh; `[]` puts the defaults back. `GET /admin/sources` gives `topics` for such sources |
| `GET /admin/knowledge/held-back` | Admin+ | The public library's adult articles: `{articles, allowed}`, each `{document_id, title, uri, source_id, stored, can_allow}`. `stored: false` is one the last refresh left out |
| `POST /admin/knowledge/held-back/allow` | SuperAdmin | `{source_id, document_id, allowed?}`: let a held article into search (within a minute on every worker), or hold it again with `allowed: false` |
| `POST /admin/knowledge/held-back/remove` | SuperAdmin | `{document_id}`: delete a stored held article. Any other document is a 422 |
| `DELETE /admin/sources/{id}` | SuperAdmin | Remove a source |
| `GET /admin/approvals` | Admin+ | Pending and historical approvals |
| `POST /admin/approvals/{id}/decide` | Admin+; SuperAdmin for `connector_registration` and `blueprint_deployment` | Approve or reject |
| `GET /admin/models` | Admin+ | Model registry |
| `POST /admin/models/{id}/transition` | Admin+ | Stage change (production still needs an approval) |
| `POST /admin/models/{id}/rollback` | Admin+ | Restore a previous production version |
| `GET /admin/model-choices` | SuperAdmin | The models people can pick, the price line, and why each other model is not on offer |
| `PUT /admin/model-choices` | SuperAdmin | Change the line (`max_input_usd_per_m`, `max_output_usd_per_m`, USD per million tokens; `null` = the deployment's own) or the whole `hidden` list |
| `GET /admin/local-models` | Admin+ | Installed Ollama weights |
| `POST /admin/local-models/pull` | SuperAdmin | Allowlisted pull |
| `DELETE /admin/local-models/{name}` | SuperAdmin | Delete installed weights; `name` may contain `/` (namespaced tags) |
| `GET /admin/audit` | Admin+ | Append-only audit browser |
| `GET /admin/refresh/latest` | Admin+ | Last nightly `RefreshReport` |
| `GET /admin/jobs/{task_id}` | Admin+ | Celery task state |
| `GET /admin/operators` | Admin+ | Operator directory (read); 503 when the database cannot be read |
| `PATCH /admin/operators/{email}/role` | SuperAdmin | Assign a role |
| `POST /admin/operators/{email}/revoke-sessions` | SuperAdmin | Drop refresh tokens |
| `GET /admin/teams` | SuperAdmin | Every team, newest first: owner, plan, people, this month's messages (null where the plan does not pool them) and its connected system. `limit` (1 to 100), `after`, `search` (part of the name or the Owner's email) |
| `POST /admin/teams` | SuperAdmin | `{name, owner_email}`: make a team for a customer. 404 when nobody with that email has signed in yet |
| `GET /admin/teams/{workspace_id}` | SuperAdmin | One team, its members and which of them may use the connected system |
| `GET /admin/companies/{slug}/team/preview` | SuperAdmin | `workspace_id`, `access` (`admins` or `everyone`): who would keep, lose and gain the system. Without `workspace_id`, if it were detached. Changes nothing; returns `seen` |
| `PUT /admin/companies/{slug}/team` | SuperAdmin | `{workspace_id, access, seen}`: attach the system to a team, or change who in it may use it. 409 when the people changed since `seen`, or the team already has a system (ADR-094) |
| `DELETE /admin/companies/{slug}/team?seen=` | SuperAdmin | Detach: the system's own email list counts again |
| `GET /admin/companies/{slug}/ask` | SuperAdmin | Questions asked today from the company's own apps: `{used, allowed, per_person, resets_at, keys}` (ADR-097) |
| `POST /admin/users/{subject}/forget` | SuperAdmin | GDPR erase; returns counts only |
| `GET /admin/me` | Developer+ | Resolved role for the console chrome |

### Service keys

SuperAdmin only. The token is in the `POST` response **once**. AURA stores only its SHA-256, and
no route, log or audit record can return it again.

| Route | Purpose |
| --- | --- |
| `POST /admin/service-keys` | Issue: `{name, routes?, rate_per_minute?}` → `201 {key, token}` |
| `GET /admin/service-keys` | List keys (id, name, routes, rate, created/revoked); never the token or digest |
| `POST /admin/service-keys/{key_id}/revoke` | Revoke; the key's next request is a 401 |

The fields of an issue request:

- **`name`:** a lower-case slug, such as `svc-flame`. The key acts as `service:<name>`.
- **`routes`:** drawn from `POST /api/v3/chat` and `POST /api/v3/knowledge/documents`. The
  default is chat only. `POST /api/v3/blueprint/<company>/ask`, with a company's own slug in it, is a
  third kind: it stands alone on its key and opens that address and its answers, for that company.
  Calls and answers: [VELVET runbook 10.5](velvet-integration-runbook.md).
- **`rate_per_minute`:** 1–600 turns per minute, default 10. A key over its rate gets a 429 with
  `Retry-After`.

Every service chat turn is audited under the key's name with your `X-Correlation-Id`, so you can
query a turn back by the caller's own request id (`GET /admin/audit?actor=svc-flame`). Refused
routes, rate refusals and use of a revoked key are audited the same way.

`/admin/status` never contains an API key: `ProviderConfig` stores only the *name* of the
environment variable holding one, and `api_key` is a property rather than a field, so the
serialisation walk cannot reach it even accidentally. Each provider reports
`api_key_configured: true|false` instead.

`POST /admin/index/rebuild` returns `promoted: false` with `gate_failures` when a gate blocks the
new index. **Nothing broke** — the old index is still serving. See
[Administrator Guide → Reindexing](administrator-guide.md#reindexing).

Resetting an unknown provider circuit is a 422 naming the known providers, not a silent success:
an operator must not be able to believe a circuit was reset while the outage continues.

---

## Health and metrics

| Route | Auth | Purpose |
| --- | --- | --- |
| `GET /health/live` | none | Process liveness only. Deliberately checks nothing else — a liveness probe that fails during a dependency outage makes the orchestrator restart a healthy process. |
| `GET /health/ready` | none | Dependency readiness; 503 when not ready. **This** is what a load balancer should gate on. Each `providers.<name>` entry carries `is_local`, and `local_healthy` says whether any local provider is up. A caller that sends `require_local: true` can only be served when `local_healthy` is true; it never gates readiness. |
| `GET /metrics` | none, but never publicly routed | Prometheus exposition. Nginx returns 404 for it; Prometheus scrapes the gateway directly over the internal network. |

Health endpoints are never rate limited. A limiter that can starve the readiness probe turns load
into an outage.

---

Related: [Deployment Guide](deployment-guide.md) · [Administrator Guide](administrator-guide.md) ·
[Developer Guide](developer-guide.md)
