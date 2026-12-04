# Engineer Projects — Phase 3 Implementation Plan: delivery

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A finished project task is delivered as the owner decided:
- with a repository: a **draft PR** from `aura/<task-id>-<short-name>` into the requested base, with push, commit and PR each confirmed;
- with no repository on a cloud run: a **ZIP** the user downloads;
- with no repository on a desktop run: the user's own folder.

The user sees, and can approve, every step from the task page. This closes COMP-004 and COMP-008, and UX-06, UX-07 and COMP-011, and wires the task-approve route, which had no client caller.

**Architecture:**
- **The turn carries the task.** A task's turn carries its `delivery` intent (`TurnRequest.delivery`, kept in the stored request). The kernel passes `task_id` and `delivery` to tools through `ToolContext.metadata`.
- **The GitHub and git write tools enforce delivery** when a turn has it. The repository, head branch and base must be the recorded ones, so a model cannot deliver elsewhere. A task with no repository cannot write to GitHub at all.
- **The planner is told how to deliver.** The Engineer's planner goal gets one server-written delivery paragraph: push and draft PR, or `package_workspace`, or nothing to deliver.
- **`package_workspace`** (Engineer tool, server workspaces only) builds a ZIP of the workspace's text files on the gateway. It stores the ZIP in the shared cache under the task, with a TTL. `GET /agents/tasks/{id}/artifact` serves it.
- **The task view reports what was delivered.** `GET /agents/tasks/{id}` adds `delivered: {pr_url?, artifact?}`. The PR URL comes from the Engineer run records with the task's correlation id.
- **The client** gets three things on the task page:
  - **Waiting for you:** the held calls, each with what it will do, and **Approve** / **Reject**, through `POST /agents/tasks/{id}/approve`;
  - a **delivery stepper:** Push → Commit → Draft PR, or Package;
  - a **result:** Open pull request, Download ZIP, or the folder.

**Tech Stack:** Python 3.11 / FastAPI / pytest; Flutter (`url_launcher`, `file_picker` `saveFile`).

**Spec:** `audit-reports/engineer-task-to-delivery-objective-compliance-audit.md` (COMP-004, COMP-008, COMP-011, UX-06, UX-07, decisions D-1, D-2, D-4, D-7). See also ADR-061 and ADR-062.

## Global Constraints

- **Every confirmation stays as it is (D-7):** push, commit and the draft PR are each confirmed. The default branch is never pushed to. PRs are always drafts (D-1).
- **Enforcement errors are actionable.** They name the expected value, for example "this task delivers on branch aura/3f2a9c1e-todo-api", so a replan can correct itself.
- **ZIP limits:**
  - at most 500 files and 20 MB of source, 10 MB compressed;
  - `.git/`, `node_modules/`, `__pycache__/`, `.venv/` and `venv/` are excluded;
  - text files only, and a file that is not UTF-8 is listed as skipped, never silently dropped;
  - stored for `AURA_TASK_ARTIFACT_TTL_S`, default 7 days;
  - one artifact per task; the newest package wins.
- **`package_workspace` refuses on a paired desktop.** There the code is already in the user's folder (D-4).
- **Download is owner-scoped.** Another person's task id answers 404, and so does an expired artifact.
- **Client:** all strings in English and Arabic, design-system components, and icon plus text for every status.

## Review Focus

1. **A model that tries to push to a branch other than `aura/<id>-…`, or to open the PR into another base or repository** is refused with the expected name, and nothing is sent. (Task 2: `test_a_delivery_task_cannot_push_or_open_a_pr_elsewhere`.)
2. **A workspace with a binary or non-UTF-8 file** still packages everything else, and the result lists what was skipped. (Task 3: `test_binary_files_are_listed_as_skipped`.)
3. **A workspace over the limits** is refused with the limit named, and no partial ZIP is stored. (Task 3: `test_over_the_limits_nothing_is_stored`.)
4. **Approving one of two held calls on the task page** sends exactly that call's approval id. (Task 5: `approving a held call sends only its approval id`.)
5. **Downloading after the artifact expired** shows "This download has expired" with no crash and no empty file saved. (Task 6: `an expired download says so and saves nothing`.)

---

### Task 1: The turn carries its task's delivery; tools see it

