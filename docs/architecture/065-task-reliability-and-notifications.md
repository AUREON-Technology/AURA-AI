# ADR-065: project tasks wait for the person, recover from a restart, and say when they need them

Status: Proposed (built and tested on the in-memory substrate; **no real push has been sent** for
these kinds, nothing is deployed, and no CI run has executed it)

## Problem

Audit finding COMP-009 and UX-05, as they apply to project tasks after ADR-061 to ADR-064:

- **Held calls expired after an hour.** A background Engineer task that stops on its push or draft
  PR says "waiting for you" for days (the task record lives 7 days). But its held calls expired
  after the chat turn's 1 hour, so approving it the next morning failed.
- **Restarts lost work.** A restart leaves a running task `failed` / `interrupted` with
  `retryable: true`. The only way on was to submit it again by hand, losing its plan link,
  delivery and attachments.
- **Nobody was told about the plan or the end.** The person was notified when a call waited for
  approval (ADR-060), but not when a plan was ready to review or a project had ended.
- **Pages showed no progress.** A queued or running task's page showed nothing but its status.

## Decision

### The approval window

`PendingConfirmationStore.issue(ttl_s=)` sets one hold's window. The kernel passes
`AGENT_TASKS_APPROVAL_TTL_S` (default 24 h; 1 h to 7 days) when the turn belongs to a task. Chat
holds keep their hour: the person is right there.

### Retry

`POST /agents/tasks/{id}/retry`:
- **What it does:** re-queues a task that failed with `retryable: true`. It runs as the same task,
  from its stored request, as a new attempt, with its delivery, plan link and attachments
  unchanged.
- **Admission:** like a submission (rate limit, entitlement, consent). Idempotent with
  `client_request_id`.
- **Refusals:** anything else is `409 task_not_retryable`. Another person's task is 404.

### Notifications

- **Two new kinds** (`domain/notifications.py`):
  - `plan_ready {task_id}`: an analyst task ended `plan_ready`;
  - `task_finished {task_id, status}`: an Engineer task ended `succeeded`, `failed` or
    `cancelled`.
- **Where they come from.** The task queue's new `on_finished` hook raises them once per task,
  status and attempt (dedupe key). Ordinary tasks raise nothing new, and approval-waiting already
  notifies when a call is held.
- **The push.** `PushNotifier.notify_task_update` sends generic wording only: "A plan is ready for
  your review." / "A task has finished." No goal text reaches a lock screen (ADR-060's rule).
- **In the app.** The inbox entries open the task; an unknown kind still shows a generic line.

### Progress (UX-05, partial)

The task page shows:
- the place in line while queued, or the elapsed time while running;
- a note that the page can be left and the person will be notified.

It re-reads the task every 5 seconds while it is queued, running or waiting for approval.

### Design-system drift (UX-10)

The tasks list and the history page use the typography tokens instead of raw font sizes and a
hard-coded `Courier`.

## Not built (stated, not hidden)

- **No step-by-step progress for a background task.** The task runner calls `kernel.run`, which
  reports nothing until the turn ends. Live steps need the runner on the streaming path, or a
  progress hook in the kernel. That is a larger change to the one execution path, and it is left
  open rather than done halfway.
- **Tasks still live in the cache, by ADR-043's decision.** A task outlives a restart only as long
  as Redis keeps its record (7 days by default). Nothing is moved to Postgres here.
- **The notification is raised only when a run ends.** A task cancelled while queued (before it ran)
  raises nothing, because the person did that themselves.
- **No real FCM delivery of the new kinds has been run** (ADR-060's caveat applies).
