# Engineer Task-to-Delivery — Objective Compliance Audit

**Date:** 2026-11-30 · **Commit audited:** `09dfa2ac` (`main`, merge of PR #333) · **Mode:** read-only audit (no source, config, schema or data changed) · **Evidence:** static tracing across all four apps, plus 320 targeted backend tests actually run.

**Revision 3 (same day):** added §8b, the UI/UX design gaps (UX-01 to UX-10) and a target six-screen flow, and folded both into the roadmap (§10) and the next actions (§12).

**Revision 2 (same day):** the owner answered the seven open business decisions. They are recorded in §10 and applied throughout. The answers added COMP-013, removed the ZIP requirement for desktop runs, and confirmed that draft PRs and per-action confirmations are intended. The verdict is unchanged.

---

## 1. Audit inputs and scope

### Objective (as supplied)

> The users can submit a task/project as a detailed file in any format or a detailed prompt and the Agents analyze it and make a plan to implement it and when the user approved on the plan, the Agents (Engineer Agent) start implement the task/project and when them finish it, give the fully implemented code to the user as a ZIP file if no GitHub repo existed or if existed push the new code/updates a the Agents' Branch and open PR to the main or the requested branch from the user.

### Module / workflow

The end-to-end **Engineer task workflow**: intake → analysis and plan → user approval → Engineer implementation → delivery (ZIP, or branch + PR).

### Roots inspected

| Root | Stack | What was inspected |
|---|---|---|
| `aura_backend/` | Python / FastAPI | `aura_core/api/{v3,agent_tasks,agent_runs,approvals,export,workspaces,engineering_ops}.py`, `api/v2/github_integration.py`, `aura_core/{kernel,planning,execution,agents,tasks,tools,adapters,prompts,push,config}/`, `tests/unit`, `tests/e2e`, `tests/load` |
| `aura_client/` | Flutter | `lib/features/{chat,engineering,knowledge,settings}/`, `lib/core/ai/{online_agents,engineer,vision,knowledge}/`, `lib/desktop/agent/`, `core/routing/router.dart` |
| `aura_hostd/` | Dart daemon | `lib/src/{rpc_client,task_handler,git_init}.dart` |
| `aura_sandbox_broker/`, `aura_admin/` | TS / Next.js | Checked for sandbox execution and for any task-plan or approval UI; neither has a task-plan surface. |
| `docs/` | — | `docs/status/*`, ADR-006/011/013/014/039/040/043/051/059/060, `docs/plans/railway-sandboxes-plan.md` |

### Assumptions and owner decisions

- **A1 (decided, D-6).** "The Agents" means an **analysis agent** that studies the submission, writes the plan and hands off to the **Engineer** once the plan is approved.
- **A2 (decided, D-4).** "Give the code as a ZIP" means a file the user can download from the app. It applies **only to cloud runs with no repo**. A desktop run with no repo leaves the code in the user's own folder, with no ZIP.
- **A3.** "A GitHub repo existed" means the user has linked GitHub and a repository is associated with this task.
- **A4 (decided, D-1).** A **draft** PR is the intended outcome.
- **A5.** "Fully implemented code" means a multi-file project produced in one task, not a single-file edit.
- **A6.** Production means the live Railway target (`aureon-ai.tech`), per `docs/status/`.
- **A7 (decided, D-3).** Execution runs **both in the cloud and on the user's desktop**. The model is chosen by the **task's complexity**: the strongest model for the most complex tasks.
- **A8 (decided, D-5).** Intake must accept **all file types and formats**.
- **A9 (decided, D-7).** Push, commit and PR **each keep their own confirmation**.

### Exclusions and limitations

- No live endpoint was called.
- No Flutter or Dart suite was run: there is no SDK in this container (see §9).
- No real model was exercised.
- The audit covers the code paths above. It does not claim every possible route was inspected.

---

## 2. Executive verdict

## **OBJECTIVE NOT ACHIEVED**

AURA has many of the building blocks:
- an Engineer persona with file, command, git and GitHub tools;
- a backend plan-review gate (plan → hold → approve / revise → run the stored plan);
- confirmation-gated branch, commit and **draft** PR tools;
- per-user GitHub OAuth;
- a run history that records PR URLs.

They do not combine into the workflow the objective describes:

1. **The plan-approval step is unreachable from any client.** Review mode exists only in the backend. The Flutter app never sends `plan_mode`, so the Engineer plans and executes immediately.
2. **The Engineer cannot produce a full multi-file project in one task.**
   - File contents can only come from the planner's JSON, which is capped at 700 output tokens (1,200 on fast providers).
   - A turn is capped at about 12 plan steps.
   - No content-generation step handler exists.
3. **Nothing implements ZIP delivery, or the "repo → PR, else → ZIP" decision.** A no-repo workspace has no delivery path at all.
4. **No Engineer turn runs in production today.** No Claude slot is configured on Railway, Docker is unavailable there, the Railway sandbox is not enabled, and desktop execution is "built, not proven."

**Requirement counts (12 evaluated):**

| Achieved | Partially Achieved | Not Achieved | Contradicted | Unverifiable |
|---|---|---|---|---|
| 0 | 6 | 6 | 0 | 0 |

**Finding counts (13):**

| Severity | Count | Priority | Count |
|---|---|---|---|
| Critical | 2 | P0 | 2 |
| High | 6 | P1 | 6 |
| Medium | 3 | P2 | 3 |
| Low | 1 | P3 | 1 |
| Informational | 1 | — | 1 |

**UI/UX findings (10, §8b), counted separately:**

| Severity | Count |
|---|---|
| High | 4 |
| Medium | 5 |
| Low | 1 |

**Evidence type:** static tracing for every requirement, plus 320 backend unit tests run and passing (§9). Those tests prove the backend gates behave as built. They do not prove the workflow.

---

## 3. Existing feature inventory

Verification key:
- **E2E** — wired client → backend → effect.
- **BE-only** — backend exists, but no client caller.
- **Partial** — wired, but missing a material part.
- **BNP** — built, not proven.
- **Off** — disabled by default or in production.
- **NF** — not found after searching.

### 3.1 Intake

| Feature | Entry point | Client | Backend | Data handling | Verification |
|---|---|---|---|---|---|
| Long text prompt to the Engineer | Chat composer (phone, web, desktop `AgentPanel`) | `features/chat/presentation/widgets/chat_composer.dart:84-112`; `core/ai/online_agents/sse_agent_client.dart:145-176` | `POST /api/v3/chat[/stream]`. `ChatRequest.message` has `max_length=32_000` (`api/v3.py:304-305`) | Becomes the user message | **E2E**. Over 32k characters returns 422; the client has no length warning. |
| Attach a document in chat | `AttachDocumentButton` | `chat_document_upload.dart:41-85`. Extensions: `knowledge_center_page.dart:15`. Upload: `knowledge_center.dart:371-374` | `POST /knowledge/documents/upload` (`api/v3.py:1233-1322`). `UPLOAD_TYPES=("pdf","md","txt","html")` (`api/v3.py:80-90`). 8 MB limit (`config/settings.py:1019`) | Parsed and chunked into the **Knowledge** corpus. The turn retrieves `retrieval_top_k=2` chunks (`settings.py:999`) | **Partial**. Indirect (RAG), and only four formats. |
| Image attachment | `AttachImageButton` | `chat_image_attachments.dart:20-28`; `core/ai/vision/chat_images.dart:31-38` | `ChatRequest.images` (`api/v3.py:296-302, 835-874`) | A vision model describes the image; the description enters as DATA; the image is never stored | **E2E**, but only where vision is configured |
| Engineer task page | `/engineer-tasks` | `engineering/presentation/agent_tasks_page.dart:38-46, 85-88`; `data/agent_task_outbox.dart:234` | `POST /agents/tasks`. `TaskCreateRequest` has `extra="forbid"` and `persona` defaults to `"orchestrator"` (`api/agent_tasks.py:100-127`) | Goal text only; no files | **Partial**. Text only, and it routes to the **orchestrator** because the client sends no persona. |
| Document readers: `parse_document` (PDF/DOCX/PPTX), `inspect_spreadsheet`, `ocr_image`, `transcribe_audio` | Agent tools | — | `tools/media.py:937-984`, registered at `tools/builtin.py:1020-1027`, granted at `agents/registry.py:200-205, 362` | Read only under `AURA_TOOLS_FILES_ROOT`, which is off by default (`container.py:2237-2241`). No upload path writes there | **BE-only / Off** |
| ZIP/TAR archive reader and writer | — | — | `tools/open/archive_extractor.py` (`create_archive` writes a ZIP at `:738`) | Marked `NOT_EXPOSED`: "reads and writes paths on the gateway" (`tools/open/_classification.py:74`) | **Not exposed** to any agent |
| Spec file in the user's local folder | Engineer `read_file` through hostd | — | `aura_hostd/lib/src/task_handler.dart:109, 752-778` | 2 MB limit; UTF-8 text only | **Partial** (text only; desktop only) |
| `POST /voice/task` (speech or text → structured task) | — | No caller found | `api/v3.py:1815-1835` | Suggests an `/agents/tasks` body | **BE-only** |

### 3.2 Analysis, planning and approval

| Feature | Entry point | Client | Backend | State | Verification |
|---|---|---|---|---|---|
| Planner | Every turn | — | `planning/engine.py`. A plan has at most `max_plan_steps=12` steps (`settings.py:1299, 1378`) and the planner gets 700/1,200 output tokens (`engine.py:385-403`) | `Plan` / `PlanStep`: goal plus tool steps, with no files, estimates or milestones (`domain/planning.py:100-193`) | Unit-tested (§9) |
| Plan modes `auto / plan / fast / review` | `ChatRequest.plan_mode` (`api/v3.py:322`) | **Never sent.** `plan_mode` appears nowhere in `aura_client/lib` (grep run) | `planning/modes.py:1-151`; `kernel.py:742-762, 1140-1150` | Off unless `AURA_REASONING_DEFAULT_PLAN_MODE=review` (`settings.py:1370, 1415`) | **BE-only** |
| Hold plan for review | `review` mode | — | `kernel.py:2891-2952` (`_hold_plan_for_review`): one `approval_id` per tool step | Cache record, 1 h TTL (`execution/confirmations.py:72`) | **BE-only**, tested |
| Approve, then run the stored plan | `approval_ids` on `/chat` | `engineer_confirmation_card.dart:154-223`; `chat_repository.dart:511-550` | `kernel.py:2964-2995, 2499-2500` | One-shot claim bound to owner and session | **E2E** for per-call confirmations; reachable for a whole plan only in review mode |
| Revise the plan with feedback | `POST /chat/plan-feedback` (`api/v3.py:1028-1055`) | `chat_repository.dart:635-698` | `planning/feedback.py:102-184` | New ids; old ids become invalid; capped and audited | **E2E**, same caveat |
| Reject | `POST /approvals/{id}/reject` (`api/approvals.py:120-145`) | Cancel is **local only**: `chat_repository.dart:700-703` ("no request is sent") | Ledger (`confirmations.py:406-427`) | Without a reject, the held turn expires after 1 h | **BE-only** |
| Approve a queued task | `POST /agents/tasks/{id}/approve` (`agent_tasks.py:404-457`) | No caller | Re-queues with `approval_ids` | Redis record with TTL, by design not a table (`tasks/store.py:1-14`) | **BE-only** |
| Push notification when approval is needed | — | FCM | `push/notifier.py:59`, called only from `_hold_for_confirmation` (`kernel.py:3049`) | No push for review holds; no "task finished" push | **Partial** |

### 3.3 Implementation

| Feature | Backend / hostd | Runs where | Verification |
|---|---|---|---|
| Engineer persona | `agents/registry.py:334-390`. Has file, command, git, workspace and GitHub tools. `max_plan_iterations=8`, `tool_budget=216`, token budget 400k (`settings.py:1345`), deadline 960 s (`settings.py:1312`) | — | Unit-tested |
| File tools: `write_file` (200 kB), `write_files` (≤100 ops), edit, delete, rename, `run_command` (≤600 s), `git_*` | `tools/coding.py:947-1408, 1649-2069` | `CompositeSandboxRunner` (`container.py:2351-2374`) routes to the desktop (hostd) when one is paired, otherwise to a server runner | Unit- and e2e-tested with in-memory or real local runners |
| Agentic loop: replan, stuck detection, critic, test-failure gate | `execution/agentic_loop.py:18-45, 700-799`; `execution/critic.py:12-21, 420` | — | Unit-tested |
| Content generation for files | `planning/engine.py:489-498`: "No GENERATE handler exists — no caller anywhere passes `handlers`" | — | **NF** — file `content` must fit inside the planner's JSON |
| Docker sandbox | `adapters/docker_sandbox.py:356`; built only when enabled (`container.py:2421-2445`) | Server container | **Off** on Railway (no Docker daemon: `railway-sandboxes-plan.md:15-17`) |
| Railway cloud sandbox | `adapters/railway_sandbox.py:172`; `aura_sandbox_broker/` | Railway Sandboxes | **BNP**; the plan says not to enable it yet |
| Durable workspaces (ADR-013/014) | `tools/workspaces.py:110`; `coding.py:653-754` | Server | **BNP / Off**; no `verify-engineer-workspaces` report exists (`BACKEND_STATUS.md:128`) |
| Desktop execution (hostd) | `aura_hostd/lib/src/rpc_client.dart:264-292`, including `init_git` | User's granted folder | **BNP**: "Desktop Engineer end to end — OPEN" (`DESKTOP_APP_STATUS.md:93`) |
| Live Engineer inference | — | — | **Off**: "No Claude slot is configured on Railway yet … so no Engineer turn runs live" (`BACKEND_STATUS.md:131`) |

### 3.4 Delivery

| Feature | Client | Backend | Verification |
|---|---|---|---|
| GitHub OAuth link | `features/engineering/data/github_integration_repository.dart:38-70`; `github_connection_page.dart:68`; Settings `settings_page.dart:181` | `api/v2/github_integration.py:44-231`; tokens encrypted (`infrastructure/db/github_identity_repo.py:49`) | **E2E**; `test_github_link_integration.py` |
| Repository selection | None: no repo picker or listing | `repo` is a tool parameter the model fills, or the deployment default (`tools/coding.py:2684-2698`) | **Partial** |
| Create branch | Confirmation card (`engineer_confirmation_card.dart:393-397`) | `github_create_branch` (`coding.py:2832-2861`); `git_checkout_branch` (`:1826-1879`) | Wired; the **model** picks the branch name and no agent-branch convention exists |
| Push / commit | Confirmation card | `git_push` (`coding.py:2068-2241`, never forced; the default branch is refused); `github_commit_files` (`coding.py:2921-2991`, one atomic commit, ≤100 files) | Wired; tested |
| Open PR | `_DraftPrSummary` (`engineer_confirmation_card.dart:389-493`) | `github_create_draft_pull_request` (`coding.py:2993-3026`). `base` is a required free-text parameter. **`"draft": True` is hard-coded** (`adapters/github_client.py:288-296`) | Wired; **not automatic**; always a draft |
| PR link shown to the user | `engineer_history_page.dart:278-280, 442-466` (text plus a copy button) | `kernel.py:2110-2135` extracts `pr_url`; `GET /engineering/runs` (`api/v3.py:2941`) | **E2E** (history page only) |
| ZIP of the implemented code | **NF**: no download in `aura_client/lib` | **NF**: no route serves workspace files. The only `attachment` responses are the GDPR/session exports (`api/export.py:168, 298`), which carry no code | **NF** |
| Decision "repo → PR, else → ZIP" | — | **NF**. A no-repo turn falls back to a `(scratch)` workspace (`coding.py:671-678, 739-740`), and `git_push` refuses with "no repository is associated" (`coding.py:2102-2106`) | **NF** |

---

## 4. Architecture and end-to-end workflow map (as built today)

```
                     INTAKE                         PLAN / APPROVAL                    IMPLEMENT                       DELIVER
 Flutter chat ─ text (≤32k) ──► POST /chat[/stream] ─► kernel: plan_mode? ─┬─ (default) plan+execute now ─► agentic loop ─► tool calls
   │  doc (pdf/md/txt/html) ─► /knowledge/...upload ─► Knowledge corpus     │                              (≤12 steps,      ├─ write_file… → runner
   │      └── turn sees top-2 retrieved chunks only                         │                               700-tok planner)│     ├─ hostd (desktop)  [BNP]
   │  image ─► vision → text DATA                                           │                                               │     ├─ docker           [off on Railway]
   │                                                                        └─ review: hold plan (1h cache)                 │     └─ railway sandbox  [BNP]
   │                                                                             ▲  (NO client sends plan_mode)             ├─ github_create_branch   (confirm)
 Flutter /engineer-tasks ─ text ─► POST /agents/tasks ─► persona=orchestrator   │                                           ├─ git_push / commit_files (confirm)
   (no persona, no files)          (Redis, TTL, per-process queue)               └─ approve via approval_ids / feedback ────┘   └─ draft PR (confirm) ─► pr_url ─► History page
                                                                                                                                 ZIP: ✗ nothing          (copy only)
```

What the map shows:

- **Approval is per tool call by default, not per plan.** ADR-006/014 hold side-effecting calls for confirmation. Writes inside the workspace are exempt (`tools/policy.py:203-214`). So in the default flow the Engineer writes files without any approval, and the user is only asked at push, commit or PR time.
- **The run is one turn.** There is no project entity that spans turns, and background delegation is off (`settings.py:1353`).

---

## 5. Objective decomposition

| ID | Requirement (acceptance criterion) | Scope |
|---|---|---|
| OBJ-01 | A user can submit a task as a **detailed prompt**, and the Engineer workflow receives the full text. | Explicit |
| OBJ-02 | A user can submit a task as a **file in any format**, and its full content is available for analysis. | Explicit. "Any format" is ambiguous; assessed as at least common spec formats (PDF, DOCX, MD, TXT, HTML, XLSX/CSV, images, ZIP of materials). |
| OBJ-03 | An **analysis agent** analyses the submission, produces an **implementation plan** for the whole task or project, and hands off to the Engineer after approval (D-6). | Explicit |
| OBJ-04 | The plan is **shown to the user**, and implementation **does not start until the user approves it**. | Explicit |
| OBJ-05 | The user can **reject the plan or ask for changes** before approving. | Reasonably necessary: approval implies non-approval. |
| OBJ-06 | After approval, the **Engineer implements the full task or project**, producing complete code. It runs in the cloud or on the user's desktop, on a model chosen by the task's complexity (D-3). | Explicit |
| OBJ-07 | The work survives the time it takes: it is durable across restarts, its status is visible, and the user is told when it finishes. | Reasonably necessary for project-sized work |
| OBJ-08 | The system **determines whether a GitHub repo exists** for this task and chooses the delivery mode. | Explicit (conditional delivery) |
| OBJ-09 | With **no repo**: a **cloud** run gives the user a **downloadable ZIP**; a **desktop** run leaves the code in the user's own folder (D-4). | Explicit |
| OBJ-10 | With a repo, the code is pushed to **the Agents' branch**, named `aura/<task-id>-<short-name>` (D-2). | Explicit |
| OBJ-11 | A **draft PR** is opened from that branch to `main` or to the **branch the user requested** (D-1). Push, commit and PR each ask for confirmation (D-7). | Explicit |
| OBJ-12 | The user is **handed the result**: a PR link or a ZIP, in the place where they started the task. | Reasonably necessary |

---

## 6. Objective compliance and scenario matrix

| Req / scenario | Expected | Discovered feature(s) | Client evidence | Backend evidence | Data evidence | Test / runtime evidence | Status | Conf. | Gap → finding |
|---|---|---|---|---|---|---|---|---|---|
| OBJ-01 prompt in chat | Full text reaches the Engineer | Chat composer → `/chat/stream` | `sse_agent_client.dart:145-176` | `v3.py:304-305` | User message | Chat tests (not run here) | Partially Achieved | High | Prompts over 32k get a 422 with no client warning. The task page goes to the orchestrator → COMP-007 |
| OBJ-01 prompt on task page | Goes to the Engineer | `/engineer-tasks` | `agent_tasks_page.dart:43` (no persona) | `agent_tasks.py:106` (default `orchestrator`) | Redis task | — | (same) | High | COMP-007 |
| OBJ-02 PDF/MD/TXT/HTML spec | Whole document is available for planning | Knowledge upload | `chat_document_upload.dart:41-85` | `v3.py:80-90, 1233-1322` | Chunks; top-2 retrieved | — | Partially Achieved | High | Only two chunks per turn → COMP-006 |
| OBJ-02 DOCX/PPTX/XLSX/ZIP/audio | Accepted | Parsers exist but are unreachable | — | Upload refuses them (`v3.py:89-90`); `archive_extractor` not exposed | — | — | (same) | High | COMP-006 |
| OBJ-03 project plan | A plan covering files, components and steps for the whole project | Planner, a per-turn tool plan | — | `domain/planning.py:100-193`; ≤12 steps; 700 tokens | Cache only | `test_plan_modes.py` (ran) | Not Achieved | High | COMP-005 |
| OBJ-04 plan shown, then gated | Nothing runs before approval | `review` mode | No `plan_mode` sent; only held tool calls rendered; `IncompletePlanNotice` (`message_bubble.dart:353`) | `kernel.py:2891-2952` | 1 h TTL | `test_review_runs_nothing_and_returns_the_plan_with_approval_ids` (ran, passed) | Not Achieved | High | Built in the backend but unreachable; the default executes at once → COMP-003 |
| OBJ-05 revise | Feedback leads to a new plan | `/chat/plan-feedback` | `chat_repository.dart:635-698` | `feedback.py:102-184` | New ids | `test_plan_feedback_live.py` (ran) | Partially Achieved | High | Only reachable for held calls → COMP-003 |
| OBJ-05 reject | Server discards the plan | `/approvals/{id}/reject` | Local-only cancel (`chat_repository.dart:700-703`) | `approvals.py:120-145` | Ledger | `test_approvals.py` (ran) | (same) | High | COMP-010 |
| OBJ-06 multi-file project | Complete code produced | Engineer, loop, file tools | Desktop panel | `engine.py:385-403, 489-498`; `settings.py:1299` | Workspace | Loop tests (ran); no real-model end-to-end test exists | Not Achieved | High | COMP-002 |
| OBJ-06 in production | Runs live | — | — | `BACKEND_STATUS.md:131`; `container.py:2359-2361` | — | Docs only (no live call made) | (same) | Medium | COMP-001 |
| OBJ-07 durability / notification | Survives restart; user notified on finish | Task queue, run recorder | Tasks page polls | `tasks/store.py:1-14`; `push/notifier.py:59` | Redis TTL | `test_agent_task_gateway.py` (ran) | Not Achieved | Medium | COMP-009 |
| OBJ-08 repo detection | Deterministic choice of delivery mode | None | No repo picker | `coding.py:2684-2698`; scratch fallback `:671-678` | No task↔repo field | — | Not Achieved | High | COMP-004 |
| OBJ-09 no repo | Cloud: downloadable ZIP. Desktop: code stays in the user's folder (D-4) | Desktop file tools write to the granted folder; nothing for cloud | None | No route; `archive_extractor` not exposed | — | — | Not Achieved | High | COMP-004 |
| OBJ-10 agents' branch | Pushed to an agent-owned branch | `github_create_branch`, `git_push`, `github_commit_files` | Confirmation card | `coding.py:1826-2241, 2832-2991` | — | `test_workspace_tools.py`, `test_github_commit_files.py` (ran) | Partially Achieved | High | Model-chosen name, no convention, three separate confirmations → COMP-008 |
| OBJ-11 PR to main or requested branch | PR opened to the user's chosen base | `github_create_draft_pull_request` | `_DraftPrSummary` | `coding.py:2993-3026`; `github_client.py:288-296` | `base` is not stored on the task | `test_create_branch_commit_file_open_draft_pr` (live, opt-in, not run) | Partially Achieved | High | Always a draft; the base is model-filled; not automatic → COMP-008 |
| OBJ-12 handover | PR link or ZIP shown where the task started | `pr_url` on the run record | `engineer_history_page.dart:442-466` | `kernel.py:2110-2135` | `postgres_engineer_runs.py:74-127` | `test_records_a_successful_pr_with_url_extracted` (ran) | Partially Achieved | High | History page only; not clickable; no ZIP → COMP-011, COMP-004 |

### Scenarios considered

| Scenario | Handling found | Outcome |
|---|---|---|
| User approves after more than 1 hour (overnight review) | The hold expires (`confirmations.py:72`) | Plan lost; must start again (COMP-009) |
| Gateway restarts mid-implementation | The task is marked `failed (interrupted)` and not resumed | Work lost unless a durable workspace or desktop holds it (COMP-009) |
| Replanned step differs from the approved plan | The digest mismatch re-holds a side-effecting call (`test_a_replan_cannot_swap_the_approved_call`, ran) | Safe. Workspace-local writes are not re-held, and the user is not told the plan changed. |
| Agent tries to push to `main` | Refused from both the local ref and the forge (`coding.py:2125-2172`) | Correct |
| Spec is a 40-page PDF | Ingested into Knowledge; two chunks per turn | Most of the spec is invisible to planning (COMP-006) |
| No GitHub linked | Scratch workspace; push refused; no ZIP | Code is not delivered (COMP-004) |
| GitHub linked but repo not named in the prompt | Deployment default repo or nothing | Ambiguous target (COMP-004/008) |

---

## 7. Data sufficiency and objective readiness

| Required information | Actual source / derivation | Persisted? | Historically recoverable? | Reliability | Gap and impact |
|---|---|---|---|---|---|
| Task specification (full) | Prompt text; or Knowledge chunks | Chat message (synced); Knowledge chunks | Yes, but as chunks, not as "the spec of task X" | Low for files (top-2 retrieval) | No task↔spec link; COMP-006 |
| Task identity spanning plan → run → delivery | `turn_id` / task id | Task in Redis with TTL; run record in Postgres (`engineer_runs`) | Run record only | Medium | No durable project/task entity; COMP-009 |
| Implementation plan | `Plan` in the confirmation cache | Cache, 1 h | No | Medium | Not durable or reviewable later; COMP-005/009 |
| Approval decision | Confirmation claim and ledger (`confirmations.py:406-427`) | Ledger | Yes, for decisions | High | Fine once reachable |
| Repository for the task | Tool argument / deployment default | No task field | No | Low | Needed for the PR/ZIP decision; COMP-004 |
| Target base branch | Tool argument `base` | No | No | Low | The user's choice is not captured; COMP-008 |
| Agent branch name | Tool argument | In the PR only | Via GitHub | Low | No convention; COMP-008 |
| Implemented files | Workspace (desktop folder / durable workspace / per-turn sandbox) | Only with desktop or durable workspaces | Per-turn sandbox: no | Low in prod | Needed for ZIP and re-delivery; COMP-001/004 |
| Delivery artifact (PR URL / ZIP) | `pr_url` extracted from tool output | `engineer_runs` (Postgres) | Yes, for PRs | High for PRs | No ZIP artifact; COMP-004 |

**Objective readiness: Not ready.** The system can record a PR outcome reliably. It cannot capture, for a given task:
- the full spec;
- a durable plan;
- the repository and target branch;
- the implemented files, independent of a workspace that production does not run.

---

## 8. Detailed findings

### COMP-001 — No working Engineer execution path in production

| | |
|---|---|
| Classification | Objective blocker |
| Severity / priority | Critical / P0 |
| Confidence | Medium (from status docs and code; no live call made) |
| Affects | OBJ-06, OBJ-09–12 |

**Evidence**
- "No Claude slot is configured on Railway yet … so no Engineer turn runs live" (`docs/status/BACKEND_STATUS.md:131`).
- Docker is unavailable on Railway (`docs/plans/railway-sandboxes-plan.md:15-17`).
- The Railway sandbox is BNP and the plan says not to enable it yet (plan lines 8-10).
- Durable workspaces: BUILT, off, no verification report (`BACKEND_STATUS.md:128`).
- Desktop Engineer end to end: OPEN (`DESKTOP_APP_STATUS.md:93`).
- With no runner, `create_task` errors at call time (`container.py:2359-2361`).

**Current behaviour:** an Engineer task in production has no model slot assigned and no execution target.

**Expected:** an approved task is implemented.

**Recommended update** (deployment and proof work, not new code):
1. Configure the Engineer's model slots per `docs/deployment/control-plane.md`: a strong slot for complex tasks and a cheaper one for simple tasks (see COMP-013).
2. D-3 requires **both** targets, so prove each one:
   - **Cloud:** a Railway sandbox or durable workspaces, proven by `deploy/scripts/verify-engineer-workspaces.sh` or the Railway sandbox PR 3 verification.
   - **Desktop:** the M9 real-machine report.

   The routing between them already exists: `CompositeSandboxRunner` sends work to the paired desktop when there is one and to the server runner otherwise (`container.py:2351-2374`).

**Acceptance test:** two committed verification reports, one per target. Each shows a live Engineer turn that writes, tests and (for repo tasks) pushes.

**Decision:** D-3 is answered (both targets).

### COMP-002 — The Engineer cannot generate a multi-file project in one task

| | |
|---|---|
| Classification | Objective blocker |
| Severity / priority | Critical / P0 |
| Confidence | High |
| Affects | OBJ-06 |

**Evidence**
- File contents can only be planner-emitted tool arguments: "No GENERATE handler exists — no caller anywhere passes `handlers`" (`planning/engine.py:489-498`).
- The model's own `tool_calls` are informational only (ADR-006; `agentic_loop.py:12-13`).
- Planner output is `max_output_tokens=700` (1,200 on fast providers) per plan or replan (`engine.py:385-403`).
- `max_plan_steps=12` applies to the whole merged plan (`settings.py:1299`; `engine.py:440, 650, 682`).
- The replanner sees about 800 characters of prior results (`engine.py:173-174, 600-608`).
- 9 passes in 960 s.

**Current behaviour:** all file bodies, plus the step JSON, must fit in roughly 6–11k output tokens across at most about 12 successful steps. Small edits work; a project does not.

**Expected:** complete code for the submitted project.

**Root cause:** the planner-as-author design. Sizing the plan for a 5 tok/s CPU model (CLAUDE.md) caps the only channel through which file content travels.

**Recommended update:** add a bounded, per-file content-generation step: a GENERATE handler, or a tool whose content comes from a dedicated generation call. Keep the plan as an outline (file list plus intent). Size token limits per provider, and make the step cap a per-persona setting for the Engineer.

**Acceptance test:** with a capable provider, a real-model e2e test (opt-in, `tests/load`) builds a ten-file sample project from a spec, and its own test command passes.

**Dependencies:** ADR-006 must be respected: generated content stays DATA, and side effects stay gated. An ADR is needed.

### COMP-003 — The plan-approval gate is not reachable; the Engineer executes immediately

| | |
|---|---|
| Classification | Major gap |
| Severity / priority | High / P1 |
| Confidence | High |
| Affects | OBJ-04, OBJ-05 |

**Evidence**
- `plan_mode` is absent from `aura_client/lib` (grep run; ADR-040 line 208 says so too).
- `TaskCreateRequest` has no `plan_mode` (`agent_tasks.py:100-127`).
- The deployment default is empty (`settings.py:1370, 1415`).
- The client renders only held tool calls, not the plan's steps.
- `IncompletePlanNotice` (`message_bubble.dart:353`) would report pending review steps as "did not complete."

**Current behaviour:** the plan runs immediately. The user is asked only at confirm-gated calls (push, commit, PR, and writes outside the workspace).

**Expected:** a plan is shown, and nothing runs until it is approved.

**Recommended update:**
1. The client sends `plan_mode: "review"` for Engineer project tasks, on chat, and on `/agents/tasks` once that accepts it.
2. Render the whole held plan with Approve, Request changes and Reject.
3. Suppress `IncompletePlanNotice` while a plan is awaiting approval.

The backend side is already built and tested.

**Acceptance test:** a widget/integration test in which an Engineer task returns `awaiting_approval`, shows every step, runs nothing, and runs the stored plan once Approve is tapped.

### COMP-004 — No ZIP delivery, and no "repo → PR, else → ZIP" decision

| | |
|---|---|
| Classification | Major gap |
| Severity / priority | High / P1 |
| Confidence | High |
| Affects | OBJ-08, OBJ-09, OBJ-12 |

**Evidence**
- No ZIP writer is reachable: `archive_extractor` is `NOT_EXPOSED` (`_classification.py:74`).
- No route serves workspace files (only `api/export.py:168, 298`, which are GDPR/session exports).
- No client download exists.
- The scratch fallback (`coding.py:671-678`) leads to `git_push` refusing (`coding.py:2102-2106`).
- The task extractor's `deliverable` field is never acted on (`voice/task_extractor.py:212`).

**Current behaviour:** without a repo, the produced code stays in a workspace the user cannot download, or is discarded with a per-turn sandbox.

**Expected:** a ZIP when no repo exists, and a PR when one does.

**Recommended update** (shaped by D-4):
1. Record the delivery target on the task when it is created: `repo` (or `null`), `base`, and the execution target (cloud or desktop).
2. On completion, run a deterministic delivery step that is not left to the model's choice:

   | Repo? | Target | Delivery |
   |---|---|---|
   | Yes | Cloud or desktop | Branch `aura/<task-id>-<short-name>`, push, commit, then draft PR, each confirmed (COMP-008) |
   | No | **Cloud** | Package the workspace with an archive writer bounded like `create_archive` (symlinks skipped, size and file caps). Store it as an owner-scoped artifact with a TTL. Expose a `GET` download endpoint and a client button. |
   | No | **Desktop** | **No ZIP.** The code already sits in the user's granted folder. Report that folder path as the result. |

**Acceptance tests:**
- A cloud task with no repo ends with a downloadable ZIP whose contents match the workspace.
- A desktop task with no repo ends with the folder path reported and no ZIP produced.
- A repo task ends with a draft PR, and no ZIP is produced.

### COMP-005 — The "plan" is a per-turn tool plan, not a project implementation plan

| | |
|---|---|
| Classification | Major gap |
| Severity / priority | High / P1 |
| Confidence | High |
| Affects | OBJ-03 |

**Evidence**
- A `PlanStep` holds id, kind, description, depends_on, tool, arguments and status (`domain/planning.py:100-117`).
- A plan has at most 24 steps in the schema and 12 by setting.
- There are no file, component, milestone or estimate fields.
- No analysis phase precedes the Engineer: the orchestrator can delegate, but background delegation is off (`settings.py:1353`).

**Current behaviour:** the "plan" is the next batch of tool calls.

**Expected:** an implementation plan for the whole project that the user can judge.

**What already exists for D-6** (analysis agent → Engineer):
- The `orchestrator` persona holds every tool (`allowed_tools=None`, `agents/registry.py:267-270`).
- `delegate_to_agent` lets one persona hand a self-contained sub-task to another (`tools/delegation.py:1, 165-183`).
- Structured handoffs exist: `HandoffRecord` / `HandoffOutcome`, carried on the DATA channel and stored per owner (`agents/handoff.py:1-25`).

What does not exist:
- No **analysis-only** persona.
- Background delegation is off (`settings.py:1353, 1407`).

**Recommended update:**
1. Add an `analyst` persona. It gets read, parse and planning tools only: no side-effecting tools, and a `PERSONAL`/`INTERNAL` risk ceiling. It reads the full spec (COMP-006) and produces the project plan.
2. Make the project plan a reviewable artifact: scope, files and components, milestones, test strategy, assumptions, questions for the user, and a **complexity rating** (feeds COMP-013).
3. Store the plan durably (COMP-009). Treat it as the contract the Engineer's per-turn plans execute against. `success_criteria` / `verify_acceptance_criteria` (`agent_tasks.py:115`; ADR-047) can carry its acceptance criteria.
4. On approval, hand off to `engineer` through the existing `HandoffRecord` path. The plan travels as DATA, so ADR-006 trust rules hold.

**Acceptance tests:**
- Submitting a spec runs the `analyst`, which returns a stored project plan with milestones, acceptance criteria and a complexity rating. No side-effecting tool is available to it.
- Approving creates a handoff whose child turn runs as `engineer`.

### COMP-006 — Spec intake: limited formats, and the spec reaches the agent only as two retrieved chunks

| | |
|---|---|
| Classification | Major gap |
| Severity / priority | High / P1 |
| Confidence | High |
| Affects | OBJ-02 |

**Evidence**
- `UPLOAD_TYPES=("pdf","md","txt","html")` (`v3.py:80-90`).
- DOCX/PPTX/XLSX parsers exist (`knowledge/documents.py:388-424`, `tools/media.py`) but are unreachable for uploads.
- `parse_document` and its siblings need `AURA_TOOLS_FILES_ROOT`, which is off and has no upload path (`container.py:2237-2241`).
- `retrieval_top_k=2` (`settings.py:999`).
- The task page has no attachments, and the API forbids them (`agent_tasks.py:101-103`).

**Recommended update** (D-5: all file types and formats). Add a task-attachment intake that accepts **any file**. It:
- stores the uploaded file against the task;
- routes it through the existing `detect_file_type` classifier (`tools/open_pure.py:1228-1245`) to the matching extractor.

Extractors to wire into the intake:

| File kind | Extractor |
|---|---|
| PDF, with OCR | `extract_pdf_async` |
| DOCX, PPTX | `knowledge/documents.py:388-424` |
| XLSX, CSV, TSV | `inspect_spreadsheet` |
| Images | Vision / `ocr_image` |
| Audio | `transcribe_audio` |
| Text, code, HTML, Markdown, JSON, YAML | As text |
| ZIP / TAR | Bounded, workspace-scoped extraction (expose `archive_extractor` scoped to the task's workspace, not the gateway filesystem), then each member is routed the same way |

**Unparseable binaries** are still accepted and stored. They are copied into the workspace as files the Engineer can use as assets, and the plan says plainly that their content could not be read. "All formats" cannot mean every binary is understood, so the user must be told which files were only stored.

The extracted spec goes into the analysis step as DATA (fenced and quarantined per ADR-006), not through RAG retrieval. Size limits become per-task settings rather than the chat's 8 MB / 32k-character limits.

**Acceptance tests:**
- A 30-page DOCX spec yields a plan that references requirements from its last pages.
- A ZIP holding a PDF, an XLSX and a PNG has all three extracted.
- An unknown binary is stored and reported as unread.

### COMP-007 — The Engineer task page routes to the orchestrator and is text-only

| | |
|---|---|
| Classification | Partial gap (defect) |
| Severity / priority | Medium / P2 |
| Confidence | High |
| Affects | OBJ-01 |

**Evidence:** `agent_tasks_page.dart:43` calls `outbox.enqueue(text)` with no persona. The server defaults to `"orchestrator"` (`agent_tasks.py:106`).

**Recommended update** (D-6): the page should start the **analysis agent** (`analyst`, COMP-005), not the Engineer directly and not the general orchestrator. The Engineer is reached only through the approved-plan handoff. Also add an attach button (COMP-006) and a length counter before the 32k limit.

**Acceptance test:** a client test asserting the POST body contains `"persona":"analyst"` and any attachment ids.

### COMP-008 — Branch and PR delivery is model-driven: no agent branch convention, no user-chosen base, not started at completion

| | |
|---|---|
| Classification | Major gap |
| Severity / priority | High / P1 |
| Confidence | High |
| Affects | OBJ-10, OBJ-11 |

**Evidence**
- The branch name is a tool argument (`coding.py:2832-2861`). No prefix convention was found.
- `base` is a free-text argument (`coding.py:2998`).
- `"draft": True` is hard-coded (`github_client.py:294`).
- Push, commit and PR are three separate confirmed calls, with no completion hook (`execution/critic.py:56-63` only classifies tools).
- There is no repo picker.

**Already matches the decisions:**
- **Draft PR (D-1):** `"draft": True` (`github_client.py:294`) is the intended behaviour. Keep it.
- **Separate confirmation for push, commit and PR (D-7):** this is how ADR-014 behaves today (`tools/policy.py:203-214`). Keep it. Do **not** merge them into one confirmation.

**Recommended update:**
1. Capture `repo` and `base` on the task, with a repo picker over the linked account. `base` defaults to the repo's default branch, or the branch the user requested.
2. Derive the agent branch deterministically as **`aura/<task-id>-<short-name>`** (D-2):
   - `<short-name>` is a slug of the plan title: lowercase, `[a-z0-9-]`, at most about 40 characters.
   - Pass it to `github_create_branch` / `git_checkout_branch` from the task record, not from the model.
   - Refuse any other head branch for a task-scoped push or PR.
3. At completion, the delivery step proposes push, then commit, then PR **in that order, each with its own confirmation card**, pre-filled with the task's branch and `base`. The model does not choose them.
4. Keep the existing refusals: the default branch, refspec injection, and fast-forward-only commits.

**Acceptance test:** a fake-forge test in which a task with `base=develop` raises exactly three confirmations. Once all are approved, it ends with one draft PR whose head is `aura/<task-id>-<short-name>` and base is `develop`. A model-supplied different branch name is refused.

### COMP-009 — Long work is not durable; no completion notification

| | |
|---|---|
| Classification | Partial gap |
| Severity / priority | Medium / P2 |
| Confidence | High |
| Affects | OBJ-07 |

**Evidence**
- Holds have a 1 h TTL (`confirmations.py:72`).
- Tasks live in the cache with a TTL, by design (`tasks/store.py:1-14`).
- The queue is per process.
- Interrupted tasks are not resumed.
- `_hold_plan_for_review` never pushes.
- There is no "finished" push (`push/notifier.py:59` is the only caller path).

**Recommended update:**
- Persist the project plan and its approval state in Postgres (a new Alembic migration).
- Allow approval windows longer than 1 h for plan holds.
- Push when a plan awaits review, and when a task finishes or fails.

**Acceptance tests:**
- An approval made after 2 h still runs.
- A restart leaves the task resumable or clearly failed.
- A push is sent on review-hold and on completion.

### COMP-010 — Client "Reject" never reaches the server

| | |
|---|---|
| Classification | Partial gap |
| Severity / priority | Medium / P2 |
| Confidence | High |
| Affects | OBJ-05 |

**Evidence:** `chat_repository.dart:700-703` says "no request is sent." `POST /approvals/{id}/reject` exists (`approvals.py:120-145`) but has no client caller.

**Recommended update:** call the reject route from Cancel, so the decision is recorded in the ledger.

**Acceptance test:** after Cancel, the server shows the approval as rejected, and a later approve returns 409 (the backend test already exists).

### COMP-011 — PR link only on the History page, copy-only

| | |
|---|---|
| Classification | Risk / improvement |
| Severity / priority | Low / P3 |
| Confidence | High |
| Affects | OBJ-12 |

**Evidence:** `engineer_history_page.dart:442-466`.

**Recommended update:** show the PR link, or the ZIP download, in the task or chat where the work started, and make it open with `launchUrl`.

### COMP-013 — Complexity routing does not cover Engineer work, and it scores one message rather than the task

| | |
|---|---|
| Classification | Major gap (from D-3) |
| Severity / priority | High / P1 |
| Confidence | High |
| Affects | OBJ-06 |

**Evidence**
- Complexity routing (ADR-033) is off by default: `complexity_routing=_bool("LLM_COMPLEXITY_ROUTING", False)` (`settings.py:906, 979`).
- When it is on, it upgrades only **interactive** turns. Its own docstring says: "Engineer turns already ask for `coder`, background work already asks for `general-quality`" (`llm/workload.py:85-99`).
- It scores the **current message** with `assess_complexity(message)` (`llm/complexity.py:121`; `workload.py:100`), not the task or its plan.
- The router has `planner` and `reasoning` pools (`llm/router.py:224`), but nothing maps a task's complexity to a model tier for the Engineer.

**Current behaviour:** every Engineer turn asks for the `coder` pool, whatever the task's size. A two-line fix and a whole new service get the same model.

**Expected (D-3):** the most complex tasks run on the strongest model.

**Recommended update:**
1. The `analyst` rates the task's complexity as part of the project plan (COMP-005). Combine its rating with deterministic signals: file count, number of milestones, languages, spec length, and whether a repo must be understood.
2. Store the rating on the task.
3. Map rating to model tier through a declared table, e.g. `low → coder`, `high → coder-strong / reasoning`, as data in `ProviderCapabilities`, not code branches.
4. Apply the tier to the analyst's and the Engineer's turns as a pool **preference** with failover, as `workload.py` already does.
5. All existing ceilings still apply: hosted and closed-model providers stay behind their sensitivity and opt-in rules (ADR-030/033).
6. Surface the chosen tier on the plan card, so the user sees which model will build it.

**Acceptance test:** with two fake providers in different pools, a task rated high runs its Engineer turns on the strong pool and one rated low on the default. When the strong pool is unavailable, it falls back and records that it did.

### COMP-012 — No end-to-end evidence for the workflow

| | |
|---|---|
| Classification | Evidence gap |
| Severity / priority | Informational / — |
| Confidence | High |
| Affects | All |

**Evidence:** no real-model end-to-end Engineer test was found. There is no `verify-engineer-workspaces` report. No application CI suite has run since `dc87beb` (CLAUDE.md; CB-44).

**Recommended update:** once COMP-001 to COMP-004 land, add an opt-in `tests/load` scenario (spec, then plan, approve, build, then PR on a fake forge, and ZIP with no repo) and a live verification report.

---

## 8b. UI/UX design gaps (added in revision 3)

This section looks at the same workflow from the user's side: can a person find it, understand each stage, act at the right moment, and get the result? Evidence comes from reading the Flutter screens. Nothing was run on a device (no SDK here; see §9).

### What already works well (keep it)

- **Confirmation card** (`features/chat/presentation/widgets/engineer_confirmation_card.dart`):
  - It shows what a call will actually do, not just its name: the PR branch → base, title and body (`_DraftPrSummary` `:470`), the files in a commit with a real diff (`_CommitFilesSummary` `:512-536`), and the command to be run (`_RunCommandSummary` `:589`).
  - It shows risk chips (`:322`), lets the user deselect individual calls, and takes free-text feedback (`:178-197`).
  - Confirm is disabled while a reply is still streaming.
- **Task page reliability** (`features/engineering/presentation/agent_tasks_page.dart`):
  - An offline outbox: a task waits to send, retries, and can be sent again or dismissed (`:131-205`).
  - Status is never shown by colour alone (`:150-152`).
  - `Semantics` labels on every tile, and empty, loading and error states built from design-system components (`AuraEmptyState`, `AuraFailureView`).
- **Engineer History on wide web windows:** a list with a detail pane beside it (`router.dart:279`).

### UI/UX findings

| ID | Gap | Evidence | Severity / priority | Objective step |
|---|---|---|---|---|
| UX-01 | **"Submit a project" is hard to find.** The task page is reachable only through an icon with no label (a tooltip only) in the Engineer History app bar. History itself sits under Settings, the persona picker or the command palette. There is no primary "New project" action. | `engineer_history_page.dart:59-62`; `settings_page.dart:173`; `persona_picker.dart:189`; `command_palette.dart:25` | Medium / P2 | Intake |
| UX-02 | **The task composer is a bare 4-line text field.** It has none of: attachments, a repository or target-branch picker, a cloud/desktop choice, a length counter (the server's limit is 32k), or guidance on what a good spec contains. | `agent_tasks_page.dart:85-95` | High / P1 | Intake |
| UX-03 | **A task can't be opened.** `_TaskTile` is a static card: the goal, a status word and a date. There is no detail view with the plan, progress, result, PR or error detail, and no Approve or Cancel even when the status is `awaiting_approval`. The task list (`/engineer-tasks`), Engineer History (`/engineer-history`) and run search (`/engineer-runs`) are three separate lists with no links between them. | `agent_tasks_page.dart:226-275`; `router.dart:755-760` | High / P1 | Approval, progress, delivery |
| UX-04 | **No screen shows the plan.** The only review surface lists held tool calls one at a time. There is no view of the project plan: scope, milestones, files, acceptance criteria, assumptions and questions, complexity and the model that will build it, and the execution target. `IncompletePlanNotice` treats `pending` as unfinished (settled = `succeeded`/`skipped`, `incomplete_plan_notice.dart:28, 47`), so a plan held for review would be headlined as "N steps did not complete." | `engineer_confirmation_card.dart:154-223`; `message_bubble.dart:353`; `incomplete_plan_notice.dart:28-47` | High / P1 | Plan, approval |
| UX-05 | **No live progress for long work.** `agentTasksProvider` is a one-shot `FutureProvider`. It refreshes only when a task is accepted or the list is pulled down (`agent_tasks_page.dart:68-70, 76-79`), so a running task never updates on screen. There is no milestone or step progress, elapsed time, or "waiting for you" banner. | `agent_task_repository.dart:127-129` | Medium / P2 | Implementation |
| UX-06 | **No result screen.** The PR link is Courier text with a copy button on the History page: it can't be tapped to open, and it isn't shown where the task started (`engineer_history_page.dart:442-466`). There is no ZIP download (cloud, no repo) and no "open folder" (desktop, no repo). | as cited | High / P1 | Delivery |
| UX-07 | **The three delivery confirmations aren't presented as one sequence.** Push, commit and draft PR each stay separately confirmed (D-7), but nothing tells the user they are steps 1, 2 and 3 of delivering one task, which branch (`aura/<task-id>-<short-name>`) and base they target, or what happens if one is declined. | Card renders each call on its own (`_PendingCallSummary` `:381`) | Medium / P2 | Delivery |
| UX-08 | **"Cancel" looks like "Reject" but sends nothing to the server.** The held turn just expires after an hour, and the user isn't told so. Same root cause as COMP-010; the UI fix is to call reject, confirm it, and label it accordingly. | `engineer_confirmation_card.dart:158, 207`; `chat_repository.dart:700-703` | Medium / P2 | Approval |
| UX-09 | **GitHub isn't part of the task flow.** Connecting GitHub is a separate Settings page, and no repository list is offered when a task needs one. A user who wants a PR has to know to connect first, then name the repository in prose. | `github_connection_page.dart:68`; `settings_page.dart:181`; no repo picker found | Medium / P2 | Delivery |
| UX-10 | **Design-system drift.** These screens set raw font sizes and families (`fontSize: 12/11`, `'Courier'` 13) instead of the typography tokens. The task page has no wide-window list-and-detail layout, although History has one. | `agent_tasks_page.dart:158, 262, 270`; `engineer_history_page.dart:449-452`; `core/design_system/typography.dart` | Low / P3 | All |

Not yet checked, so recorded as evidence gaps rather than findings:
- right-to-left (Arabic) layout of these screens;
- screen-reader order on a device;
- text scaling at 200%.

### Target flow (the fix plan for UX-01 to UX-09)

One **Projects** area replaces the three disconnected lists. It is a top-level entry in Engineer, plus a "New project" button on the Engineer home and in the command palette. Every task moves through the same screens:

```
 New project ──► Analysing ──► Plan review ──► Building ──► Delivering ──► Result
 (compose)       (analyst)     (approve)       (engineer)   (3 confirms)   (PR / ZIP / folder)
```

| Screen | Contents (built from `core/design_system` components) | Closes |
|---|---|---|
| **1. New project** | Large spec field with a character counter. Attachment tray accepting any file, with per-file status: *read*, *stored but unread* or *too large* (COMP-006). Delivery section: "Use a GitHub repository" toggle → repo picker from the linked account, with an inline Connect GitHub prompt when not linked → base-branch picker (default branch preselected). Where it runs: Cloud or This computer, enabled only when the desktop daemon is paired. Short guidance on what a good spec includes. | UX-01, UX-02, UX-09, COMP-007 |
| **2. Analysing** | Progress state while the `analyst` reads the files. Shows which attachments were read. Questions from the analyst appear as answerable prompts, not buried in chat. | COMP-005 |
| **3. Plan review** | Full plan: summary, milestones with files and components, acceptance criteria, assumptions, open questions. A **complexity badge** with the model tier and execution target. Planned branch `aura/<task-id>-<short-name>` → base. Actions: **Approve**, **Request changes** (feedback field, revision count shown), **Reject** (confirm dialog; sent to the server). No incomplete-plan warning while awaiting approval. | UX-04, UX-08, COMP-003, COMP-010, COMP-013 |
| **4. Building** | Milestone progress with live step status, elapsed time and a stop button (ADR-051/059 already exist server-side). When a confirmation is needed, a sticky "Waiting for you" banner jumps to it, and a push notification is sent (COMP-009). The screen refreshes automatically while open. | UX-05 |
| **5. Delivering** | A three-step stepper: **1 Push → 2 Commit → 3 Draft PR**. Each step reuses the existing confirmation card (diff, files, PR body) and is confirmed on its own (D-7). Declining one step explains what was kept and lets the user resume later. | UX-07 |
| **6. Result** | Repo: an **Open pull request** button (`launchUrl`) plus copy, with branch and base shown. Cloud with no repo: a **Download ZIP** button with size and an expiry note. Desktop with no repo: **Open folder** plus the path. The same result is shown inline in the chat or task that started it. | UX-06, COMP-004, COMP-011 |

**Applies to every screen:**
- typography and spacing tokens only (UX-10);
- the list-and-detail layout on wide windows;
- status shown with icon plus text, never colour alone;
- `Semantics` and live-region announcements for status changes;
- right-to-left layouts checked;
- every string in `l10n`.

**Acceptance tests for this section:**
- Widget tests for each of the six screens: empty, loading, error and populated states.
- A test that a plan awaiting review shows no incomplete-plan notice.
- A test that Reject calls `POST /approvals/{id}/reject`.
- A test that the result screen shows the right action for each of the three delivery cases.
- A golden test in a right-to-left locale.
- On a device: a screen-reader walk-through of the six screens, recorded in `docs/reports/`.

## 9. Validation and verification evidence

### Executed

| Command | Working dir | Result | What it proves |
|---|---|---|---|
| `python -m pip install --require-hashes --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.lock` and `... -r requirements-dev.lock` (Python 3.11.18 venv in the session scratchpad, not the repo) | `aura_backend/` | exit 0 | The sanctioned locked environment (CLAUDE.md) was used |
| `python -m pytest -p no:cacheprovider tests/unit/test_plan_modes.py tests/unit/test_plan_feedback_live.py tests/unit/test_confirmation_binding.py tests/unit/test_approvals.py tests/unit/test_agent_task_gateway.py tests/unit/test_github_commit_files.py tests/unit/test_engineer_runs.py tests/unit/test_engineer_tools.py tests/unit/test_workspace_tools.py tests/unit/test_agentic_loop.py tests/unit/test_loop_critic.py` | `aura_backend/` | **320 passed in 30.15 s**, exit 0 | See below |

**What the passing tests prove** (backend, in-memory substrate):
- the review-mode hold runs nothing;
- approval runs the stored plan once and is single-use, bound to owner and session;
- feedback replans and invalidates the old ids;
- reject discards the held turn;
- task approval is allowed only from `awaiting_approval`;
- `github_commit_files` is atomic and fast-forward only;
- push refuses the default branch;
- PR URLs are extracted into run records;
- the loop and critic behave as specified.

**What they do not prove:** any client behaviour, any real model, any production execution target, or the workflow end to end.

### Static checks run (grep)

- `plan_mode|planMode` in `aura_client/lib`: **no matches**.
- `ZipFile(...'w')|make_archive|application/zip` across backend non-test code: the only writer is `archive_extractor.py:738`, which is not exposed.
- Draft flag read at `github_client.py:294`.
- Planner caps read at `planning/engine.py:385-403` and `settings.py:1299, 1378`.

### Not run, and why

- **Flutter and Dart suites** (`chat_confirmation_binding_test.dart`, `chat_plan_feedback_test.dart`, `engineer_confirmation_card_test.dart`, hostd tests): no SDK in this container. They would confirm existing client behaviour, not close any gap above.
- **`tests/load/test_github_live.py`, `test_docker_sandbox_live.py`**: they need live GitHub credentials or a Docker daemon.
- **`deploy/scripts/verify-engineer-workspaces.sh`**: VPS only.
- **No production endpoint was called** (read-only constraint).

---

## 10. Recommended updates and remediation roadmap

### Business decisions (answered by the owner, 2026-11-30)

| ID | Question | Owner's answer | Effect on this audit |
|---|---|---|---|
| D-1 | Draft or ready-for-review PR? | **Draft PR** | Today's hard-coded draft is correct (COMP-008) |
| D-2 | Agents' branch naming? | **`aura/<task-id>-<short-name>`** | Must be derived from the task record and enforced (COMP-008) |
| D-3 | Where the Engineer runs, and on which model? | **Both cloud and desktop.** Route by complexity: the strongest model for the most complex tasks | Both targets need proof (COMP-001). New finding COMP-013 |
| D-4 | ZIP on desktop when there is no repo? | **No.** The code stays in the user's own folder | ZIP only for cloud runs with no repo (COMP-004) |
| D-5 | Which formats must intake cover? | **All types and formats** | Universal intake plus "stored but unread" reporting (COMP-006) |
| D-6 | Separate analysis agent, or the Engineer alone? | **An analysis agent that hands off to the Engineer** | New `analyst` persona on the existing handoff path (COMP-005, COMP-007) |
| D-7 | Confirm push, commit and PR separately after plan approval? | **Yes, each one** | Matches ADR-014 today; keep it (COMP-008) |

### P0 — Critical

| Action | Finding | Components | Acceptance |
|---|---|---|---|
| Give the Engineer a live model slot and one proven execution target | COMP-001 | Railway config; workspaces or hostd; verification script | A committed live verification report |
| Add per-file content generation, and size step and token caps for the Engineer per provider | COMP-002 | `planning/engine.py`, `execution/engine.py`, `agents/registry.py`, settings; ADR | Real-model ten-file project e2e (opt-in) |

### P1 — High

| Action | Finding | Components | Acceptance |
|---|---|---|---|
| Client sends `review`; show the full plan; Approve / Request changes / Reject; `plan_mode` on `/agents/tasks` | COMP-003 | `sse_agent_client.dart`, new plan card, `agent_tasks.py` | Widget test plus the existing backend tests |
| New `analyst` persona; durable project-plan artifact with a complexity rating; handoff to `engineer` on approval | COMP-005 | `agents/registry.py`, prompts, planning, new migration, client view, `agents/handoff.py` | The plan is stored; the analyst holds no side-effecting tools; approval creates the Engineer handoff |
| Universal task-attachment intake (all formats; ZIP members; "stored but unread" reporting); full text into analysis | COMP-006 | new task-attachment route, `detect_file_type`, existing extractors, workspace-scoped archive extraction, client picker | DOCX last-page, mixed-ZIP and unknown-binary tests |
| Task-level `repo` and `base`; enforced `aura/<task-id>-<short-name>` branch; completion delivery as three confirmed steps; repo picker | COMP-008 | `agent_tasks.py`, kernel completion hook, `coding.py`, client | Fake-forge test: three confirmations, one draft PR |
| ZIP for cloud runs with no repo; folder path for desktop runs with no repo; repo leads to PR | COMP-004 | new route, archive writer, client | Three-case delivery test |
| Task-level complexity rating mapped to a model tier for the analyst and the Engineer | COMP-013 | `llm/workload.py`, `ProviderCapabilities`, task record, plan card | Two-pool routing test with fallback |
| **UI:** New project composer (attachments, repo and base picker, cloud/desktop choice, counter) | UX-02, UX-09 | `features/engineering/presentation/` (new), `github_integration_repository.dart` | Widget tests; POST body carries persona, attachments, `repo`, `base`, target |
| **UI:** Task detail with plan review (milestones, criteria, complexity badge, branch → base; Approve / Request changes / Reject); incomplete-plan notice suppressed while awaiting approval | UX-03, UX-04 | new plan review screen, `incomplete_plan_notice.dart`, `agent_task_repository.dart` | Plan review widget test; no notice while awaiting approval |
| **UI:** Result screen: Open PR / Download ZIP / Open folder, also inline where the task started | UX-06 | new result screen, `engineer_history_page.dart` | Three-case result widget test |

### P2 — Medium

| Action | Finding | Acceptance |
|---|---|---|
| Start the `analyst` from the task page, with attachments and a prompt length counter | COMP-007 | Client body test |
| Postgres persistence for plan and task state; longer review window; push on review and on completion | COMP-009 | 2 h approval test; push test |
| Wire Cancel to `POST /approvals/{id}/reject` | COMP-010, UX-08 | Ledger shows rejected |
| **UI:** one Projects area with a "New project" button on the Engineer home and in the command palette | UX-01 | Navigation test |
| **UI:** Building screen with live milestone progress, auto-refresh while open, a "Waiting for you" banner and Stop | UX-05 | Status updates without pull-to-refresh |
| **UI:** Delivery stepper (1 Push → 2 Commit → 3 Draft PR), each step confirmed on its own | UX-07 | Stepper widget test; declining a step explains the state |
| **UI:** GitHub connect and repo picker inside the composer | UX-09 | Not-linked state shows inline Connect |

### P3 — Low

| Action | Finding | Acceptance |
|---|---|---|
| Show a clickable PR link or ZIP download inline where the task started | COMP-011 | Widget test |
| **UI:** replace raw font sizes and families with typography tokens; list-and-detail layout for the task list on wide windows; right-to-left and screen-reader check | UX-10 | Golden test in a right-to-left locale; device walk-through report |

---

## 11. Acceptance checklist

| # | Criterion | Result | Evidence |
|---|---|---|---|
| 1 | A detailed prompt reaches the Engineer intact | NOT PROVEN | Chat works up to 32k; the task page goes to the orchestrator (COMP-007) |
| 2 | A file in common spec formats is accepted | FAIL | Only PDF/MD/TXT/HTML (`v3.py:80-90`) |
| 3 | The whole spec is available to the analysis | FAIL | Top-2 RAG chunks (COMP-006) |
| 4 | A project-level implementation plan is produced | FAIL | Per-turn tool plan, ≤12 steps (COMP-005) |
| 5 | The plan is shown to the user | FAIL | Only held tool calls are rendered (COMP-003) |
| 6 | Nothing is implemented before approval | FAIL | The default flow executes immediately; review mode is never requested (COMP-003) |
| 7 | The user can request plan changes | NOT PROVEN | Wired for held calls only (COMP-003) |
| 8 | The user can reject the plan (recorded server-side) | FAIL | Local-only cancel (COMP-010) |
| 9 | After approval, the stored plan runs | NOT PROVEN | Backend tested (`test_approving_runs_the_stored_plan_once_and_never_replans`, passed); unreachable from the client |
| 10 | The Engineer implements a complete multi-file project | FAIL | Caps and no content generation (COMP-002) |
| 11 | This works in production | FAIL | No Engineer slot and no execution target (COMP-001) |
| 12 | Repo existence decides the delivery mode | FAIL | Not implemented (COMP-004) |
| 13 | No repo → ZIP download (cloud) / code left in the user's folder (desktop) | FAIL | No ZIP; no decision step (COMP-004). Desktop writes do land in the folder, but the run is not proven (COMP-001) |
| 14 | Repo → push to `aura/<task-id>-<short-name>` | NOT PROVEN | Tools exist and are tested; the branch is model-named, with no convention (COMP-008) |
| 15 | Draft PR opened to `main` or the user's branch, with push, commit and PR each confirmed | NOT PROVEN | Draft and per-action confirmation already match D-1/D-7; base not captured; not automatic (COMP-008) |
| 16 | The user receives the PR link, ZIP or folder path | NOT PROVEN | PR URL on the History page only; no ZIP (COMP-011, COMP-004) |
| 17 | The most complex tasks run on the strongest model | FAIL | Complexity routing excludes Engineer turns and scores single messages (COMP-013) |

**PASS 0 · FAIL 12 · NOT PROVEN 5**

---

## 12. Conclusion and next five actions

**What prevents compliance.** AURA can already do these things on the backend, behind tests:
- hold a plan for approval;
- edit files in a workspace;
- push to a non-default branch;
- open a draft PR, and record its link.

It cannot yet do these, as a product:
- **take a full spec;**
- **produce a reviewable project plan that a client actually gates on;**
- **generate a whole project;**
- **run live;**
- **deliver it by a deterministic rule, as a ZIP or as a PR to the user's branch.**

The largest risks are COMP-001 (nothing runs live) and COMP-002 (the architecture cannot author a project-sized change). Wiring the UI alone would not achieve the objective.

**Next five actions** (D-1 to D-7 are answered; see §10)

1. **COMP-002 + COMP-013:** write an ADR for, and build, a bounded per-file content-generation step. Size its caps by model tier, and route Engineer work by a task-level complexity rating. Prove it with an opt-in real-model ten-file e2e on the strong tier.
2. **COMP-001:** configure strong and default Engineer model slots, and prove **both** execution targets (cloud and desktop) with committed verification reports.
3. **COMP-005 + COMP-006 + COMP-007:** the `analyst` persona, universal task-attachment intake, and a durable project plan with a complexity rating, started from the task page.
4. **COMP-003 + COMP-009 + COMP-010:**
   - `plan_mode: review` from the client;
   - a full plan card with Approve / Request changes / Reject, with Reject sent to the server;
   - a handoff to `engineer` on approval;
   - a push notification when review is needed.
5. **COMP-004 + COMP-008:**
   - task-level `repo` and `base`;
   - an enforced `aura/<task-id>-<short-name>` branch;
   - push, commit and draft PR, each confirmed;
   - a ZIP only for cloud runs with no repo, and the folder path for desktop runs with no repo.

### Phase 1 progress (2026-11-30, branch `anas/pensive-edison-9kb8we`)

Plan: `docs/superpowers/plans/2026-11-30-engineer-projects-phase1.md`. Decision record: `docs/architecture/061-project-tasks-analyst-handoff.md`.

**Status:** tested locally; not CI-run, not deployed, no migration. "Built and tested" is not "proven": no real model has written a plan.

| Finding | Phase 1 result |
|---|---|
| COMP-005 | **Partly closed.** There is now an `analyst` persona (read-only, with fixed plan sections), and its task ends in `plan_ready`. Still open: a durable project-plan entity (tasks stay in the cache). |
| COMP-003 | **Partly closed** for project tasks. Nothing runs until the person approves the analyst's plan, and approval hands the plan to the Engineer as DATA. Still open: the chat path (`plan_mode: review` from the client). |
| COMP-007 | **Closed.** The task page submits to the `analyst`. Its attach button belongs to COMP-006. |
| COMP-008 | **Partly closed.** Tasks record `delivery` and the agent branch `aura/<task-id>-<short-name>`; PRs stay draft. Still open: forcing the GitHub tools onto that branch and base, a repo picker, and the delivery step at completion. |
| COMP-010 / UX-08 | **Closed.** Cancel now rejects on the server. |
| UX-03 | **Partly closed.** Tasks open a detail page with links both ways, and it refreshes while open. Still open: the merged Projects list. |
| UX-04 | **Partly closed.** The plan screen has Approve / Request changes / Reject, and no false "incomplete" warning appears while calls await approval. Still open: the complexity badge (COMP-013). |
| Bug found in passing | A task's stored request dropped `plan_mode`. Fixed in `4c2dab60`. |

### Phase 2 progress (2026-11-30, same branch)

Plan: `docs/superpowers/plans/2026-11-30-engineer-projects-phase2.md`. Decision record: `docs/architecture/062-engineer-file-authoring-and-complexity-routing.md`.

**Status:** tested locally; not CI-run, not deployed, no migration. **No real model has authored a project.**

**COMP-002 — Built, not proven.** The Engineer now writes each file in its own model call (a `generate` step followed by a `write_file` step).
- Each call is capped at 700 tokens, or up to 4,096 on a fast provider.
- The Engineer's plan can hold 48 steps in total, up from 12.
- An empty answer fails the step and nothing is written.
- The test plan writes a module and a unit test, then really runs the test.

Still open:
- No real-model end-to-end test exists yet.
- A 24-file project can hit the per-turn limit of 32 model calls.
- The self-hosted CPU tier stays too slow for project-sized builds.

**COMP-013 — Built, not proven.** The analyst's complexity rating travels to the Engineer task. A `high` rating makes the Engineer prefer the `reasoning` pool, falling back if it isn't available. The plan screen shows the complexity and the model tier it implies.

Still open: no strong-model slot is configured live (COMP-001).

**Bugs found in passing:**
- A replan with the step budget used up raised an error instead of stopping cleanly. Fixed in `b3c512df`.
- Three full-suite failures from Phase 1 work. Fixed in `23543d9b`:
  - the plan routes had no IDOR test;
  - the API reachability matrix was stale;
  - a race in a test.

**Not started:** COMP-001, COMP-004, COMP-006, COMP-009, UX-01, UX-02, UX-05, UX-06, UX-07, UX-09, UX-10.

### Phase 3 progress (2026-12-01, same branch)

Plan: `docs/superpowers/plans/2026-11-30-engineer-projects-phase3.md`. Decision record: `docs/architecture/063-task-delivery.md`.

**Status:** tested locally; not CI-run, not deployed, no migration. **No real pull request has been opened by a task.**

**COMP-008 — Built, not proven.** A task's GitHub writes now go only where the task says:
- They accept only the recorded repository, the branch `aura/<task-id>-<short-name>`, and the chosen base for the PR.
- When the model leaves out the repository, the task's repository is used, never the deployment default.
- A task with no repository cannot write to GitHub at all.
- Refusals name the expected value, so the loop can correct itself.
- The planner gets a delivery paragraph written by the server.

Still open: no live PR yet.

**COMP-004 — Built, not proven.**
- **The ZIP is built.** `package_workspace` produces a ZIP of the workspace's text files (limits 500 files, 20 MB of source, 10 MB zipped). Skipped files are listed. The ZIP is kept 7 days.
- **Downloading.** `GET /agents/tasks/{id}/artifact` serves it to its owner only.
- **Desktop is refused.** On a desktop run the code is already in the person's folder (D-4).

Still open:
- Nothing forces packaging at the end of a task.
- The ZIP lives in the cache, not a blob store.

**UX-06, UX-07, COMP-011 — Built (UI tested with a mock gateway).** The task page shows:
- each held call with its own **Approve** (D-7) and **Stop task**;
- the delivery steps (Push → Draft PR, or Package), each Done / Waiting for you / Not yet;
- the result: **Open pull request** and copy, **Download ZIP**, or "in your folder".

**Found in passing:** `POST /agents/tasks/{id}/approve` and `/cancel` had no client caller. A background Engineer task that stopped on a held push or PR could never continue. Both are now called by the app.

**Not started:** COMP-001, COMP-006, COMP-009, UX-01, UX-02, UX-05, UX-09, UX-10.

### Phase 4 progress (2026-12-01, same branch)

Plan: `docs/superpowers/plans/2026-12-01-engineer-projects-phase4.md`. Decision record: `docs/architecture/064-project-intake.md`.

**Status:** tested locally; not CI-run, not deployed, no migration.

**COMP-006 — Built, not proven.** Files of any type can be attached to a project.
- **Read in full:** PDF, Word, PowerPoint, Excel and any text.
- **ZIP:** opened one level deep, within limits.
- **Images, audio and other binaries:** accepted and named as "attached, not readable", never guessed or silently dropped.
- **The analyst receives each attachment's whole text**, in order, as fenced DATA, up to about 120k characters. Beyond that, the person is told which files to drop. This replaces the two retrieved chunks.
- **Attachments travel to the Engineer** when the plan is approved.

Still open:
- no OCR for images or transcription for audio during intake;
- the raw bytes of unreadable files are not kept for the workspace.

**UX-01, UX-02, UX-09 — Built (UI tested with mocks).**
- **New project screen:** spec with counter; attachments with a status each; Cloud or This computer; a GitHub repository picker from the linked account (Connect GitHub inline when none is linked); a validated base branch.
- **Entry points:** a labelled New project action on the Engineer page, the tasks page and the command palette.

Still open: "This computer" is not checked against an actual desktop pairing.

**Found in passing:**
- Context chunks lost whitespace at their seams.
- A file name with parentheses, or in Arabic, would have been refused as a context label.
- Both fixed (ADR-064).

**Not started:** COMP-001 (owner's Railway configuration and a live proof run), COMP-009 (durable tasks, notifications), UX-05 (live progress), UX-10 (design-system drift).

### Phase 5 progress (2026-12-01, same branch)

Plan: `docs/superpowers/plans/2026-12-01-engineer-projects-phase5.md`. Decision record: `docs/architecture/065-task-reliability-and-notifications.md`.

**Status:** tested locally; not CI-run, not deployed, no migration.

**COMP-009 — Partly closed.**
- **Approval window:** a background task's held push, commit or PR now waits 24 h, not the chat turn's hour. Approving the next morning works.
- **Retry:** a task interrupted by a restart, or by a busy provider, can be retried as the same task, keeping its delivery, plan link and attachments.
- **Notifications:** "Plan ready" and "Project finished / stopped" reach the inbox and push, with generic wording, and open the task.

Still open:
- tasks still live in the cache (ADR-043), not Postgres;
- no real push has been delivered.

**UX-05 — Partly closed.**
- The task page shows the place in line or the elapsed time, says it can be left, and refreshes while waiting for approval.

Still open: step-by-step progress of a background task. It needs the task runner on the streaming path.

**UX-10 — Partly closed.** The engineering pages use the typography tokens. The wide-window list-and-detail view for tasks, and a right-to-left visual check, are not done.

**Still open overall:** COMP-001. It needs the owner's Railway configuration (Engineer model slots and a sandbox) and live proof runs; it cannot be closed from code alone.

### Phase 6 progress (2026-12-01, same branch)

Plan: `docs/superpowers/plans/2026-12-01-engineer-projects-phase6.md`. Decision record: `docs/architecture/066-task-progress-allowance-ocr-and-pairing.md`.

**Status:** tested locally; not CI-run, not deployed, no migration.

**UX-05 — Closed in code.** A background task now reports its steps: the queue keeps `progress {done, total, current}` on the task (every 10 s and at the end), and the task page shows "Step 3 of 7: …". Chat and streaming turns are unchanged.

**ADR-062's 24-file limit — Closed in code.** An Engineer turn may make up to 72 model calls (`AURA_ENGINEER_MAX_ENGINE_GENERATIONS`), enough for 9 planning calls and 48 authored files. Other personas keep the deployment's cap. No real-model run has shown a large project finishing inside the timeouts.

**ADR-064's image limit — Closed in code.** An uploaded image is read through the container's OCR engine. *Corrected in Phase 8:* this said no production OCR adapter ships, which was wrong. The Tesseract adapter exists and the backend image installs it (`tesseract-ocr`, `tesseract-ocr-ara`), so this works wherever that image runs, once deployed.

**ADR-064's desktop limit — Closed.** The composer reads `/runtime/status` and disables "This computer", with the reason, when no computer is connected. When the status is unknown nothing is blocked.

**Evidence:** Flutter 3.44.6: `flutter analyze` clean, `flutter test` 1,602 passed, 4 skipped. Legacy `unittest`: 148 tests OK, 39 skipped. Backend `pytest`: 1 failure, `test_unexecuted_plan_steps.py::…test_the_kernel_passes_notes_as_scratchpad_not_tool_results`. That test reads the kernel's source text, and the kernel file was edited while the run was in progress. It passes on its own on the same code, and the Phase 7 run below, made from a separate checkout that nothing changed during the run, passed it. (The run's totals line was not printed.)

**Still open overall:** COMP-001 (the owner's Railway configuration and live proof runs); tasks in the cache rather than Postgres (ADR-043); no real push delivered; the wide-window list-and-detail view and a right-to-left visual check (UX-10).

### Phase 7 progress (2026-12-01, same branch)

Plan: `docs/superpowers/plans/2026-12-01-engineer-projects-phase7.md`. Decision record: `docs/architecture/067-zip-delivery-guarantee-and-wide-tasks.md`.

**Status:** tested locally; not CI-run, not deployed, no migration.

**COMP-004 — "Nothing forces packaging" closed in code.** A cloud project with no repository that finishes without packaging is packaged once by the kernel, in the same turn and workspace, through the same executor. It is never packaged twice, and never when the turn failed, is waiting for approval, or ran nothing. Still open: the ZIP lives in the cache, not a blob store.

**UX-10 — Closed in code.**
- On a wide web window the tasks list stays beside the open task, as History does.
- Every project screen was checked in Arabic at 360 px. Two overflows were found and fixed: a task card's status label, and the plan's Request changes / Reject buttons.

Not done: a look by eye on a device, and screen-reader output.

**Evidence:** Backend `pytest` (from a separate checkout at `b5459e32`): 12,781 passed, 232 skipped, 3 xfailed, 1 failed. The failure is `test_knowledge_upload_endpoint.py::TestUploadScannedPdf`, an existing test that runs only where Tesseract is installed. Tesseract was installed here for Phase 8, so this was its first run here. It fails because, with the deployment's `ara+eng`, Tesseract misreads small English text as Arabic. It is unrelated to this branch and has been suggested as a separate task. Legacy `unittest`: 148 OK, 39 skipped. Flutter: 1,609 passed, 4 skipped.

**Still open overall:** COMP-001 (the owner's Railway configuration and live proof runs); tasks and ZIPs in the cache rather than Postgres or a blob store (ADR-043); no real push delivered.

### Phase 8 progress (2026-12-01, same branch)

Plan: `docs/superpowers/plans/2026-12-01-engineer-projects-phase8.md`. Decision record: `docs/architecture/068-attachment-files-in-the-workspace-and-projects.md`. The owner chose this scope: "Projects list + files" and "OCR engine (Tesseract)".

**Status:** tested locally; not CI-run, not deployed, no migration.

**COMP-006 — "The raw bytes of unreadable files are not kept" partly closed.** Attached files now land in the Engineer's workspace under `attachments/`, before its first step:
- text files under their own names;
- other documents' extracted text as `<name>.txt`;
- an archive's text members under its folder.

A quarantined attachment is not written, and a resumed turn writes nothing. Still open: binary files (images, fonts). The owner did not choose that change for this phase.

**OCR — Corrected.** Earlier phases said no production OCR engine ships. That was wrong: the Tesseract adapter exists and the backend image installs it. A real Tesseract 5.3.4 read an uploaded image's text in a local test.

**UX-03 — Closed in code.**
- A plan, its revisions and its build are one row on the Projects list.
- The Engineer page shows the projects in progress, with See all.

Run search stays its own page: it searches runs, not projects.

**Evidence:** Backend `pytest` (from a separate checkout at `4abe4cdc`): 12,789 passed, 232 skipped, 3 xfailed, 1 failed. The failure is the same existing OCR test as in Phase 7 (`TestUploadScannedPdf`, the `ara+eng` misread), which this branch does not touch. Legacy `unittest`: 148 OK, 39 skipped. Flutter 3.44.6: `flutter analyze` clean, `flutter test` 1,616 passed, 4 skipped.

**Still open overall:** COMP-001 (the owner's Railway configuration and live proof runs); tasks and ZIPs in the cache rather than Postgres or a blob store (ADR-043); no real push delivered; binary attachments in the workspace.

### Phase 9 progress (2026-12-01, same branch)

Plan: `docs/superpowers/plans/2026-12-01-engineer-projects-phase9.md`. Decision record: `docs/architecture/069-ocr-script-mixups.md`. The owner chose this scope: "Fix OCR misreads".

**Status:** tested locally on a real Tesseract 5.3.4 with the Arabic and English packs; not CI-run, not deployed.

**OCR with `ara+eng` — Fixed.** Small English text is no longer read as Arabic: "Invoice total forty two dollars" is read correctly. The engine makes two corrections:
- it reads tiny text again, enlarged;
- it reads a mostly Latin line that holds Arabic-script words again at 3x, and keeps the more confident reading.

Arabic is read as before. On a rendered corpus, word accuracy rose from 0.905 to 0.949, and no size or script got worse. This affects project attachments (ADR-066) and knowledge uploads alike. The existing scanned-PDF knowledge test, which failed on the production image's configuration, now passes.

**Evidence:** Backend `pytest` (from a separate checkout at `76f2bdf8`, Tesseract installed): 12,799 passed, 232 skipped, 3 xfailed, **0 failed**. The OCR test that failed in Phases 7 and 8 now passes. Legacy `unittest`: 148 OK, 39 skipped. The 27 OCR-related test files: 1,251 passed, 20 skipped. No client code changed in this phase.

**Still open overall:** see Phase 10.

### Phase 10 progress (2026-12-01, same branch)

Decision record: `docs/architecture/070-structured-ocr-corrections.md`. This phase finishes Phase 9's remaining no-trade-off item; the larger items still wait for the owner's choice.

**Structured OCR — Fixed.** The `ocr_image` tool's words-with-boxes path now gets Phase 9's corrections too, with every box mapped back to the original image's pixels. On the same corpus its word accuracy rose from 0.905 to 0.949. The plain-text path is unchanged.

**Evidence:** Backend `pytest` (from a separate checkout at `380b0cc6`), run twice. The second run: 12,804 passed, 232 skipped, 3 xfailed, **0 failed**. The first: 1 failed, `test_history_summary_taint.py::TestRun::test_a_summary_of_a_tainted_turn_taints_the_turn_that_reads_it`. In that run the conversation summary was dropped by the prompt-size cap. The test is about conversation summaries, which this phase does not touch. It passed alone five times, in the Phase 9 run, and in the second full run with the same tests in the same order, so it is intermittent. Its cause is not found. Legacy `unittest`: 148 OK, 39 skipped. The OCR-related and architecture tests: 1,629 passed, 20 skipped.

**Still open overall:** COMP-001 (the owner's Railway configuration and live proof runs); tasks and ZIPs in the cache rather than Postgres or a blob store (ADR-043); no real push delivered; binary attachments in the workspace; tiny-font word spacing in OCR; the intermittent `test_history_summary_taint` failure.

**UI/UX track.** Build the six-screen Projects flow in §8b alongside the matching backend action above, not after it. Each backend capability in actions 3–5 is wired to its screen in the same change, to avoid repeating the pattern this audit found (a backend gate with no client caller):

| Action | Screens |
|---|---|
| 3 | New project and Analysing |
| 4 | Plan review and Building |
| 5 | Delivering and Result |
