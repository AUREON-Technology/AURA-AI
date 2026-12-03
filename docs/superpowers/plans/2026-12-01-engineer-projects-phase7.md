# Engineer Projects — Phase 7 Implementation Plan: the ZIP is guaranteed; tasks on wide windows and Arabic phones

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Close the open items the audit's progress notes list that code alone can close:
- COMP-004, "nothing forces packaging at the end of a task";
- UX-10's wide-window list-and-detail for tasks, and the right-to-left check.

**Architecture:**
- **The ZIP.** `AIKernel._package_if_missing(request, outcome, tools, context, sink)` runs after execution on the non-streaming path. A ZIP-delivered Engineer task turn that succeeded, holds nothing for approval, ran a tool, and did not package gets one `deliver_zip` step through the same executor.
- **Wide tasks.** `AgentTasksPage(isWeb:)` splits with `AuraMasterDetail` when `masterDetailSplits` says so. The router stops narrowing `/engineer-tasks`.
- **Arabic phones.** Widget tests at 360 px in `ar` for every project screen.

**Spec:** the audit report (§12 progress notes: COMP-004, UX-10) and ADR-063.

## Global Constraints

- **Packaging never runs twice,** and never runs for a chat turn, a PR or folder delivery, a failed or held turn, or a turn that ran no tool.
- **It goes through the executor,** never around the capability grant.
- **Phones and the mobile app keep one column.**

## Review Focus

1. **A plan that packaged itself:** packaged once. (`test_a_plan_that_packaged_itself_is_not_packaged_twice`)
2. **A replan that fell back to just answering:** not packaged. (`test_a_turn_that_ran_nothing_is_not_packaged`)
3. **A failed or held outcome:** returned untouched, nothing runs. (`test_a_failed_or_held_turn_is_not_packaged`)
4. **Arabic on a wide window:** the list sits on the right. (`Arabic puts the list on the right`)
5. **Long Arabic labels on a 360 px phone:** no overflow. (the `UX-10` tests in four files)

---

### Task 1: The ZIP is guaranteed

Files: `kernel/kernel.py`. Test file: `tests/unit/test_zip_delivery_guarantee.py`.

### Task 2: Tasks on a wide window

Files:
- `agent_tasks_page.dart`;
- `router.dart` (`_WebContentFrame`);
- l10n `webTasksPane*`.

Tests: `test/engineer_history_usage_screens_test.dart`.

### Task 3: The Arabic phone check

Tests:
- `test/engineering_{new_project,plan_review,task_delivery,task_progress}_test.dart`.

Fix what they find.

### Task 4: Docs and verification

- ADR-067.
- Full suites.
- Status files.
- Report §12.
- Push, and update the PR.
