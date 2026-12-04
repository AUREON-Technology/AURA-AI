# ADR-063: delivering a project task — the recorded branch and base, a ZIP, or the person's folder

Status: Proposed (built and tested on the in-memory substrate with a scripted model and an in-memory
GitHub; **no real pull request has been opened by a task**, nothing is deployed, and no CI run has
executed it)

## Problem

The audit (`audit-reports/engineer-task-to-delivery-objective-compliance-audit.md`) found three
gaps in delivery:

- **COMP-008: delivery was left to the model.** It chose the branch name, the base and even the
  repository. A missing `repo` argument fell back to the deployment's default repository.
- **COMP-004: no ZIP existed.** Nothing produced a ZIP, and nothing decided between "PR" and "ZIP".
- **UX-06 and UX-07: the result and the steps were invisible.**
  - The person could not see the delivery steps or the result.
  - A background Engineer task that stopped on a held push or PR could never continue:
    `POST /agents/tasks/{id}/approve` had no client caller.

The owner decided:
- D-1: PRs are drafts.
- D-2: the agents' branch is `aura/<task-id>-<short-name>`.
- D-4: no repository means a ZIP on a cloud run, and the person's own folder on a desktop run.
- D-7: push, commit and PR are each confirmed.

## Decision

### The turn knows its task

A task's turn carries `delivery`: `TurnRequest.delivery`, kept in the stored request. The kernel
hands `task_id` and `delivery` to every tool call in `ToolContext.metadata`.

### The tools enforce delivery (`tools/coding.py`, `_delivery_guard`)

These rules apply when a call carries a task delivery:

- **Which tools.** `github_create_branch`, `github_commit_files`,
  `github_create_draft_pull_request` and `git_push` are checked, and `git_checkout_branch` when it
  names a branch.
- **What they must match.**
  - The repository must be the recorded one; when the model omits it, the task's repository is
    supplied, never the deployment default.
  - The branch must be the agents' branch.
  - A pull request's base must be the chosen base.
- **No repository means no GitHub writes at all.**
- **Refusals name the expected value**, so the agent loop's replan can correct itself.
- **Chat turns are unchanged:** a call without a task delivery is not checked.

### The planner is told (`domain/delivery.py`, `delivery_note`)

An Engineer task's planning goal ends with one server-written paragraph. Depending on the task, it
says one of three things:
- push to the branch and open a draft PR into the base;
- call `package_workspace` last;
- there is nothing to deliver.

It is part of the goal, so replans keep it. The tools enforce the same thing whatever the plan
says.

### The ZIP (`package_workspace`, `tasks/artifacts.py`)

**What goes in.** The Engineer's tool:
- lists the workspace, leaving out `.git`, `node_modules`, `__pycache__` and virtualenvs;
- reads each file through the runner;
- builds a deterministic ZIP on the gateway (`build_workspace_zip`).

The Engineer's own file tools write only UTF-8 text, so text-only packaging covers what it can
create. Anything else is listed as skipped, never dropped silently.

**Limits.** 500 files, 20 MB of source, 10 MB zipped. Over any of them, nothing is stored.

**Where it is kept.** It is filed under the task in the shared cache, keyed by an owner digest,
for `AGENT_TASKS_ARTIFACT_TTL_S` (default 7 days). This follows ADR-043's "no table" decision for
tasks.

**When it refuses.** Outside a project task, and on a paired desktop, where the code already sits
in the person's folder (D-4).

**Confirmation.** It needs none: `side_effecting=False`, because it writes only to the person's
own download store.

### Serving and reporting

- **Download.** `GET /agents/tasks/{id}/artifact` serves the ZIP to its owner only. It answers 404
  for anyone else, when there is no package, and after expiry.
- **What was delivered.** `GET /agents/tasks/{id}` adds `delivered {pr_url, artifact}`. The PR URL
  comes from the Engineer run records with the task's correlation id, which every turn of a task
  carries, resumes included.

### The app (task page)

- **Waiting for you.** Each held call is shown with its headline, repository, branch, base and file
  count. Its own **Approve** sends exactly that call's approval id. **Stop task** is confirmed
  first.
- **Delivery steps.** *Push the work to `aura/…`* → *Open the draft pull request*, or *Package the
  project as a ZIP*. Each step is *Done*, *Waiting for you* or *Not yet*.
- **Delivered.**
  - *Open pull request*, plus copy;
  - *Download ZIP*, with the file count, the size and what was left out;
  - or, on desktop, a note that the files are in the person's folder.

## What this does not change

- **Confirmations are as before.** Every push, commit and pull request is still confirmed on its
  own (D-7). Pull requests are always drafts (D-1). The default branch is never pushed to.
- **No server-side completion step.** No step runs on its own "when the task finishes". Delivery is
  the Engineer's last planned steps, constrained by the tools.

  We chose this over a kernel completion hook for two reasons. A completion hook would need a
  second, non-model plan path through confirmation and resume. And the agent loop already replans
  when a delivery step is refused or fails.

## Not built, or not proven (stated, not hidden)

- **No real repository has received a task's PR.** The tests use the in-memory GitHub client
  (`tests/load/test_github_live.py` is the opt-in live check, and it was not run).
- **The ZIP lives in the cache.** That is Redis in production, so a 10 MB value is allowed but not
  cheap. A blob store would be the better long-term home (COMP-009).
- **If the Engineer never calls `package_workspace`, there is no ZIP.** It is told to, and the
  delivery steps show "Not yet", but nothing forces it at the end of the task.
- **A desktop task's folder path is not shown**, because the server does not record it on the task.
