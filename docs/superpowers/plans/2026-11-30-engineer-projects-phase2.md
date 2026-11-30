# Engineer Projects — Phase 2 Implementation Plan: the Engineer can author a whole project

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An approved project plan can be built file by file, on a model chosen by the task's complexity. This closes audit findings COMP-002 and COMP-013.

**Architecture:**
- **Generation handler.** `ExecutionEngine` already dispatches non-tool steps to `handlers[kind]` and resolves `${sN.output}`, but no caller passes a handler. Engineer turns now pass a `GENERATE` handler.
  - A `generate` step with `{path, instructions}` writes **one file's content** in its own model call.
  - The planner then emits `write_file {path, content: "${sN.output}"}`.
  - File bodies therefore never travel through the planner's 700/1,200-token JSON, and every write still goes through the tool registry and policy.
- **Step budget.** A plan carries its own step budget (`Plan.max_steps`). Personas may declare a larger total (`AgentSpec.max_plan_steps`); the Engineer's comes from `PLANNING_ENGINEER_MAX_STEPS`, default 48. Each planning call is still capped at `PLANNING_MAX_STEPS` (12).
- **Complexity routing.** The analyst's `## Complexity` rating rides on the Engineer task and turn as `complexity`. `high` makes Engineer generation prefer the `reasoning` pool, with fallback as `workload.py` already does.

**Tech Stack:** Python 3.11 / FastAPI / pytest; Flutter.

**Spec:**
- `audit-reports/engineer-task-to-delivery-objective-compliance-audit.md`: COMP-002, COMP-013, §10 decision D-3.
- `docs/architecture/061-project-tasks-analyst-handoff.md`.

## Global Constraints

- **The model's own `tool_calls` stay informational** (ADR-006). File content reaches disk only through a planned `write_file` tool step.
- **Generated content is not a tool call and gets no confirmation exemption of its own.** `write_file` keeps its policy, workspace boundary and taint handling. Push, commit and PR stay separately confirmed (D-7).
- **Size `generate` calls exactly like the planner call** (CLAUDE.md sizing rule): `max_output_tokens=700`, with `preferred_max_output_tokens = AURA_ENGINEER_AUTHOR_MAX_TOKENS` (default 4096, min 700, max 16384) for providers that declare a decode speed fast enough.
- **Hard caps:** `PLANNING_ENGINEER_MAX_STEPS` defaults to 48, with min 1 and max 64, the same hard cap as `PLANNING_MAX_STEPS`. Other personas are unchanged.
- **Complexity values** are exactly `low`, `medium` and `high`. Anything else is `None`. Only `high` changes routing, and only as a pool **preference**, never `strict_pool`.
- **Layering:** the handler lives in an engine module and uses the router through its port. `container.py` wires it.

## Review Focus

1. **A `generate` step whose model call fails** (timeout, all providers down) must fail that step. Its `write_file` is then blocked, so it is never written with `${sN.output}` literal text, and the loop replans. (Task 2 test `test_a_failed_generation_fails_its_step_and_nothing_is_written`.)
2. **A model that wraps the file in a Markdown fence** (```` ```python ... ``` ````) must get the fence stripped. Content that merely contains a fence later on must be kept verbatim. (Task 2 test `test_one_wrapping_fence_is_removed_and_inner_fences_are_kept`.)
3. **A non-Engineer turn whose plan contains a `generate` step** must behave exactly as today: skipped with "No handler" and no model call, so the personal-data personas never start authoring. (Task 2 test `test_other_personas_get_no_generate_handler`.)
4. **A plan that reaches the Engineer step budget** must stop planning new steps, not raise a `PlanningError` on merge. (Task 1 test `test_a_replan_never_exceeds_the_plans_own_budget`.)
5. **A complexity line in another language or format** ("Complexity: HIGH — many services", "## التعقيد") must parse `high` from the English form and give `None` for an unknown one, never crash. (Task 3 test `test_complexity_is_read_leniently_and_unknown_is_none`.)

---

### Task 1: Per-persona total step budget

