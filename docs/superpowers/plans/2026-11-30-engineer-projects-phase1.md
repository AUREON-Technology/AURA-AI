# Engineer Projects — Phase 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A user submits a project task. An **analyst** writes a project plan. The user approves it, requests changes, or rejects it, and approval hands the work to the **Engineer** with the plan and the delivery intent attached.

**Architecture:** This builds on the existing agent task gateway (ADR-043).
- A task records a delivery intent (`repo`, `base`, `target`) and, when there is a repo, the agent branch `aura/<task-id>-<short-name>`.
- An `analyst` task ends in a new `plan_ready` state instead of `succeeded`.
- Three routes act on that state:
  - **approve** creates an Engineer task with the plan as DATA context;
  - **feedback** creates a revised analyst task;
  - **reject** closes the plan.
- On the client, task rows open a detail page that shows the plan with the three actions. Two chat review defects are fixed alongside.

**Tech Stack:** Python 3.11 / FastAPI / pytest (`aura_backend`); Flutter / Riverpod / go_router (`aura_client`).

**Spec:** `audit-reports/engineer-task-to-delivery-objective-compliance-audit.md`. Phase 1 covers these findings, in whole or in part:
- COMP-003 (partial) and COMP-005 (analyst, plan state);
- COMP-007, COMP-008 (branch naming and delivery intent only), COMP-010;
- UX-03, UX-04 (partial), UX-08.

The owner's decisions D-1 to D-7 are in that report's §10.

**Deferred to later phases:**
- **Later backend work:**
  - COMP-002, per-file content generation (needs an ADR);
  - COMP-001, live slots and proof (owner configuration);
  - COMP-013, complexity routing;
  - COMP-006, universal intake;
  - COMP-004, ZIP delivery;
  - branch enforcement inside the GitHub tools;
  - COMP-009, durability and push.
- **Later UI work:** UX-02 (composer fields), UX-05 (live progress), UX-06/07 (delivery and result screens).

## Global Constraints

- **Agent branch:** `aura/<task-id>-<short-name>` (D-2).
  - `<task-id>` is the first 8 characters of the task id, keeping only `[0-9a-z]`, lowercased.
  - `<short-name>` is a lowercase `[a-z0-9-]` slug of the goal's first line, at most 40 characters, with no leading or trailing `-`, and `task` when the slug is empty.
- **PRs stay draft** (D-1). Nothing in this phase opens one.
- **Confirmations are unchanged** (D-7): push, commit and PR stay separately confirm-gated. Plan approval does not pre-approve any tool call.
- **The analyst** holds no side-effecting tool, and its risk ceiling is `PERSONAL` (D-6).
- **Delivery modes:** a repo gives `pull_request`; no repo with target `cloud` gives `zip`; no repo with target `desktop` gives `folder` (D-4). Phase 1 records the mode; it does not act on it.
- **The plan travels as DATA**, never as SYSTEM: `context` entries, each at most 2,000 characters (`MAX_UNTRUSTED_CHARS`), at most 16 in total (ADR-006).
- **Hexagonal rule:** `aura_core/domain/` imports only the standard library (`tests/architecture`).
- **Client strings** go in both `app_en.arb` and `app_ar.arb`. Use design-system components and tokens; no raw `fontSize`.
- **Tasks stay in the cache** (ADR-043, no table). Durability is COMP-009, not this phase.

## Review Focus

1. **Approve twice, or a retry after a timeout**, must create one Engineer task, not two. Use the same idempotency pattern as `approve_task` (Task 4 test `test_approving_twice_with_one_key_makes_one_engineer_task`).
2. **Approve without Engineer consent** must give 403, and the analyst task must stay `plan_ready`, so the user can consent and try again (Task 4 test `test_approve_without_engineer_consent_is_403_and_the_plan_stays_ready`).
3. **A plan longer than one context entry** must arrive whole, split in order, not truncated silently. Past the 16-entry cap it must give 422 with `plan_too_long` (Task 4 test `test_a_long_plan_is_split_in_order_and_an_overlong_one_is_refused`).
4. **A non-Latin or empty goal** must give a valid branch: an Arabic-only goal gives `aura/<id8>-task` (Task 1 test `test_a_goal_with_no_latin_letters_gets_task`).
5. **The detail page** for a task that is no longer stored (TTL expired) must show "not found" with a back action, not a spinner forever (Task 6 widget test `shows not found for an expired task`).

