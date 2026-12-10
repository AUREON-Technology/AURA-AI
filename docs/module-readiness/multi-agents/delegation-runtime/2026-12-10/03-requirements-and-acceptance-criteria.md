# Requirements and acceptance criteria

Source tags: **D-xx** user decision (`02-…`), **A-xx** assumption awaiting confirmation, **EXISTING** behavior already documented in an ADR. Release class: **GA** (blocks launch), **PILOT** (blocks enabling the flag, not GA), **POST** (after launch).

## Business rules

**BR-001 (D-01, PILOT).** A background delegated child MUST NOT execute any side-effecting tool, whatever its sensitivity or confirmation setting.
- Acceptance:
  - With `REASONING_BACKGROUND_DELEGATION=true`, a background child of `finance_advisor`, `task_planner` or `health_companion` that plans `create_*`, `update_*` or `delete_*` ends `failed` with a refusal naming the tool. No record changes.
  - The refusal is audited.
  - `delegate_to_agent`'s description says so.

**BR-002 (D-01, GA).** A synchronous child MUST keep exactly the target persona's grant after intersection with the caller's grant. A tainted turn MUST still refuse side-effecting tools.
- Acceptance: existing `test_delegation*.py` stay green. A new test asserts a clean sync child may create a record, and a tainted one may not.

**BR-003 (D-02 as finalised = Agents audit D-5, GA).** `POST /agents/stop-all` MUST cancel everything pending for the caller: running work, and every task in `queued` (including `run_at`-scheduled), `awaiting_approval` or `plan_ready`. It MUST NOT touch terminal, `plan_approved` or `plan_revised` tasks.
- Acceptance:
  - Submit one running, two queued (one scheduled 1 h ahead), one `awaiting_approval` and one `plan_ready` task. After stop-all, all five read `cancelled`.
  - Approving the cancelled `awaiting_approval` task answers 409, and approving the cancelled plan answers 409.
  - A second user's tasks are untouched.
  - Replaying stop-all is idempotent.
  - After the call, no cancelled task ever starts.
  - Holds across two workers (opt-in Redis test).

## Functional

**FR-001 (D-02, GA).** The stop-all response MUST report the number of tasks cancelled per prior status (`running`, `queued`, `awaiting_approval`, `plan_ready`) as an additive field. The client confirm dialog MUST state how many pending tasks will be cancelled, by kind, before the user confirms.
- Acceptance: an older client that ignores the new field still works. The Flutter test pins the count in the dialog.

**FR-002 (D-03, GA).** The Windows/Linux desktop IDE MUST provide a Tasks panel reachable from the IDE shell with: list (status, persona, queue position), detail with 5 s polling while live, plan review (approve, feedback, reject), per-call approval of held actions with risk flags, cancel with confirmation, retry, and delivery (PR or ZIP).
- Acceptance:
  - `isReachableRoute(desktop: true)` admits the new route, and the redirect no longer sends it to `/ide`.
  - A widget test per action calls the same `AgentTaskRepository` methods as mobile.
  - The panel works in Arabic RTL.
  - Windows CI is green (a Windows-only failure counts as a defect).

## Data integrity

**DATA-001 (D-04, GA).** The system MUST NOT return 202 for a task whose record write was not confirmed, and MUST NOT silently drop an accepted task whose record is missing at execution time.
- Acceptance:
  - With the cache write failing (fault-injected), `POST /agents/tasks` returns 503 `task_store_unavailable` with `Retry-After`. No orphan idempotency claim remains.
  - With the record deleted after acceptance, the task is visible to its owner as `failed` with error kind `lost` (never "not found") and a metric is incremented.
  - Task keys are stored under an eviction-safe policy (separate Redis DB or instance with `noeviction`), in both compose files (parity test) and in Railway settings (documented as verified or not).

**DATA-002 (D-04, GA).** An idempotency claim MUST NOT lock a key for 24 h after the claiming process dies before storing the task.
- Acceptance: kill-between-claim-and-store test: the retry with the same key within 60 s either replays the task or creates it. It never returns 409 `idempotency_in_progress` for longer than the claim lease.

## Security and privacy

**SEC-001 (D-01, PILOT).** Background child refusals under BR-001 MUST be audited with caller, target persona and tool name.

**SEC-002 (A-04, GA).** Cancelling a task in `awaiting_approval` MUST revoke the held confirmation so it can no longer be approved through `/chat`.
- Acceptance: cancel, then approve the held id → refused.

**SEC-003 (A-03, GA).** Submit, cancel, approve, retry and plan approve/feedback/reject MUST write an audit record (actor, task id, action, outcome).

**SEC-004 (EXISTING, GA).** Every read or write of tasks, handoffs and subtasks MUST be owner-scoped. A foreign id returns 404.
- Acceptance: `security/test_idor.py` task cases plus a new cross-user test for `list_handoffs` and `/agents/pause|resume|redirect`.

**SEC-005 (GA).** A queued task MUST re-validate the owner's team membership or `knowledge_owner` at run time, in addition to the capability re-check done on approve and retry.
- Acceptance: remove a member after queueing, then the task fails `forbidden`.

**SEC-006 (GA).** `get_handoff` and `list_handoffs` MUST carry the same personal-data tag as `list_agent_tasks`, so a team-scoped turn cannot read them.

**SEC-007 (OD-03, deferred).** Whether task content is encrypted at rest in Redis is a data-classification decision, not yet taken.

## Integration

**INT-001 (A-02, GA).** The `approval_needed` push for a task MUST carry `task_id`, and the client MUST route it to `/engineer-tasks/:id`. `task_finished` MUST be sent for non-Engineer personas too, or the omission documented.
- Acceptance: a client test taps the push and lands on the task detail. A backend test pins the payload.

**INT-002 (POST).** The client SHOULD use `unavailable_tools` to explain greyed-out tools (ADR-058's stated purpose).

## UX

**UX-001 (GA).** The list-tile Cancel MUST confirm, like the detail page. The held-call card MUST show `risk_flags` and `diff_preview` when the backend sends them. The Tasks-page quick box MUST check Engineer consent before enqueueing. The cancel result MUST reflect `cancel.accepted/note`. Specific error codes (`plan_action_taken`, `task_not_retryable`, `approval_expired`, `idempotency_in_progress`) MUST have localized messages.

**UX-002 (GA).** The task list MUST refresh itself while any task is live, and MUST NOT silently hide tasks beyond 20 without a cue.

## Non-functional

**NFR-001 (D-05, GA/PILOT).** `REASONING_BACKGROUND_DELEGATION` and `REASONING_STRUCTURED_HANDOFF` MUST ship disabled at GA. Enabling them for a pilot requires BR-001 plus the proof set: two real Redis workers (ADR-040), a real-model handoff run, the opt-in `tests/load/test_task_record_redis.py` result, and the locked-environment full suite.

**NFR-002 (POST).** Background delegation SHOULD emit metrics (submitted, completed, failed, cancelled, cap refused). A child run SHOULD record its parent run id.

**NFR-003 (POST).** The settings validator SHOULD reject `agent_task_deadline_s` shorter than the Engineer loop deadline plus 60 s when the Engineer is a background target.

**NFR-004 (GA).** The queued→running transition MUST be a compare-and-set so two workers cannot run one task.
- Acceptance: a two-worker race test on real Redis (opt-in) runs a task exactly once.

**BR-004 (A-01).** Delegation depth MUST stay at 1 and custom agents MUST NOT be delegation targets until separately decided. A test SHOULD pin both.
