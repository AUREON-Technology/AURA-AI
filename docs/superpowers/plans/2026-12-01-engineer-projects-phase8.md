# Engineer Projects — Phase 8 Implementation Plan: attached files in the workspace, one Projects list, Tesseract

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The owner's choice for Phase 8 (2026-12-01):
- "Projects list + files": UX-03, plus attached text files written into the workspace;
- "OCR engine (Tesseract)".

**Architecture:**
- **Files.**
  - `AttachmentRead.files` holds `(path, text)` pairs.
  - The upload record stores them; `_attachment_context` gives them `attachments/` paths.
  - `TurnRequest.workspace_files` carries them through the stored request and the hand-off.
  - `AIKernel._attachment_files` keeps only those whose guarded context survived, and `_place_files` writes them before the first step.
- **Projects.** `groupProjects(List<AgentTask>)` and `AgentProject` in the repository; the tasks page renders projects; the History page gets `_ProjectsInProgress`.
- **OCR.** The Tesseract adapter already exists and the image installs it. Correct the docs and prove intake OCR on the real engine.

**Spec:** the audit report (UX-03; Phase 4's "raw bytes not kept"), ADR-064, ADR-066 and ADR-006.

## Global Constraints

- **A quarantined attachment's file is never written.** A resumed turn writes nothing, and only the Engineer writes files.
- **Writes go through the executor** with the turn's grant and gate.
- **Grouping never drops a task** and never loops.

## Review Focus

1. **A quarantined attachment:** not written, and not named to the planner. (`test_a_quarantined_attachment_is_not_written`)
2. **Two attachments with one name:** both kept. (`test_the_files_travel_with_the_task_and_across_the_plan_handoff`)
3. **The plan's first step reads a placed file:** it is there. (`test_the_engineer_finds_the_files_before_its_first_step`)
4. **A hand-off link to a task outside the list, or a cycle:** handled. (`groupProjects` tests)
5. **An image upload with real Tesseract:** read. (`test_a_real_tesseract_reads_an_uploaded_image`)

---

### Task 1: Tesseract (docs and a real-engine test)

### Task 2: Attached files in the workspace

Test file: `tests/unit/test_attachment_workspace_files.py`.

### Task 3: One Projects list

Tests:
- `test/engineering_projects_test.dart`;
- `test/engineer_history_usage_screens_test.dart`.

### Task 4: Docs and verification

- ADR-068.
- Full suites.
- Status files.
- Report §12.
- Push, and update the PR.
