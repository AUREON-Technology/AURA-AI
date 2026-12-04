# ADR-067: a cloud project with no repository always ends with its ZIP; tasks on a wide window

Status: Proposed (built and tested on the in-memory substrate; nothing is deployed, no CI run has
executed it, and no real model has built a project)

## Problem

Two limits the audit's progress notes still listed after ADR-066:

- **COMP-004: "Nothing forces packaging at the end of a task."** ADR-063 tells the Engineer's
  planner to call `package_workspace` as the last step of a cloud project with no repository. A
  plan that forgot, or a replan that dropped the step, ended `succeeded` with nothing to download.
  The person's deliverable depended on the model remembering.
- **UX-10: the task page had no wide-window list-and-detail layout,** although History has one.
  No project screen had been checked in Arabic at phone width either.

## Decision

### The ZIP is guaranteed (`AIKernel._package_if_missing`)

After execution, the kernel packages once itself when all of these hold:
- the turn belongs to a task (`task_id`) whose delivery mode is `zip`;
- the persona is the Engineer, and `package_workspace` is among the turn's tools;
- the outcome succeeded, holds no call for approval, and ran at least one tool successfully;
- no `package_workspace` call in it succeeded.

The packaging step:
- runs in the same turn and workspace, through the same executor with the turn's capability
  grant and gate, so the tool's own refusals apply (no task id, a paired desktop, the size limits);
- is appended to the turn's plan as `deliver_zip` ("Package the project for download"), so it shows
  in the plan summary, the tools used, and the task's progress;
- if it fails, is recorded as a failed step. The work itself still succeeded, and the task page
  shows the Package step as not done.

Unchanged: chat turns, pull-request and folder deliveries, failed or held turns, turns that ran no
tool (a replan that fell back to just answering built nothing), and plans that packaged themselves
(never packaged twice).

### Tasks on a wide window (UX-10)

- **The layout:** on a wide web window (`masterDetailSplits`, from 840 px of content), the tasks list
  stays beside the open task: `AuraMasterDetail`, with the detail pane holding the task page. Below
  that width, and in the mobile app, a task opens as its own page, as before.
- **The router:** `/engineer-tasks` no longer narrows the list to a reading column, as for History.
- **Arabic:** the list sits on the right with no extra code (a `Row` mirrors).

### An Arabic phone check

Widget tests render each project screen in Arabic at 360 px and scroll it through: the composer
with files and a repository, the plan review, held calls, a delivered PR, a running task and a
retryable failure. Any overflow fails the test. Two overflows were found and fixed:
- a task card's status label beside its date: the label now ellipsizes;
- the plan's Request changes and Reject buttons side by side: their labels now ellipsize.

## Not built (stated, not hidden)

- **The streaming path does not package.** Background tasks run on the non-streaming path, which
  is the only path a task with a `task_id` takes today.
- **No real-model run** has shown a forgotten package step being caught on a deployment.
- **The phone check is a layout test**, run with the test font. It is not a look by eye, and not
  screen-reader output.