---

### Task 1: Delivery intent and agent branch name (domain)

**Files:**
- Create: `aura_backend/aura_core/domain/delivery.py`
- Test: `aura_backend/tests/unit/test_task_delivery.py`

**Interfaces:**
- Produces:
  - `agent_branch_name(task_id: str, goal: str) -> str`
  - `@dataclass(frozen=True, slots=True) class Delivery`, with:
    - fields `repo: str | None`, `base: str | None`, `target: str` (one of `"cloud"`, `"desktop"`);
    - property `mode -> str` (`"pull_request" | "zip" | "folder"`);
    - methods `to_dict(task_id, goal) -> dict` (adds `mode`, plus `agent_branch` when `repo` is set) and `@classmethod from_dict(data) -> Delivery`.
  - Constants `REPO_PATTERN`, `BRANCH_PATTERN` (regex strings).

- [ ] **Step 1: Write the failing tests**

```python
def test_branch_from_uuid_and_goal():
    assert agent_branch_name("3F2A9C1E-77aa-4b1c-9d2e-000000000000", "Build a Todo API!\nmore") == "aura/3f2a9c1e-build-a-todo-api"
def test_a_goal_with_no_latin_letters_gets_task():
    assert agent_branch_name("3f2a9c1e-x", "ابنِ لي تطبيق") == "aura/3f2a9c1e-task"
def test_long_goal_is_cut_to_40_without_a_trailing_dash():
    name = agent_branch_name("abcdef12", "a" * 39 + " b" + "c" * 30)
    assert name.split("-", 1)[1] == "a" * 39 and len(name) <= len("aura/abcdef12-") + 40
def test_modes():
    assert Delivery("o/r", "main", "cloud").mode == "pull_request"
    assert Delivery(None, None, "cloud").mode == "zip"
    assert Delivery(None, None, "desktop").mode == "folder"
def test_to_dict_round_trips_and_names_the_branch_only_with_a_repo():
    d = Delivery("o/r", "develop", "desktop").to_dict("abcdef12-9", "Fix login")
    assert d == {"repo": "o/r", "base": "develop", "target": "desktop", "mode": "pull_request", "agent_branch": "aura/abcdef12-fix-login"}
    assert "agent_branch" not in Delivery(None, None, "cloud").to_dict("abcdef12", "x")
    assert Delivery.from_dict(d) == Delivery("o/r", "develop", "desktop")
```

- [ ] **Step 2: Run and confirm they fail.** Command: `pytest tests/unit/test_task_delivery.py -q`. Expected: ImportError.
- [ ] **Step 3: Implement `aura_core/domain/delivery.py`.** Standard library only. `REPO_PATTERN = r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$"`. `BRANCH_PATTERN = r"^(?!-)(?!.*\.\.)[A-Za-z0-9._/-]{1,200}(?<![./])$"`.
- [ ] **Step 4: Run and confirm they pass**, along with `pytest tests/architecture -q`.
- [ ] **Step 5: Commit.**

### Task 2: Task API accepts `plan_mode` and `delivery`; tasks store delivery and handoff links

**Files:**
- Modify: `aura_backend/aura_core/tasks/models.py` (`AgentTask`: add `delivery: Mapping[str, Any] | None = None`, `handoff: Mapping[str, Any] | None = None`; through `to_record` / `from_record`)
- Modify: `aura_backend/aura_core/api/agent_tasks.py` (`TaskCreateRequest` adds `plan_mode: Literal["auto","plan","fast","review"] | None = None` and `delivery: DeliveryRequest | None = None`; forward `plan_mode` into `build_turn`; build `AgentTask(delivery=Delivery(...).to_dict(task.id, goal))`)
- Test: `aura_backend/tests/unit/test_agent_task_projects.py` (new file; reuse the `_app` / `_wait` / `_submit` helper shape from `tests/unit/test_agent_task_gateway.py`)

**Interfaces:**
- Consumes: Task 1 `Delivery`, `REPO_PATTERN`, `BRANCH_PATTERN`.
- Produces:
  - `DeliveryRequest` (pydantic, `extra="forbid"`): `repo: str | None` (pattern `REPO_PATTERN`), `base: str | None` (pattern `BRANCH_PATTERN`), `target: Literal["cloud","desktop"] = "cloud"`.
  - The task JSON gains `"delivery"` and `"handoff"` (both nullable).

