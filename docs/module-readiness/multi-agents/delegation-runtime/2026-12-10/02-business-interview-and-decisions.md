# Business interview and decision log

All answers below were given by the repository owner in this session on 2026-12-10 (source: USER).

## Decisions

### D-00: scope
- **Question:** Which scope does "Multi Agents Module" cover?
- **Answer:** Delegation runtime plus its clients (recommended option).
- **Affects:** the whole audit boundary. The team-project-split feature, the admin console and the "multi-agent OS" vision are out of scope.

### D-01: writes by delegated sub-agents
- **Found:** `delegate_to_agent` says "Read-only sub-tasks only". Confirmation is forced only at CONFIDENTIAL and above (`domain/tools.py:253-258`). The record tools are side-effecting but PERSONAL (`tools/records.py:198-205`), so they never require confirmation.
- **Answer:** Background children are read-only. Synchronous children keep the target persona's normal grant (recommended).
- **Affects:** BR-001, BR-002, SEC-001, G-02, WP-03. The tool description must be rewritten to match.

### D-02: kill-switch scope
- **Found:** Stop all never touches the task queue (`api/v3.py:2974-3050`).
- **Original answer (superseded):** Stop all also cancels queued and scheduled tasks. Tasks in `awaiting_approval` and `plan_ready` stay.
- **Conflict found afterwards (on `main` at `87ac03e`):** the Agents audit's earlier decision D-5 cancels *everything pending* on stop-all, including `awaiting_approval` tasks and held plans (AG-101). The two contradicted each other, so the owner was asked to choose.
- **Final answer (2026-12-10, USER): cancel everything pending.** This is D-5. Stop all cancels running, queued, scheduled (`run_at`), `awaiting_approval` and `plan_ready` tasks. After it, approving a cancelled `awaiting_approval` task or plan answers 409. The response reports counts per prior status. Terminal tasks and `plan_approved` or `plan_revised` tasks are untouched.
- **Affects:** BR-003, FR-001, SEC-002, G-01, WP-01, Flutter confirm dialog. AG-101 in the Agents audit is the same work item (its F-4 also pauses schedules and triggers, outside this report's scope).

### D-03: desktop IDE
- **Found:** The Windows and Linux desktop IDE allow-list excludes all task routes (`router.dart:760-782`).
- **Answer:** Yes, add a Tasks panel to the IDE (not the recommended option). Task management on Windows and Linux is in scope.
- **Affects:** FR-002, G-04, WP-04. It is a release blocker.

### D-04: task durability
- **Found:** Task state is in Redis only. `RedisCache.set` swallows errors, creation has no read-back, and an LRU eviction policy is in force on the VPS stack.
- **Answer:** Never silently lost, keep Redis (recommended). Fail closed when the write isn't confirmed, surface a visible status for a missing record, and use eviction-safe storage for task keys. No new table (ADR-043 stands).
- **Affects:** DATA-001, DATA-002, G-03, WP-02.

### D-05: rollout of background delegation and handoff
- **Found:** Both flags default to off. ADR-040 is "built, not proven".
- **Answer:** Staged. Off at GA, then a pilot once D-01 is built and the ADR-040 evidence exists (recommended).
- **Affects:** NFR-001, the gate for WP-08, the release classification of BR-001.

## Assumptions (not asked; confirm or correct)

| ID | Assumption | Basis |
|---|---|---|
| A-01 | Delegation depth stays 1. Custom agents are not delegation targets. | Current behavior, documented in ADR-040 |
| A-02 | The approval push for a task should carry `task_id` and open the task. | Recommendation; the current route is the session page |
| A-03 | Task submit, cancel, approve, retry and plan decisions should be audited. | Recommendation; the other control routes already are |
| A-04 | Cancelling a task revokes its held confirmation. | Recommendation, safer default |

## Deferred / open

| ID | Item | Blocks |
|---|---|---|
| OD-01 | Production value of `AURA_TOOLS_USER_MAX_PARALLEL` (ADR-061 starting point 2) and whether a per-user call quota is wanted | The pilot, not GA |
| OD-02 | Whether the operator console needs an agent/task view (none exists today) | Nothing found that requires it |
| OD-03 | Whether task goals, results and attachment text must be encrypted at rest in Redis (run logs already take a cipher) | A data-classification decision; see G-11 |
| OD-04 | Whether per-task pause/redirect is wanted (today pause and redirect are user-wide) | Nothing |