**Files:**
- Modify: `aura_backend/aura_core/planning/engine.py`. `plan()` gains `total_steps: int | None = None`. The plan's `max_steps` becomes `min(64, max(limit, total_steps or self._max_steps))`, while the per-call `limit` stays `min(max_steps or self._max_steps, self._max_steps)`. `replan()` uses `min(self._max_steps, plan.max_steps - len(completed))` for the fresh plan's `max_steps` and keeps the original `plan.max_steps`; when that budget is ≤ 0 it returns the plan unchanged with `reason` noted.
- Modify: `aura_backend/aura_core/agents/registry.py` (`AgentSpec.max_plan_steps: int | None = None`; engineer sets it from settings).
- Modify: `aura_backend/aura_core/config/settings.py` (`ReasoningSettings.engineer_max_plan_steps`, env `PLANNING_ENGINEER_MAX_STEPS`, default 48, min 1, max 64).
- Modify: `aura_backend/aura_core/kernel/kernel.py` `_compose_plan` (pass `total_steps=agent.max_plan_steps` when set and the planner accepts it).
- Test: `aura_backend/tests/unit/test_engineer_step_budget.py`

- [ ] **Step 1:** Write the failing tests:
  - `test_a_plan_with_a_larger_total_budget_carries_it`: the planner configured at 12, `plan(..., total_steps=48)`, gives `plan.max_steps == 48` and at most 12 generated steps.
  - `test_a_replan_extends_up_to_the_plans_own_budget`: 12 completed steps plus a replan gives up to 24 steps with no `PlanningError`.
  - `test_a_replan_never_exceeds_the_plans_own_budget`
  - `test_without_total_steps_nothing_changes`
  - `test_the_engineer_spec_declares_the_setting`
- [ ] **Step 2:** Run them and confirm they fail. **Step 3:** Implement. **Step 4:** `pytest tests/unit/test_engineer_step_budget.py tests/unit/test_planning*.py tests/unit/test_agentic_loop.py -q`. **Step 5:** Commit.

### Task 2: The file-authoring `generate` handler (COMP-002)