**Files:** `kernel/kernel.py` (`TurnRequest.delivery: Mapping[str, Any] | None = None`; `_tool_context` adds `metadata["task_id"]` and `metadata["delivery"]`), `tasks/runner.py` (round-trip), `api/agent_tasks.py` (`_submit_task` sets `turn.delivery` from the task's delivery dict).

**Test:** `tests/unit/test_task_delivery_flow.py`:
- `test_the_stored_request_round_trips_delivery`
- `test_tools_see_the_task_id_and_delivery`: a recording tool registered on the container, run in a task turn, sees both in `context.metadata`.

### Task 2: Enforcement in the GitHub and git write tools (COMP-008)

**Files:** `tools/coding.py`:
- `_delivery_guard(context, *, tool, repo=None, branch=None, base=None)`, applied in `github_create_branch`, `git_checkout_branch` (only when it creates the branch), `git_push`, `github_commit_files` and `github_create_draft_pull_request`. `base=None` on the PR is refused when the delivery names a base.
- No delivery in the context means no change, so chat turns are untouched.
- A delivery whose `mode != "pull_request"` refuses every GitHub write, with "this task has no repository; it is delivered as a ZIP / in your folder".

**Test:** `tests/unit/test_delivery_enforcement.py`. It drives the tools directly with a `ToolContext` carrying delivery, over `InMemoryGitHubClient` and the in-memory runner:
- `test_a_delivery_task_cannot_push_or_open_a_pr_elsewhere`
- `test_the_recorded_branch_and_base_go_through`
- `test_without_delivery_nothing_changes`
- `test_a_zip_task_cannot_write_to_github`

### Task 3: `package_workspace` and the artifact store (COMP-004)

**Files:**
- Create `aura_core/tasks/artifacts.py`. It provides `TaskArtifactStore(cache, ttl_s)` with:
  - `put(owner, task_id, *, data: bytes, meta: dict)`;
  - `get(owner, task_id) -> tuple[bytes, dict] | None`;
  - `meta(owner, task_id) -> dict | None`.

  Keys are `aura:artifact:v1:<owner digest>:<task id>`, with the meta stored separately.
- Add `build_workspace_zip(files: Sequence[tuple[str, str]]) -> bytes` (pure, deterministic order).
- `tools/coding.py`: add the `package_workspace` tool (engineer capability, workspace_local, not confirmation-gated). It lists files with `find`, reads each through `read_file`, applies the limits, stores the ZIP, and returns a summary with `files=`, `bytes=` and `skipped=`.
- Container: wire the store. Settings: `TASK_ARTIFACT_TTL_S`.

**Test:** `tests/unit/test_workspace_package.py`:
- `test_package_zips_the_workspace_text_files`: the ZIP's members equal what was written.
- `test_excluded_directories_are_left_out`
- `test_binary_files_are_listed_as_skipped`
- `test_over_the_limits_nothing_is_stored`
- `test_it_refuses_on_a_paired_desktop`
- `test_without_a_task_it_explains_and_stores_nothing`

### Task 4: Delivery guidance, the download route, and `delivered` on the task

**Files:**
- `kernel/kernel.py` `_compose_plan`: for an Engineer turn with `delivery`, append the server-written delivery paragraph to the planning goal.
- `api/agent_tasks.py`: add `GET /agents/tasks/{id}/artifact` (owner-scoped; `application/zip`; `Content-Disposition: attachment; filename="<agent_branch or task-short-name>.zip"`). `_view` adds `delivered`.
- IDOR suite: add the route. Reachability matrix: regenerate it.

**Test:**
- `test_task_delivery_flow.py` (extend):
  - `test_the_planner_is_told_how_to_deliver_per_mode`
  - `test_the_artifact_downloads_for_its_owner_only`
  - `test_delivered_reports_the_pr_url_from_the_runs`
- `tests/security/test_idor.py`: Bob gets 404 on the artifact route.

### Task 5: Client — approve held calls from the task page; delivery stepper (UX-07)

**Files:**
- `agent_task_repository.dart`:
  - `AgentTask.pendingCalls` (`List<PendingTaskCall>`: tool, approvalId, headline, args);
  - `AgentTask.toolsUsed`;
  - `delivered`;
  - `approveCalls(id, approvalIds)` against `POST /agents/tasks/{id}/approve`.
- `agent_task_detail_page.dart`:
  - a "Waiting for you" card per held call (headline from `confirmation_summary` when present, else the tool and key arguments) with Approve / Reject. Reject cancels the task, the only refusal a task has.
  - a delivery stepper for `mode == pull_request`: Push → Commit → Draft PR, each *done / waiting for you / to do*, derived from `toolsUsed` and `pendingCalls`; for `zip`: Package.

**Test:** `test/engineering_task_delivery_test.dart`:
- `approving a held call sends only its approval id`
- `the stepper shows push done, PR waiting`
- `reject cancels the task after confirming`

### Task 6: Client — the result (UX-06, COMP-011)

**Files:**
- `agent_task_repository.dart`: `downloadArtifact(id) -> Uint8List` (404 means `ArtifactExpired`).
- Detail page result card:
  - **Open pull request** (`launchUrl`) plus copy;
  - **Download ZIP** (`FilePicker.platform.saveFile(bytes:)`);
  - **Your folder** with the workspace path.

**Test:** in `engineering_task_delivery_test.dart`:
- `a delivered PR opens with launchUrl` (via an injectable launcher)
- `download saves the bytes it got`
- `an expired download says so and saves nothing`

### Task 7: Docs and verification

- ADR-063 (`docs/architecture/063-task-delivery.md`).
- Full backend `pytest`, legacy `unittest`, `flutter analyze` and full `flutter test`, with the counts quoted.
- Status entries in `docs/status/BACKEND_STATUS.md` and `MOBILE_APP_STATUS.md`, covering Phases 1–3.
- Report §12: Phase 3 progress.
- Commit, push, and update PR #334.