- [ ] **Step 1: Failing tests.**
  - `test_delivery_is_stored_with_mode_and_agent_branch`: submit with `delivery={"repo":"acme/app","base":"develop","target":"cloud"}`; the response task has `delivery["agent_branch"] == f"aura/{id[:8]}-{slug}"` and `mode == "pull_request"`.
  - `test_no_delivery_is_null`.
  - `test_bad_repo_or_base_is_422`: cases `"acme"`, `"a/b/c"`, base `"-x"`, base `"a..b"`.
  - `test_plan_mode_is_accepted_and_an_unknown_one_is_422`.
- [ ] **Step 2: Run; confirm they fail with 422 (`extra="forbid"`).**
- [ ] **Step 3: Implement.** `plan_mode` goes into the `build_turn` dict. `delivery` and `plan_mode` both enter the idempotency fingerprint automatically through `model_dump`.
- [ ] **Step 4: Run.** Command: `pytest tests/unit/test_agent_task_projects.py tests/unit/test_agent_task_gateway.py -q`. Expected: all pass.
- [ ] **Step 5: Commit.**

### Task 3: `analyst` persona

**Files:**
- Modify: `aura_backend/aura_core/agents/registry.py` (new `AgentSpec(id="analyst", name="Analyst", prompt_template_id=AGENT_PROMPT_IDS["analyst"], allowed_tools=_READ_TOOLS | _OPEN_PURE_PLANNING_TOOLS | _OPEN_PURE_RESEARCH_TOOLS | _CODE_ANALYSIS_TOOLS, risk_ceiling=ToolSensitivity.PERSONAL, memory_scope="shared")`)
- Modify: `aura_backend/aura_core/prompts/library.py` (template `system.analyst` v1.0.0, built on `_CORE_IDENTITY` with `_ARABIC_REPLY`, `fence_rules`, `capabilities`; `AGENT_PROMPT_IDS["analyst"] = "system.analyst"`)
- Test: `aura_backend/tests/unit/test_analyst_persona.py`; run `tests/unit/test_agents.py` and the prompt-budget tests unchanged

**Interfaces:**
- Produces: persona id `"analyst"`.

The prompt body fixes this output structure (exact headings):
- `## Summary`
- `## Milestones` (numbered; each lists the files and components it touches)
- `## Acceptance criteria`
- `## Assumptions`
- `## Questions`
- `## Complexity` (`low`, `medium` or `high`, plus one reason)

It also states: "Do not write the implementation; the Engineer does that after the user approves."

- [ ] **Step 1: Failing tests.**
  - `test_the_analyst_holds_no_side_effecting_tool`: from `Container(...)`'s real tool registry, every name in the analyst's grant that is registered has `side_effecting is False`.
  - `test_the_analyst_ceiling_is_personal`.
  - `test_the_analyst_prompt_names_the_plan_sections`: render `system.analyst` and assert each of the six headings appears.
- [ ] **Step 2: Run; confirm they fail.**
- [ ] **Step 3: Implement both edits.**
- [ ] **Step 4: Run.** Command: `pytest tests/unit/test_analyst_persona.py tests/unit/test_agents.py tests/unit -q -k "prompt or agent"`. Expected: all pass. If a prompt-budget test names the new template, keep the body short rather than raising the budget.
- [ ] **Step 5: Commit.**

### Task 4: Plan state and the approve / feedback / reject routes

**Files:**
- Modify: `aura_backend/aura_core/tasks/models.py`
  - `TaskStatus` adds `PLAN_READY = "plan_ready"`, `PLAN_APPROVED = "plan_approved"`, `PLAN_REVISED = "plan_revised"` and `PLAN_REJECTED = "plan_rejected"`.
  - The last three join `TERMINAL`; all four join `ALL`.
  - `PLAN_READY` is neither terminal nor `LIVE`.
- Modify: `aura_backend/aura_core/tasks/runner.py`: a turn whose agent is `"analyst"`, with no pending calls, ends `PLAN_READY` instead of `SUCCEEDED`.
- Modify: `aura_backend/aura_core/api/agent_tasks.py`
  - Factor the body of `create_task` after validation into `_submit(request, caller, payload_fields: dict, *, goal: str, persona: str, context: list[dict], delivery: dict | None, handoff: dict | None) -> AgentTask`, and reuse it.
  - Add the three routes below.
