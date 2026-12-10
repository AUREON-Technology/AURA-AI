# Gap and risk register

Severity: P0 critical, P1 high, P2 medium, P3 low. **[V]** = I checked the code myself. **[S]** = reported by an exploration pass, not confirmed by execution. Nothing here was reproduced at runtime.

## P1: release blockers

### G-01: Stop all does not cancel queued or scheduled tasks. [V]
- Requirement: BR-003, FR-001. Decision: D-02.
- Evidence: `api/v3.py:2974-3050` calls `active_turns.stop_user` and `agent_tasks.cancel_all` (system B) only. No `task_queue` reference in stop-all, pause, resume or redirect. A queued or `run_at` task (up to 24 h ahead) starts after Stop.
- Impact: the user's emergency stop does not stop pending agent work, including Engineer commits and pushes.
- Impact (also): an `awaiting_approval` task and a `plan_ready` plan stay approvable after "stop everything".
- Fix: cancel everything pending in the same call (running, queued, scheduled, `awaiting_approval`, `plan_ready`) through `task_queue.cancel`, add per-status counts to the response and the confirm dialog. Same work item as AG-101.
- Verify: BR-003 acceptance, including a two-worker Redis run.

### G-02: Delegated children can write personal records without confirmation. [V by code reading]
- Requirement: BR-001, BR-002, SEC-001. Decision: D-01.
- Evidence: `tools/delegation.py:139-148` promises read-only. `domain/tools.py:253-258` forces confirmation only at CONFIDENTIAL and above. `tools/records.py:198-205` makes `create_*`, `update_*` and `delete_*` side-effecting at PERSONAL. `registry.py:360-386` grants them to task_planner, finance_advisor and health_companion.
- Impact: an unattended background child can change tasks, expenses and health records. Latent while the flag is off by default (`settings.py:1390`).
- Fix: refuse side-effecting tools in background children, and correct the description.
- Verify: BR-001 acceptance. Blocks the pilot, not GA.

### G-03: An accepted task can be silently lost. [V]
- Requirement: DATA-001, DATA-002. Decision: D-04.
- Evidence: `adapters/redis_cache.py:115-138` swallows get, set and delete errors. `tasks/store.py:72-79` does not check the write. `tasks/queue.py:503-507` drops a task whose record is gone, with a log line and a `failed` outcome nobody reads. The VPS prod Redis uses `allkeys-lru` at 512 MB (`deploy/docker-compose.prod.yml:1408-1420`). Railway's settings are not visible [UNVERIFIED].
- Impact: lost plans and scheduled Engineer work after a 202.
- Fix: DATA-001 and DATA-002.

### G-04: The task UI is unreachable on Windows and Linux. [V]
- Requirement: FR-002. Decision: D-03.
- Evidence: `core/routing/router.dart:747`, `760-782`. `isDesktopIde` is true on those platforms and the allow-list has no task route. The Control Center "Agent tasks" section lists local git worktrees, not `/agents/tasks`.
- Impact: a task awaiting plan review or approval for up to 24 h cannot be acted on from the user's own desktop app.
- Fix: the Tasks panel (WP-04).

## P2: required before general availability

| ID | Finding | Evidence | Req |
|---|---|---|---|
| G-05 | `approval_needed` push has no `task_id`, so a tap opens a chat session or History. `task_finished` is sent only for the Engineer persona. [V] | `push/notifier.py:103`, `push_registrar.dart:90-91`, `container.py:2873` | INT-001 |
| G-06 | No audit records for task submit, cancel, approve, retry or plan decisions. [S] | `agent_tasks.py` has no `audit.record` | SEC-003 |
| G-07 | Task cancel does not revoke the held confirmation. [S] | no `tool_confirmations` use in `queue.py` or the cancel route | SEC-002 |
| G-08 | queued→running is a plain save, not a compare-and-set. A requeue by `recover()` plus a stalled worker could double-run. [S] | `tasks/queue.py:537`, `268`, `agent_tasks.py:833-860` | NFR-004 |
| G-09 | An idempotency claim is released only on an in-process exception, so a crash leaves 409 `idempotency_in_progress` for up to 24 h. [S] | `agent_tasks.py:371-378`, `645-684` | DATA-002 |
| G-10 | A queued task does not re-validate team membership or `knowledge_owner` when it runs. [S] | `_regranted` re-checks capabilities on approve and retry only (`agent_tasks.py:342`) | SEC-005 |
| G-11 | Task goal, result and attachment text are plaintext in Redis. `AgentTaskStore` takes no cipher, while `CacheTurnRunLog` does. [V] | `container.py:836-849` | SEC-007 |
| G-12 | Quick-add on the Tasks page enqueues an analyst task without the consent check. A 403 parks as "not sent" and Resend loops. [V per explorer] | `agent_tasks_page.dart:55` | UX-001 |
| G-13 | The list has no polling. A fixed `limit=20` hides older tasks. The backend keeps 200 and has no cursor. [V per explorer] | `agent_task_repository.dart:496` | UX-002 |
| G-14 | The held-call card ignores `risk_flags` and `diff_preview`. [V per explorer] | `agent_task_detail_page.dart:343-375` | UX-001 |
| G-15 | `get_handoff` and `list_handoffs` lack the personal-data tag that `list_agent_tasks` has. [S] | `delegation.py:495` vs `549-580` | SEC-006 |
| G-16 | Index updates for handoffs and subtasks are read-modify-write under a per-process lock, so entries can be lost across workers. [S] | `agents/tasks.py:220-227`, `handoff.py:309-313` | n/a (post) |

## P3: after launch

| ID | Finding |
|---|---|
| G-17 | Background delegation has no metrics. Child runs are not linked to parent runs. |
| G-18 | The 900 s background deadline is shorter than the 960 s Engineer loop deadline. The validator covers the queue only. |
| G-19 | The cancel UI always says "stopped". Several server messages and size units are hard-coded English. |
| G-20 | Docs drift: two files numbered ADR-061 and two numbered ADR-073, "eight personas" versus 9, ADR-041 on stop-all, and the delegation description versus behavior. |
| G-21 | No client consumer for `unavailable_tools` or `PUT /agents/{id}/config`. The custom-agent screen cannot narrow `allowed_tools`. |
| G-22 | The admin console has no agent or task surface (OD-02). |
| G-23 | `test_a_sub_turn_needing_confirmation_fails_cleanly…` in `tests/unit/test_delegation.py` has no assertions. |
| G-24 | No test covers depth above 1, a cycle, `max_depth=0` or a custom-agent target. No cycle detection exists in code. |

## Verification gaps (not defects)

- ADR-040 (two real Redis workers, real-model handoff), ADR-043 (real Redis, Docker, `/voice/task` through nginx), ADR-059 (two real Redis clients) and ADR-060 (no push has ever been sent) have no committed proof.
- Opt-in suites not run: `tests/load/test_task_record_redis.py`, `test_agent_tasks_postgres.py`, `test_custom_agents_postgres.py`, and `tests/certification/test_agent_containment.py` (6 tests, live target only).
- The locked environment, the full unit suite, the legacy `unittest` tree, and the Flutter and admin suites were not run. CLAUDE.md records that no backend CI has run since about 2026-10-31.
