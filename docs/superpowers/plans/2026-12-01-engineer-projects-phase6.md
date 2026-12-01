# Engineer Projects — Phase 6 Implementation Plan: closing the gaps earlier phases stated

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the limits ADR-062, ADR-064 and ADR-065 left open and that code alone can close:
- live step progress for a background task (UX-05);
- the per-turn model-call cap that stopped a 24-file project;
- "This computer" offered without a paired desktop;
- images attached but not read when an OCR engine is configured.

**Architecture:**
- **Progress.**
  - `execution/progress.py`: a `ContextVar` progress sink, set with `progress_scope(sink)`.
  - The kernel's non-streaming execution passes the sink as `on_event` to the executor and the agent loop. Both already took one; the kernel never passed it.
  - The task queue sets the sink around the runner. It keeps `{done, total, current, updated_at}` on the queue entry and writes it to the task record with every heartbeat (10 s) and at the end, under the entry's existing lock. The record's new `progress` field carries it.
  - The task page shows "Step 3 of 7: <description>".
- **Model-call allowance.** `_new_turn_budget(request)`: an Engineer turn gets `AURA_ENGINEER_MAX_ENGINE_GENERATIONS` (default 72; never below the deployment's per-turn cap). 72 covers 9 planning calls plus 48 steps' worth of file authoring with room to spare. Every other persona keeps `LLM_MAX_ENGINE_GENERATIONS_PER_TURN`.
- **Desktop check.** The composer reads `GET /api/v3/runtime/status`. "This computer" is disabled, with the reason, when no computer is connected.
- **Image OCR at intake.** `read_attachment(name, data, *, ocr=None)`: when the container has an OCR engine, an image's text is read (status `read`, kind `image`). Without one it stays `unreadable`, as before. The upload route passes the container's engine.

**Spec:** the audit report (UX-05), ADR-062 (the 24-file limit), ADR-064 (image OCR, the desktop check) and ADR-065 (step progress).

## Global Constraints

- **The sink is optional and inert when unset.** Chat and streaming turns behave byte-for-byte as before. A failing sink never fails a step: the executor already swallows handler errors.
- **Progress carries descriptions, never tool arguments or outputs.** A plan step's description is the planner's own short text.
- **The model-call allowance only raises the Engineer's cap,** never lowers anyone's.
- **OCR is bounded:** the image limit is the upload's 25 MB, and an engine error means `unreadable` with the reason.

## Review Focus

1. **A turn with no sink set** (chat) emits nothing and pays nothing. (Task 1: `test_without_a_sink_nothing_is_emitted`.)
2. **A replan that adds steps** grows `total` and keeps `done`. (Task 1: `test_progress_counts_across_a_replan`.)
3. **A task that ends** keeps its last progress on the record. (Task 1: `test_the_finished_task_keeps_its_progress`.)
4. **An OCR engine that raises** leaves the image `unreadable` with the reason, and the upload still succeeds. (Task 3.)
5. **The runtime status call failing** (403 without the Engineer, offline) leaves "This computer" selectable, with the old note. It does not block the composer. (Task 4.)

---

### Task 1: Step progress for background tasks

Files:
- `execution/progress.py` (new);
- `kernel/kernel.py`: `_plan_and_execute` passes `on_event`;
- `tasks/queue.py`: `_Entry.steps` and `_Entry.progress`, set with the sink around the runner, saved by `_beat` and `_finish`;
- `tasks/models.py`: `AgentTask.progress`.

Test file: `tests/unit/test_task_progress.py`.

### Task 2: The Engineer's model-call allowance

Files:
- `kernel/kernel.py`: `_new_turn_budget(request)`;
- settings: `ReasoningSettings.engineer_max_engine_generations`.

Test file: `tests/unit/test_engineer_generation_allowance.py`.

### Task 3: OCR for image attachments

Files:
- `tasks/intake.py`: `read_attachment(..., ocr=None)`;
- `api/agent_tasks.py`: passes `container.ocr_engine`.

Tests: added to `tests/unit/test_task_intake.py`.

### Task 4: Client — show progress; check the desktop pairing

Files:
- repository: `AgentTask.progress`;
- detail page: the step line;
- `new_project_page.dart`: `runtimeConnectedProvider` from `/api/v3/runtime/status`;
- l10n.

Tests: `test/engineering_task_progress_test.dart` and `test/engineering_new_project_test.dart`.

### Task 5: Docs and verification

- ADR-066.
- Full suites.
- **Status files** (Phases 1–6).
- Report §12.
- Push, and update the PR.