- Create: `docs/architecture/061-project-tasks-analyst-handoff.md` (short ADR: why a task-level plan state rather than the per-call review hold; trust (plan as DATA); D-1 to D-7 references).
- Test: `aura_backend/tests/unit/test_agent_task_projects.py` (extend)

**Interfaces:**
- Consumes: Task 2 fields and Task 3 persona.
- Produces (HTTP):
  - `POST /api/v3/agents/tasks/{id}/plan/approve` with body `{client_request_id?}`. Returns 202 `{"task": <engineer task>, "plan_task": <analyst task>}`.
  - `POST /api/v3/agents/tasks/{id}/plan/feedback` with body `{feedback: str (1..4000), client_request_id?}`. Returns 202 `{"task": <new analyst task>, "plan_task": ...}`.
  - `POST /api/v3/agents/tasks/{id}/plan/reject`. Returns 200 `{"task": <analyst task>}`.
  - All three answer 409 `task_not_plan_ready` unless the status is `plan_ready`, and 404 for another person's task.
- Produces (data):
  - The analyst task's `handoff = {"to_task_id": <new id>, "kind": "approved" | "revised"}`.
  - The new task's `handoff = {"from_task_id": <analyst id>, "kind": ...}`.
  - The Engineer task keeps the analyst task's `delivery`, recomputed for the new id.
  - Context entries are `{"id": f"plan-{n}", "source": "approved_plan", "text": chunk}`; feedback adds `{"id": "feedback", "source": "plan_feedback", "text": feedback}`.

- [ ] **Step 1: Failing tests** (echo provider scripted with a plan text):
  - `test_an_analyst_task_ends_plan_ready_with_the_plan_as_its_message`
  - `test_approve_hands_off_to_an_engineer_task_with_the_plan_as_context`: the new task has `persona == "engineer"` and `handoff.from_task_id` set; the original is `plan_approved`; `store.spec(...)["context"]` texts joined equal the plan.
  - `test_feedback_makes_a_revised_analyst_task_carrying_plan_and_feedback`: the original is `plan_revised`.
  - `test_reject_closes_the_plan_and_nothing_runs`
  - `test_only_a_plan_ready_task_accepts_plan_actions`: 409 for a `succeeded` orchestrator task.
  - `test_bob_cannot_act_on_alices_plan`: 404.
  - The Review Focus tests 1–3, as named above.
- [ ] **Step 2: Run; confirm they fail.**
- [ ] **Step 3: Implement.**
  - Approving and revising both claim the idempotency scope `plan:{id}` (same `_claim` / `_replay` helpers as `approve_task`).
  - The status change on the analyst task is saved **after** the new task is queued. A refusal while building the new task (403 consent, 429 quota) leaves the analyst task `plan_ready`.
- [ ] **Step 4: Run.** Command: `pytest tests/unit/test_agent_task_projects.py tests/unit/test_agent_task_gateway.py tests/unit/test_agents.py -q`. Expected: all pass. Then run the full default suite (`pytest -q`) and the legacy `TESTING=True python -m unittest discover -p "test_*.py"`.
- [ ] **Step 5: Commit.**

### Task 5: Client data layer — new fields, statuses, plan actions, analyst submission

**Files:**
- Modify: `aura_client/lib/features/engineering/data/agent_task_repository.dart`
  - `AgentTask` gains `persona`, `delivery` (`Map<String, dynamic>?`), `handoff` (`Map<String, dynamic>?`), and `resultMessage` (`String?`, from `result.message`).
  - New methods: `Future<AgentTask> get(String id)`, `Future<PlanActionResult> approvePlan(String id, {String? clientRequestId})`, `Future<PlanActionResult> sendPlanFeedback(String id, String feedback, {String? clientRequestId})`, `Future<AgentTask> rejectPlan(String id)`.
  - `PlanActionResult { AgentTask task; AgentTask? planTask; }`.
  - New provider: `agentTaskProvider = FutureProvider.autoDispose.family<AgentTask, String>`.
- Modify: `aura_client/lib/features/engineering/presentation/agent_tasks_page.dart`
  - `_send` calls `outbox.enqueue(text, persona: 'analyst')`.
  - `agentTaskStatusLabel` covers the four new statuses.
- Modify: `aura_client/lib/l10n/app_en.arb`, `app_ar.arb` (labels: "Plan ready" / "Plan approved" / "Plan revised" / "Plan rejected" and Arabic equivalents).
- Test: `aura_client/test/engineering/agent_task_repository_plan_test.dart` (use the same fake HTTP client pattern as the existing `agent_task_repository` tests)

