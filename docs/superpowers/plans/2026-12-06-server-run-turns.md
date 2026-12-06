# Server-run turns (ADR-072 WP-02) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A chat turn can run on the server independently of the device that sent it: it survives a disconnect, a returning device follows it by sequence number, and Stop is an explicit request.

**Architecture:** An opt-in `detach` mode on `POST /api/v3/chat/stream` hands the turn to a `TurnRunner` that consumes `kernel.stream(turn)` in its own asyncio task and appends every frame to a `TurnRunLog` (a port; one adapter over the existing `Cache` port, so it works on in-memory and Redis with no new infrastructure). The HTTP stream becomes a *follower* that reads the log; so does a new long-poll route. The kernel stays the only execution path and is not modified. Off by default behind `AURA_SERVER_RUN_TURNS_ENABLED`.

**Tech Stack:** Python 3.11, FastAPI, the `Cache` port (`InMemoryCache` / `RedisCache`), `RunCancellation`, `ActiveTurns`, `FieldCipher`.

**Spec:** `docs/architecture/072-cloud-sessions.md` decision 1 (Accepted); `docs/superpowers/specs/2026-12-04-aura-desktop-ide-redesign-design.md` section 4.6 ("Turns outlive their device (P3)"). Evidence on today's code: the turn-path survey of 2026-12-06 (kernel `stream` at `kernel.py:1049`, `with_keepalive` at `api/v3.py:158`, `chat_stream` at `api/v3.py:1143`).

## Global Constraints

- Hexagonal layering (`tests/architecture`): `domain/` and `ports/` import only stdlib and inner layers; the runner lives in `kernel/` and may import `ports/` and `domain/` only; adapters in `adapters/`; vendor SDKs (e.g. `redis`) never imported here at all (this plan uses the `Cache` port); only `container.py` wires concrete to abstract. Ports are `async` (`test_dependency_rules.py:620`).
- Everything off by default: `AURA_SERVER_RUN_TURNS_ENABLED=false`. With it off, `/chat/stream` behaves byte-for-byte as today and a request with `detach=true` is refused with 400 `server_run_disabled`, never silently run attached.
- New routes live under `/api/v3` only (`test_v3_only_surface.py`), need a `TRIAGE` entry in `scripts/api_reachability.py` (no Flutter caller yet) and a regenerated `docs/guides/api-reachability.md`.
- A new default-suite test must need no Docker, network or real model; use the `container` fixture and `InMemoryCache` (`tests/conftest.py`). Tests assert behaviour; nothing internal is mocked.
- Every run is owner-scoped: another person's `run_id` answers exactly as a missing one (404 `run_not_found`).
- Frames can contain code and command output: the log payload is encrypted with `FieldCipher` when it is enabled, and every key has a TTL (`log_ttl_s`). The 30-day record purge is WP-03/WP-07, not this plan.
- A held approval ends a run (status `waiting_approval`); resuming is a new request with `approval_ids` exactly as today. Nothing here changes hold, claim or TTL logic (WP-06).
- Run locally with the sanctioned env: `cd aura_backend && source .venv/bin/activate` (Python 3.11, both lockfiles). Both `pytest` and `TESTING=True python -m unittest discover -p "test_*.py"` must pass before the final task is done.

## Review Focus

1. **Client disconnects mid-run:** the run finishes, every frame is in the log, status `done`; a follower attached later replays all frames in order and ends. (Task 3, Task 4.)
2. **Second message while a run is in progress for the same `session_id`:** refused with 409 `turn_in_progress`; the first run is untouched. (Task 3.)
3. **Another user asks for a run id:** 404, no frame leaks, no existence oracle. (Task 4.)
4. **Worker dies mid-run:** no heartbeat for `stale_after_s` makes the run `interrupted`, followers get a terminal frame instead of waiting forever, and the session is free again. (Task 3.)
5. **Stop at each point:** while streaming, while idle between frames, when already finished (idempotent), and "stop all" (`POST /agents/stop-all`) also ends detached runs. (Task 3, Task 5.)
6. **Log cap exceeded:** a follower asking for a sequence number older than the retained window gets an explicit `gap` marker, not silently missing frames. (Task 2.)
7. **Plan reservation:** a detached run counts the message once it has produced a token or `done`, and gives it back if it fails before either, with no client attached. (Task 3.)

---

### Task 1: Domain and port for the run log

**Files:**
- Create: `aura_core/domain/turn_runs.py`, `aura_core/ports/turn_runs.py`
- Test: `tests/unit/test_turn_run_domain.py`

