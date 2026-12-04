# Engineer Projects — Phase 5 Implementation Plan: reliability and keeping the person informed

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A project task can wait for the person and recover from a restart. The person is told when it needs them or has finished, and can see that it is moving. This closes the actionable parts of COMP-009, UX-05 and UX-10. COMP-001 (a live model slot and a proof run) needs the owner's configuration.

**Architecture:**
- **Approval window.** A background task's held calls (push, commit, draft PR) wait `AGENT_TASKS_APPROVAL_TTL_S` (default 24 h) instead of the chat turn's 1 h. The task says "waiting for you" for days, and approving it the next morning must still work. The mechanism is `PendingConfirmationStore.issue(..., ttl_s=)`; the kernel passes the longer window when the turn has a `task_id`.
- **Retry.** `POST /agents/tasks/{id}/retry` re-queues a task that failed with `retryable: true` (a restart's `interrupted`, a saturated provider) from its stored request, as a new attempt of the same task. Idempotent with `client_request_id`. Anything else answers 409.
- **Notifications.**
  - Two new inbox kinds:
    - `plan_ready` (params `task_id`): the analyst's plan waits for review;
    - `task_finished` (params `task_id`, `status`): an Engineer task succeeded, failed or was cancelled.
  - A push for each, with generic wording only (the lock-screen rule in ADR-060).
  - Raised by the task queue when it records the final state. Approval-waiting already notifies (inbox and push).
- **Progress (UX-05, partial).** The task page refreshes while a task is queued, running or awaiting approval. It shows elapsed time, the queue position, and a "this can take several minutes" note. Live per-step progress needs the task runner on the streaming path; that is stated as open.
- **Design-system drift (UX-10).** The tasks list and the history page's PR link use the typography tokens, not raw font sizes or `Courier`.

**Spec:** the audit report (COMP-009, UX-05, UX-10) and ADR-060 to ADR-064.

## Global Constraints

- **No migration.** Tasks stay in the cache (ADR-043); durability beyond the TTLs is out of scope and said so.
- **No user-visible prose on the server.** A notification is a kind and its params; the app translates it (`domain/notifications.py`).
- **Push wording is generic:** "A plan is ready for your review." / "A task has finished." No goal text and no names on a lock screen.
- **A retry admits like a submission:** rate limit, plan entitlement, consent.

## Review Focus

1. **Approving a task's held call 23 hours later** still runs it. Approving a *chat* hold after 1 h and 1 s still fails as before. (Task 1: `test_a_task_hold_waits_a_day_and_a_chat_hold_an_hour`.)
2. **Retrying a task that succeeded, or one whose failure is not retryable**, answers 409 and changes nothing. (Task 2: `test_only_a_retryable_failure_can_be_retried`.)
3. **Two retries with the same key** queue the task once. (Task 2: `test_a_retry_is_idempotent`.)
4. **A task the person cancelled** raises `task_finished` with status `cancelled` once, not twice. (Task 3: `test_finished_is_raised_once_per_task`.)
5. **The new notification kinds** render in the app with a way to open the task. An older app that does not know a kind still shows something. (Task 4.)

---

### Task 1: The background approval window

- `execution/confirmations.py` `issue(..., ttl_s=None)`: the record, the ledger's `expires_at` and the claim use it.
- `kernel/kernel.py` `_hold_for_confirmation`: pass `ttl_s=settings.agent_tasks.approval_ttl_s` when `request.task_id`.
- Settings: `AGENT_TASKS_APPROVAL_TTL_S` (default 86,400, min 3,600, max 7 days).
- Test file: `tests/unit/test_task_approval_window.py`.

### Task 2: Retrying an interrupted task

- `api/agent_tasks.py`: `POST /agents/tasks/{id}/retry`.
- IDOR entry.
- Test file: `tests/unit/test_task_retry.py`.

### Task 3: Plan-ready and task-finished notifications

- `domain/notifications.py`: the two new kinds.
- `tasks/queue.py`: an `on_finished` hook, wired by the container to the inbox and the push notifier.
- `push/notifier.py`: `notify_task_update(user_id, *, kind, task_id)`.
- Test file: `tests/unit/test_task_notifications.py`.

### Task 4: Client — notifications, retry, progress, typography

- `notification_center.dart`: the two kinds, opening `/engineer-tasks/{task_id}`.
- Repository: `retry(id)`.
- Detail page:
  - **Try again** for a retryable failure;
  - elapsed time and queue position while queued or running;
  - refresh while `awaiting_approval` too.
- `agent_tasks_page.dart` and `engineer_history_page.dart`: typography tokens.
- l10n in English and Arabic.
- Tests in `test/engineering_task_progress_test.dart`.

### Task 5: Docs and verification

- ADR-065.
- Full suites.
- **Status files** (Phases 1–5).
- Report §12.
- Push, and update the PR.