- [ ] **Step 1: Failing tests:**
  - `approvePlan posts to /plan/approve and parses both tasks`
  - `sendPlanFeedback sends the feedback text`
  - `rejectPlan posts to /plan/reject`
  - `the tasks page submits with persona analyst`
  - `status labels cover plan states`
- [ ] **Step 2: Run** `flutter test test/engineering/agent_task_repository_plan_test.dart`; confirm they fail.
- [ ] **Step 3: Implement**; regenerate l10n (`flutter gen-l10n` if not automatic).
- [ ] **Step 4: Run** `flutter analyze` (clean) and the test file (pass).
- [ ] **Step 5: Commit.**

### Task 6: Task detail page with plan review (UX-03, UX-04)

**Files:**
- Create: `aura_client/lib/features/engineering/presentation/agent_task_detail_page.dart`
- Modify: `aura_client/lib/core/routing/router.dart` (child route `/engineer-tasks/:id`)
- Modify: `agent_tasks_page.dart` (`_TaskTile` taps open the route)
- Modify: both `.arb` files
- Test: `aura_client/test/engineering/agent_task_detail_page_test.dart`

**Interfaces:** consumes Task 5's provider and methods.

**Page contents:**
- The goal, a status chip (icon plus text), and the delivery summary: repo → base and agent branch, or "ZIP" / "Your folder".
- The plan from `resultMessage`, rendered with the app's existing Markdown widget (the one `message_bubble.dart` uses).
- When the status is `plan_ready`: **Approve plan** (`AuraButton` primary), **Request changes** (expands an `AuraTextField`, 4,000-character counter, Send), **Reject** (confirm dialog, then `rejectPlan`).
- After an action, a snackbar and navigation to the new task when the action produced one.
- When there is `handoff.to_task_id` or `from_task_id`, a link row to that task.
- While the status is in `queued`, `running` or `awaiting_approval`, the page refreshes every 5 seconds (timer cancelled on dispose).
- A 404 shows `AuraEmptyState` "This task is no longer stored" with a back button.
- Every string is in l10n. Every status has `Semantics`.

- [ ] **Step 1: Failing widget tests:**
  - `shows the plan and three actions for plan_ready`
  - `approve calls approvePlan and opens the engineer task`
  - `request changes needs text and sends it`
  - `reject asks to confirm before rejecting`
  - `no actions when the plan is approved, and a link to the engineer task`
  - `shows not found for an expired task`
- [ ] **Step 2: Run; confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `flutter analyze` and `flutter test test/engineering/`; confirm pass.
- [ ] **Step 5: Commit.**

### Task 7: Chat — Cancel rejects on the server (COMP-010, UX-08); no false "incomplete" while awaiting approval (UX-04)

**Files:**
- Modify: `aura_client/lib/features/chat/data/chat_repository.dart` (`rejectPendingCalls`: after the existing local resolution, call `POST /api/v3/approvals/{approval_id}/reject` once per distinct approval id).
  - Failures are swallowed and logged: 404, 409 or offline mean the hold is already gone or will expire, so the local answer stands.
  - Remove the "no request is sent" sentence from the doc comment.
- Modify: `aura_client/lib/features/chat/presentation/widgets/message_bubble.dart:353`: render `IncompletePlanNotice` only when the turn has no pending tool calls (`turnMeta.pendingToolCalls.isEmpty`).
- Test: extend `test/.../chat_confirmation_binding_test.dart` or add `test/chat/chat_reject_test.dart`: `cancel posts reject for each approval id` and `a failed reject still clears the card`. Add a widget test: `no incomplete-plan notice while calls await approval`.

- [ ] **Step 1: Failing tests.**
- [ ] **Step 2: Run; confirm they fail.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `flutter analyze` and `flutter test` (full suite; quote the counts).
- [ ] **Step 5: Commit.**

### Task 8: Status docs

**Files:**
- Modify: `docs/status/BACKEND_STATUS.md` and `docs/status/MOBILE_APP_STATUS.md`. One dated "Update" paragraph each, stating exactly what was run: TESTED locally, not CI-run, not deployed, no migration.
- Modify: the audit report's §12: mark which findings Phase 1 closed, and which it only partly closed.

- [ ] **Step 1: Write both entries and the report note.**
- [ ] **Step 2: Commit and push.** Update PR #334's description with a Phase 1 section.