**Interfaces:**
- Produces (`domain/turn_runs.py`, stdlib only):
  - `RUN_STATUSES = ("running", "waiting_approval", "done", "failed", "stopped", "interrupted")`; `TERMINAL_STATUSES` is every status except `running`.
  - `@dataclass(frozen=True, slots=True) class RunFrame: seq: int; at: datetime; type: str; data: Mapping[str, Any]`.
  - `@dataclass(frozen=True, slots=True) class RunMeta: run_id: str; owner_id: str; session_key: str | None; status: str; created_at: datetime; updated_at: datetime; last_seq: int; first_seq: int`. `first_seq` is the oldest retained frame (1 when nothing was dropped).
  - `def status_for_done_frame(frame: Mapping[str, Any]) -> str`: `waiting_approval` when `frame.get("needs_confirmation")` is true, else `done`.
- Produces (`ports/turn_runs.py`): `@runtime_checkable class TurnRunLog(Protocol)` with async methods
  - `open(self, run_id: str, owner_id: str, session_key: str | None) -> RunMeta`
  - `append(self, run_id: str, frame_type: str, data: Mapping[str, Any]) -> int` (returns the new seq, starting at 1, strictly increasing)
  - `read(self, run_id: str, *, after: int = 0, limit: int = 500) -> tuple[RunMeta, list[RunFrame], bool]`; the bool is `gap`, true when `after + 1 < meta.first_seq`
  - `meta(self, run_id: str) -> RunMeta | None`
  - `finish(self, run_id: str, status: str) -> RunMeta` (idempotent; the first terminal status wins)
  - `touch(self, run_id: str) -> None` (heartbeat; refreshes `updated_at` and TTLs)
  - `claim_session(self, session_key: str, run_id: str, *, ttl_s: int) -> bool` and `release_session(self, session_key: str, run_id: str) -> None`

- [ ] **Step 1: Write the failing test** `test_status_for_done_frame`: `{"type":"done","needs_confirmation":True}` gives `"waiting_approval"`; `{"type":"done"}` gives `"done"`; assert `"running" not in TERMINAL_STATUSES` and every other status is in it; assert a `RunFrame` is frozen (assigning raises).
- [ ] **Step 2: Run** `pytest tests/unit/test_turn_run_domain.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** the two modules exactly as above. `ports/turn_runs.py` imports only `typing`, `collections.abc` and `..domain.turn_runs`.
- [ ] **Step 4: Run** the test, then `pytest tests/architecture -q`. Expected: PASS.
- [ ] **Step 5: Commit** `feat(runs): domain and port for server-run turn logs`.

### Task 2: `CacheTurnRunLog`, the adapter over the `Cache` port

**Files:**
- Create: `aura_core/adapters/cache_turn_run_log.py`
- Test: `tests/unit/test_cache_turn_run_log.py`

**Interfaces:**
- Consumes: Task 1 port and types; `Cache` (`get`, `set`, `incr`, `append_capped`, `get_list`, `delete`); `FieldCipher.encrypt/decrypt(text, context=...)` (`adapters/field_crypto.py:178,192`).
- Produces: `class CacheTurnRunLog` implementing `TurnRunLog`, constructor `CacheTurnRunLog(cache: Cache, *, clock: Callable[[], datetime], cipher: FieldCipher | None = None, max_frames: int = 5000, log_ttl_s: int = 172800)`.

Key layout (prefix `aura:turnrun:v1:`): `{run}:seq` counter (via `incr`), `{run}:frames` list (via `append_capped`, `max_len=max_frames`), `{run}:meta` JSON, `session:{key}:claim` counter. Each frame is stored as JSON `{seq, at, type, data}`; the whole JSON string is passed through `cipher.encrypt(..., context=run_id)` when a cipher is enabled. `read` filters the list by `seq > after`. `first_seq` is the smallest seq present in the list. `claim_session` is `incr(...) == 1` with TTL; a failed claim does not extend the TTL holder's life; `release_session` deletes only if the claim was made by this `run_id` (store the owner in a second key).

- [ ] **Step 1: Write failing tests** (use `InMemoryCache` from `aura_core/llm/cache.py` and `FrozenClock`): `test_append_assigns_increasing_seq_from_one`; `test_read_after_returns_only_newer_frames_in_order`; `test_finish_is_idempotent_first_terminal_status_wins` (finish `"done"` then `"failed"` leaves `"done"`); `test_gap_reported_when_cap_dropped_frames` (`max_frames=3`, append 5, `read(after=0)` returns `gap=True` and frames 3..5, `meta.first_seq == 3`); `test_claim_session_is_exclusive_until_released` (second claim False; after release True; a release by a different run id does not free it); `test_payload_is_not_plaintext_when_cipher_enabled` (build a `FieldCipher` with a generated Fernet key; inspect the raw list bytes from the cache and assert a distinctive token string is absent, while `read` returns it intact).
- [ ] **Step 2: Run** `pytest tests/unit/test_cache_turn_run_log.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `CacheTurnRunLog` per the layout. Frame JSON uses `default=str` for non-JSON values so a frame can never make `append` raise on serialisation; a cache failure on `append` propagates (the runner treats it as a failed run, see Task 3).
- [ ] **Step 4: Run** the tests. Expected: PASS.
- [ ] **Step 5: Commit** `feat(runs): cache-backed turn run log with gap reporting and encryption`.

