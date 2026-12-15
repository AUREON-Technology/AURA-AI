# ADR-061: project tasks — the analyst plans, the person approves, the Engineer builds

> **Numbering:** two ADRs are numbered 061. This one is the project-tasks / analyst ADR; the other is
> `061-per-user-tool-concurrency.md`. Say which when you cite "ADR-061". Renumbering is the owner's
> call, so neither file has been renamed.

Status: Proposed (server side built and tested on the in-memory substrate; **no real model has
written a plan**, nothing is deployed, and no CI run has executed it)

## Problem

The objective audited in
`audit-reports/engineer-task-to-delivery-objective-compliance-audit.md` is:
1. a person submits a project;
2. an agent analyses it and writes a plan;
3. the person approves the plan;
4. only then does the Engineer build it.

**The existing gate approves tool calls, not a project plan.** ADR-040's `plan_mode: review` holds
a per-turn plan of tool calls (at most 12 steps) and hands out one approval id per call. That is
the wrong unit for "approve the plan for this project". A whole project is not a list of tool
calls, and the person must be able to read it as a document before anything runs.

## Decision (owner decisions D-1 to D-7, report §10)

### The analyst persona (D-6)

- `analyst` has reading, analysis and planning tools only. It has no side-effecting tool, and its
  risk ceiling is `PERSONAL`.
- Its prompt fixes the plan's sections: Summary, Milestones, Acceptance criteria, Assumptions,
  Questions, Complexity.

### Plan states on the task

- An `analyst` task that finishes ends `plan_ready`, not `succeeded`. This is keyed on the persona
  that actually ran (`resolved_agent`).
- Three routes act on a `plan_ready` task:

| Route | What it does | Analyst task becomes |
|---|---|---|
| `POST /agents/tasks/{id}/plan/approve` | Creates an **Engineer** task | `plan_approved` |
| `POST /agents/tasks/{id}/plan/feedback` | Creates a **revised analyst** task, given the plan and the person's words | `plan_revised` |
| `POST /agents/tasks/{id}/plan/reject` | Nothing runs | `plan_rejected` |

- `handoff` links both directions: `{to_task_id, kind}` on the plan task, `{from_task_id, kind}` on
  the task it led to.

### How the plan travels

- **As DATA, never as SYSTEM:** the plan is split in order into caller-context entries of at most
  2,000 characters (ADR-006, AR-5).
- **A truncated plan cannot be approved** (`422 plan_truncated`), because the Engineer would build
  half of it.

### Safety and consistency

- **New tasks take the normal path.** A task created by approval or revision goes through the same
  path as a submission: `to_turn`, plan entitlement, Engineer consent preflight, and reservation
  (`_submit_task`).
- **A refusal leaves the plan open.** If creating the new task is refused (consent, quota, a full
  queue), the plan stays `plan_ready`, so the person can fix the cause and approve again.
- **One decision per plan.** A per-plan claim (`plan-decision`) means two devices cannot both
  approve. `client_request_id` makes a retried approval return the same Engineer task.

### What approval does not do (D-7)

- **It confirms no tool call.** Push, commit and the draft pull request are still each confirmed
  on their own.

### Delivery intent

- A task may carry `delivery: {repo, base, target}` (`domain/delivery.py`). It records:
  - the mode: a draft PR with a repository (D-1); otherwise a ZIP for `cloud` or the user's own
    folder for `desktop` (D-4);
  - with a repository, the agents' branch `aura/<task-id>-<short-name>` (D-2).
- It is copied to the task the plan leads to, recomputed for that task's id.

## Not built (stated, not hidden)

- **Delivery is recorded, not acted on.** Nothing yet forces the GitHub tools onto the recorded
  branch or base, and nothing writes the ZIP (report COMP-004, COMP-008).
- **The Engineer still writes file contents through the planner's capped output** (COMP-002), so
  approving a large plan does not yet mean the whole project gets built.
- **Tasks still live in the cache with a TTL** (ADR-043), so an unapproved plan expires with its
  record (COMP-009).
- **No real model has produced a plan in this format.** The tests use the scripted echo provider.