**Files:**
- Create: `aura_backend/aura_core/execution/authoring.py`: `class FileAuthor` with `__init__(self, router, prompts, *, max_tokens: int, preferred_max_tokens: int, policy)` and `async def author(self, step: PlanStep, *, goal: str, plan: Plan, context_text: str, workload: WorkloadHint | None) -> str`. It renders `task.author_file`, calls `router.complete`, and returns `strip_wrapping_fence(text)`. It raises `ExecutionError` when `path` or `instructions` is missing.
- Create: prompt `task.author_file` in `aura_backend/aura_core/prompts/library.py`. Variables: `goal`, `path`, `instructions`, `files` (the other planned paths), `context` (fenced DATA). Rule: "Output only the complete contents of {{path}}. No explanations, no Markdown fences."
- Modify: `task.plan_decomposition` (gets an optional `authoring` section, rendered only when set): "To create or replace a file, add a generate step with arguments {"path", "instructions"}, then a write_file tool step with {"path": same path, "content": "${sN.output}"} that depends on it. Never put file contents in a plan."
- Modify: `planning/engine.py` (`plan(..., authoring: bool = False)`, threaded into the render).
- Modify: `execution/agentic_loop.py` `run` / `stream` (take `handlers` and pass them to the executor's `execute` / `stream`).
- Modify: `kernel/kernel.py`:
  - For a turn whose resolved agent is `engineer` and a container-provided `file_author`: `_compose_plan` passes `authoring=True`.
  - `_plan_and_execute` and `_iter_execution` pass `handlers={StepKind.GENERATE: <bound author call>}`.
- Modify: `container.py` (build `FileAuthor` lazily), `config/settings.py` (`ENGINEER_AUTHOR_MAX_TOKENS`).
- Test: `aura_backend/tests/unit/test_file_authoring.py`

- [ ] **Step 1:** Write the failing tests. Each uses the real kernel on the in-memory substrate, the echo provider scripted with a plan, then the file body, then the answer, and the in-memory sandbox runner.
  - `test_an_engineer_plan_generates_then_writes_each_file`: the plan is `s1 generate {path: app.py}`, `s2 write_file {path: app.py, content: "${s1.output}"}`. The sandbox then holds exactly the scripted body.
  - `test_the_planner_is_told_how_to_author_files_only_for_the_engineer`
  - `test_a_failed_generation_fails_its_step_and_nothing_is_written`
  - `test_one_wrapping_fence_is_removed_and_inner_fences_are_kept`
  - `test_other_personas_get_no_generate_handler`
  - `test_the_author_call_is_sized_like_the_planner`: the request has `max_output_tokens == 700` and `preferred_max_output_tokens == settings value`.
- [ ] **Step 2:** Run them and confirm they fail. **Step 3:** Implement. **Step 4:** Run the file, plus `tests/unit/test_planning_execution.py tests/unit/test_agentic_loop.py tests/unit/test_engineer_tools.py tests/unit/test_context_budget.py tests/architecture -q`. **Step 5:** Commit, with ADR-062.

### Task 3: Complexity rating → model tier (COMP-013, D-3)

**Files:**
- Create: `aura_backend/aura_core/domain/project.py`: `plan_complexity(plan_text: str) -> str | None` reads the first `low|medium|high` word after a `## Complexity` heading or a `Complexity:` label, case-insensitively.
- Modify: `kernel/kernel.py`, `TurnRequest.complexity: str | None = None`.
- Modify: `tasks/runner.py` (spec round-trip).
- Modify: `api/agent_tasks.py`. The approve route sets `complexity=plan_complexity(plan_text)` on the Engineer turn and stores it on the task (`AgentTask.complexity`, through `to_record` / `from_record`).
- Modify: `tasks/models.py`.
- Modify: `llm/workload.py`. `workload_for_turn(..., complexity=None)`: an `ENGINEER`-class turn with `complexity == "high"` prefers `ModelPool.REASONING`; the kernel passes `request.complexity`.
- Test: `aura_backend/tests/unit/test_task_complexity.py`, plus additions to `tests/unit/test_agent_task_projects.py`.

- [ ] **Step 1:** Write the failing tests:
  - `test_complexity_is_read_leniently_and_unknown_is_none`
  - `test_a_high_engineer_turn_prefers_the_reasoning_pool`
  - `test_low_and_medium_keep_the_coder_pool`
  - `test_non_engineer_turns_ignore_complexity`
  - `test_approve_carries_the_plans_complexity_to_the_engineer_task_and_turn`
  - `test_the_stored_request_round_trips_complexity`
- [ ] **Step 2:** Run them and confirm they fail. **Step 3:** Implement. **Step 4:** Run the files plus the gateway and workload tests. **Step 5:** Commit.

### Task 4: Client — complexity on the plan screen

**Files:**
- Modify: `aura_client/lib/features/engineering/data/agent_task_repository.dart` (`AgentTask.complexity`).
- Modify: `agent_task_detail_page.dart`:
  - a complexity row on a task that has one ("Complexity: High — built on the strongest model available");
  - on a `plan_ready` analyst task, the complexity parsed client-side the same way (a `planComplexity(String)` helper in the repository file), so the person sees it **before** approving.
- Modify: both `.arb` files.
- Test: extend `aura_client/test/engineering_plan_review_test.dart` with `the plan screen shows the complexity and what it means` and `planComplexity reads the heading and ignores unknown values`.

- [ ] **Steps 1–5:** failing tests, implement, `flutter analyze`, run the tests, commit.

### Task 5: Docs and verification

- [ ] ADR-062 (`docs/architecture/062-engineer-file-authoring-and-complexity-routing.md`). Record the decision, the trust note (generated content is DATA-derived, so `write_file` keeps the workspace boundary and every delivery step stays confirmed), and what is not proven: no real model has authored a project.
- [ ] Run the full backend `pytest -q`, the legacy `unittest`, and the full `flutter test`. Quote the counts.
- [ ] Add a status entry to `docs/status/BACKEND_STATUS.md` and `MOBILE_APP_STATUS.md` (Phases 1–2 together). Add Phase 2 progress to the audit report's §12.
- [ ] Commit, push, and update PR #334's description.