### Task 3: Settings, `ActiveTurns.stop_task`, and the `TurnRunner`

**Files:**
- Modify: `aura_core/config/settings.py` (new `ServerRunTurnSettings`, field on `AuraSettings`, `from_env`); `aura_core/kernel/active_turns.py` (add `stop_task`); `aura_core/container.py` (wire `turn_run_log`, `turn_runner` only when enabled)
- Create: `aura_core/kernel/turn_runner.py`
- Test: `tests/unit/test_server_run_turn_settings.py`, `tests/unit/test_turn_runner.py`

**Interfaces:**
- Consumes: Task 1 and 2; `AIKernel.stream(turn)`; `ActiveTurns`; `RunCancellation.watch(user_id, run_id)`/`.request(...)` (`execution/cancellation.py:54`); the handler's reservation hooks.
- Produces:
  - `@dataclass(frozen=True) class ServerRunTurnSettings: enabled: bool = False; log_ttl_s: int = 172800; max_frames: int = 5000; max_run_s: int = 1800; heartbeat_s: int = 10; stale_after_s: int = 60; follow_max_wait_s: int = 25`, env keys `AURA_SERVER_RUN_TURNS_ENABLED`, `..._LOG_TTL_S`, `..._MAX_FRAMES`, `..._MAX_RUN_S`, `..._HEARTBEAT_S`, `..._STALE_AFTER_S`, `..._FOLLOW_MAX_WAIT_S` with `_int(..., minimum=, maximum=)` bounds; `stale_after_s` must exceed `heartbeat_s` by at least a factor of 3 (validation error otherwise).
  - `ActiveTurns.stop_task(self, user_id: str, task: asyncio.Task) -> bool`: marks the matching tracked entry `stopped=True`, cancels the task, returns False if none matches or it is already stopped (idempotent, same rule as `stop_user`).
  - `class TurnRunner` constructor `TurnRunner(kernel_stream: Callable[[Any], AsyncIterator[Mapping[str, Any]]], log: TurnRunLog, active_turns: ActiveTurns, cancellation: RunCancellation, settings: ServerRunTurnSettings)`; methods:
    - `async start(self, turn: Any, *, owner_id: str, session_key: str | None, on_counted: Callable[[], Awaitable[None]], on_failed_uncounted: Callable[[], Awaitable[None]]) -> RunMeta`: claims the session (raises `TurnInProgress`, carrying the running `run_id`, when the claim fails), opens the log, starts the runner task and returns immediately.
    - `async stop(self, owner_id: str, run_id: str) -> bool`: owner check, then `RunCancellation.request`; True if the run was running.
    - `async reconcile(self, owner_id: str, run_id: str) -> RunMeta | None`: returns the meta, first marking the run `interrupted` (and releasing its session) when it is `running` and its `updated_at` is older than `stale_after_s`.
  - `class TurnInProgress(Exception)` with attribute `run_id: str`.

Runner behaviour: for each frame from the stream it appends `frame["type"]` and the frame; calls `on_counted()` once on the first `token` or `done` frame; the `done` frame sets the terminal status through `status_for_done_frame`; an `error` frame with `error == "turn_stopped"` sets `stopped`; any other exception appends an `error` frame (`internal_error`, class name only) and sets `failed`; a `TimeoutError` from `asyncio.timeout(max_run_s)` appends `{"error":"run_timeout"}` and sets `failed`. A heartbeat task calls `log.touch` every `heartbeat_s`; a watcher polls the `RunCancellation` watch and calls `active_turns.stop_task(owner_id, runner_task)`. `finally`: cancel heartbeat/watcher, `log.finish`, `release_session`, and `on_failed_uncounted()` when never counted.

