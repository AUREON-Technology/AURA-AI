# Implementation plan

Status: PLAN. Nothing is approved for implementation yet. Files and components are **estimates** until verified during implementation. Estimates of effort are deliberately omitted (not supportable from discovery).

Tooling per layer: backend `pytest` (default suite, in-memory), `pytest tests/architecture`, opt-in `-m load` for real Redis or Postgres, legacy `unittest` tree; client `flutter analyze` and `flutter test`. Use the locked environment (CLAUDE.md) for any result that is to stand.

## 1. Release blockers (P1)

### WP-01: Stop all covers the task queue (G-01, BR-003, FR-001)
- Scope: list the owner's tasks and cancel those in `queued` (including scheduled), `running`, `awaiting_approval` and `plan_ready` through `task_queue.cancel` from `stop_all_agents` (the same correction as AG-101, so coordinate with that work package rather than building it twice). Add per-status counts to the response (additive). Update the Flutter confirm dialog and `run_history_repository.dart`.
- Likely files: `tasks/queue.py`, `api/v3.py`, `agent_stop_all` client code and tests.
- Compatibility: an additive field, so older clients keep working.
- Tests: ASGI test (running, queued, scheduled, `awaiting_approval`, `plan_ready`; approve and plan-approve then answer 409), idempotent replay, cross-user, and an opt-in two-worker Redis test.
- Depends on: none. Do first.

### WP-02: A task store that does not lose work (G-03, G-09, DATA-001, DATA-002)
- Scope: a strict write path for `AgentTaskStore` (raise on a failed write, verify before returning 202), a 503 `task_store_unavailable` with `Retry-After`, a `lost` failure kind for a missing record, claim lease for idempotency, eviction-safe storage for task keys in both compose files and Railway, a metric and alert for `lost`.
- Likely files: `adapters/redis_cache.py` (a strict variant, not a behavior change for other callers), `tasks/store.py`, `tasks/queue.py`, `api/agent_tasks.py`, `deploy/docker-compose.{prod,dev}.yml`, parity and compose tests, `control/assets/aura-alerts.yml`.
- Compatibility: a new 503 code and error kind. The client already treats 5xx as retryable via the outbox (verify). No schema change.
- Risks: changing the cache's error semantics for other callers. Keep the change local to the task store.
- Tests: fault-injected cache (write fails, record vanishes), kill-between-claim-and-store, compose parity (`test_compose_security_parity.py` style), opt-in real Redis eviction check.
- Depends on: none. Parallel to WP-01.

### WP-03: Background children are read-only (G-02, BR-001, SEC-001)
- Scope: mark a background child's context so the kernel refuses any side-effecting tool for it, audit the refusal, and rewrite the tool description. Synchronous behavior unchanged (BR-002).
- Likely files: `tools/delegation.py`, `agents/tasks.py`, `kernel/kernel.py` (or the tool policy), `tests/unit/test_background_delegation.py`.
- Tests: the BR-001 matrix across the three record personas plus a clean sync child still writing.
- Gate: required before the flag is ever enabled (D-05). Not a GA blocker while the flag is off.

### WP-04: Tasks panel in the desktop IDE (G-04, FR-002)
- Scope: a route and panel under `aura_client/lib/desktop/` reusing `AgentTaskRepository`, `AgentTaskOutbox` and the detail widgets; admit the route in `isReachableRoute`; menu and command entries.
- Likely files: `core/routing/router.dart`, `desktop/shell/*`, a new `desktop/tasks/` folder, tests including the router allow-list.
- Depends on: WP-02 (error codes) and the UX fixes in WP-06 so the panel does not copy known defects.
- Verification: `flutter analyze`, `flutter test`, Windows CI job, and a manual run on a real Windows and Linux desktop. Headless CI cannot judge layout or screen readers.

## 2. Required before general availability (P2)

### WP-05: Audit, hold revocation, double-run safety (G-06, G-07, G-08, SEC-002, SEC-003, NFR-004)
- Audit records for HTTP task actions. Cancel revokes the held confirmation. A compare-and-set for queued→running, requeue and approve. A two-worker race test (opt-in Redis).

### WP-06: Push deep link and client UX (G-05, G-12, G-13, G-14, INT-001, UX-001, UX-002)
- Add `task_id` to the approval push and route it. Decide `task_finished` for non-Engineer personas. Tile-cancel confirmation, consent check in quick-add, risk flags and diff preview on the held-call card, polling on the list, localized error messages. Mobile, web and macOS tests.
- Depends on: WP-01 for the stop-all dialog wording.

### WP-07: Tenancy and privacy (G-10, G-11, G-15, SEC-004..SEC-007)
- Re-validate team membership at run time, tag the handoff tools, add the missing cross-user tests. For G-11, first resolve OD-03.

## 3. Pilot gate (before enabling background delegation or handoff)

### WP-08: Proof runs (D-05, NFR-001)
- Two real Redis workers for background delegation, a real-model handoff run, `tests/load/test_task_record_redis.py`, the locked-environment full suite plus the legacy tree, and the opt-in cert suite against a live target. Commit the reports. Resolve OD-01.

## 4. Post-launch (P3)

- **WP-09:** metrics for background delegation, parent run link, deadline validator (G-17, G-18, NFR-002, NFR-003).
- **WP-10:** docs reconcile and test hygiene (G-20, G-23, G-24, BR-004), plus the client consumers for `unavailable_tools` and custom-agent tool narrowing (G-21, INT-002).

## Sequencing

`WP-01 ∥ WP-02 ∥ WP-03` → `WP-05` → `WP-06` → `WP-04` (the IDE panel last, so it reuses the fixed client code) → `WP-07` → GA candidate → `WP-08` → pilot → `WP-09`, `WP-10`.

Backend work packages deploy before the clients that depend on them. All backend contract changes in this plan are additive.