- [ ] **Step 1: Write failing settings tests:** defaults are off and bounded; `AURA_SERVER_RUN_TURNS_ENABLED=true` enables; `stale_after_s < 3*heartbeat_s` is refused by validation.
- [ ] **Step 2: Write failing runner tests** with the `container` fixture, the `echo` provider and a controllable fake stream where the stream itself is the thing under test (an `async def` generator the test owns, since the runner takes a callable): `test_run_completes_with_no_follower_attached` (start, never read, await terminal status via `log.meta`, assert all frames present in order and status `done`); `test_second_start_for_same_session_is_refused` (`TurnInProgress`, first run still `running`, then after it finishes a new start succeeds); `test_stop_ends_the_run_with_status_stopped_and_is_idempotent`; `test_stop_is_owner_scoped` (another user's `stop` returns False and the run continues); `test_done_with_needs_confirmation_is_waiting_approval_and_frees_the_session`; `test_stream_exception_marks_failed_with_class_name_only` (assert the exception message text is not in any frame); `test_max_run_s_ends_a_runaway_stream`; `test_stale_run_is_reported_interrupted` (advance `FrozenClock` past `stale_after_s` without heartbeats, call `reconcile`, assert `interrupted` and that the session can be claimed again); `test_message_counted_once_on_first_token_and_given_back_when_failing_before_it` (count the two callbacks).
- [ ] **Step 3: Run** both files. Expected: FAIL.
- [ ] **Step 4: Implement** settings, `stop_task`, `TurnRunner` and the container wiring (`container.turn_runner` is `None` unless enabled; `ActiveTurns` and the cache instance are the container's existing ones so stop-all and cross-worker control apply).
- [ ] **Step 5: Run** `pytest tests/unit/test_server_run_turn_settings.py tests/unit/test_turn_runner.py tests/unit/test_stop_all.py tests/unit/test_pause_redirect.py -q`. Expected: all PASS, including the existing stop-all and pause suites unchanged.
- [ ] **Step 6: Commit** `feat(runs): TurnRunner, settings, ActiveTurns.stop_task`.

### Task 4: Routes: detach, follow, status, stop

**Files:**
- Create: `aura_core/api/turn_runs.py` (`register_turn_run_routes(router, container, ...)`, mirroring how `register_run_ops` is registered at `api/v3.py:3497`)
- Modify: `aura_core/api/v3.py` (`ChatRequest.detach: bool = False`; in `chat_stream`, branch to the runner when `payload.detach`)
- Test: `tests/unit/test_turn_runs_api.py`

**Interfaces:**
- Consumes: Task 3 `TurnRunner`; `admit_turn`/`release_turn` (reservation); `principal`, `enforce_rate_limit` as `chat_stream` uses them.
- Produces (all under `/api/v3`, owner-scoped):
  - `POST /chat/stream` with `detach=true`: after `admit_turn`, `runner.start(...)` with `session_key = payload.session_id`; responds `200 text/event-stream` that follows the log from seq 0, each SSE message carrying `id: <seq>` and the same `event:`/`data:` shape as today, plus header `X-Run-Id`. Disconnecting ends only the follower. `409` body `{"error":"turn_in_progress","run_id":...}` when the session already has a running run (the reservation is given back). `400 server_run_disabled` when the flag is off. `response_schema` stays refused as today.
  - `GET /chat/runs/{run_id}`: `{run_id, status, last_seq, first_seq, created_at, updated_at}` (calls `reconcile`).
  - `GET /chat/runs/{run_id}/events?after=<seq>&limit=<n>&wait_s=<s>`: JSON `{status, frames:[{seq, at, type, data}], last_seq, gap, done}`; long-polls up to `min(wait_s, follow_max_wait_s)` seconds when no newer frame exists and the run is not terminal; `done` is true when the run is terminal and no frame remains after `last_seq`.
  - `POST /chat/runs/{run_id}/stop`: `{stopped: bool, status}`; idempotent.
  - Errors: 404 `run_not_found` for a missing run or another user's.

- [ ] **Step 1: Write failing API tests** (the repo's HTTP test client pattern in `tests/unit/test_stop_all.py` / `test_api_surface.py`, flag on): `test_detached_run_survives_client_disconnect_and_replays` (raw-ASGI disconnect after the first frame as in `tests/integration/test_plan_enforcement.py:_drive_stream_then_disconnect`; then `GET .../events?after=0` returns every frame, `done` true, status `done`); `test_events_after_seq_returns_only_newer`; `test_events_long_poll_returns_when_a_frame_arrives` (start a slow stream, poll with `wait_s`, assert it returns before the run ends); `test_second_detached_send_same_session_is_409_with_run_id`; `test_other_user_gets_404_on_status_events_and_stop`; `test_stop_endpoint_ends_run_and_is_idempotent`; `test_detach_with_flag_off_is_400_and_attached_stream_is_unchanged`; `test_attached_stream_still_cancels_on_disconnect` (the existing behaviour with `detach` false, so `test_sse_keepalive.py` and the plan-enforcement tests stay valid); `test_gap_flag_in_events_when_cap_dropped_frames`.
- [ ] **Step 2: Run** `pytest tests/unit/test_turn_runs_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** the routes and the `detach` branch. The follower generator reads the log with short sleeps (≤0.2 s) until terminal, and sends `: keepalive` comments on the same 15 s cadence as `with_keepalive`; it never touches the runner task. `reconcile` runs on every follower wake so a dead worker's run ends for its followers.
- [ ] **Step 4: Run** `pytest tests/unit/test_turn_runs_api.py tests/unit/test_sse_keepalive.py tests/integration/test_plan_enforcement.py -q`. Expected: PASS with the two existing files unchanged.
- [ ] **Step 5: Commit** `feat(runs): detached chat streams, follow, status and stop routes`.

### Task 5: Stop-all, reachability, architecture pins, docs

**Files:**
- Modify: `scripts/api_reachability.py` (TRIAGE entries for the three new routes and the `detach` field), `docs/guides/api-reachability.md` (regenerated by the script), `docs/guides/api-reference.md` (routes and frame ids), `docs/status/BACKEND_STATUS.md` (a dated entry saying BUILT, TESTED locally, not CI-run, not deployed, no live proof)
- Test: `tests/unit/test_turn_runs_stop_all.py`, an addition to `tests/architecture/` pinning that `kernel/turn_runner.py` imports no `adapters`/`api`/`container`

- [ ] **Step 1: Write failing tests:** `test_stop_all_ends_detached_runs` (`POST /agents/stop-all` while a detached run streams: run status `stopped`, `count` returns 0, the HTTP caller is answered as before); `test_runner_module_respects_layering` (parse imports of `kernel/turn_runner.py`).
- [ ] **Step 2: Run** them. Expected: FAIL until wiring and pins exist.
- [ ] **Step 3: Implement** what the tests demand (no new behaviour expected beyond Tasks 3-4; if stop-all does not reach a detached run, fix it in `ActiveTurns`, not in the route). Add the TRIAGE entries; regenerate the matrix with the script named in `test_api_reachability.py`; write the docs entries.
- [ ] **Step 4: Run the whole gates:** `pytest tests/architecture -q`, then `pytest -q`, then `TESTING=True python -m unittest discover -p "test_*.py"`. Expected: all PASS; quote the exact counts in the status entry. Anything failing that is not caused by this work is reported, not skipped.
- [ ] **Step 5: Commit** `feat(runs): stop-all, reachability triage, architecture pin, docs`.

## Out of scope (explicit)

The cloud session record and one-open-per-repo rule (WP-03), the 24-hour hold and checkpoint-restore (WP-06), the 30-day purge and erasure (WP-07), client changes (WP-09), Postgres persistence of runs (frames are TTL'd cache data here), and the live phone check (WP-12). A Railway deploy during a run ends it as `interrupted` (drain is 150 s); this is surfaced, not hidden.

## Self-review

- **Spec coverage:** survives disconnect (T3, T4), return by seq (T2, T4), explicit stop (T3, T4, T5), one turn at a time (T3, T4), stop-all (T5), kernel unchanged as the only execution path (architecture note, T3), step/time limits (T3 `max_run_s`; existing kernel limits untouched), owner scoping (T4), encryption and TTL (T2). Not covered here by design: records bound to a repo (WP-03).
- **Types:** `RunMeta`, `RunFrame`, `TurnRunLog.read` signature and `TurnInProgress.run_id` are used identically in T2-T4.
- **Open points for the reviewer:** (1) one shared 4-worker Redis cache is assumed in production for cross-worker follow; with the in-memory cache only a single worker can serve a run. (2) `detach` as an opt-in request field was chosen over a new start route to keep today's clients untouched; say if you prefer a separate `POST /chat/runs`.
