# UI/UX module: Tasks supplement (2026-12-10)

Base `main` at `a4db16dd`. Paths: Flutter relative to `aura_client/`, backend to `aura_backend/`. Decision IDs
refer to [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).
Format, evidence labels and severity scale are the same as
[04-gap-and-risk-register.md](04-gap-and-risk-register.md).

## Scope note

**Why this file exists:** decision **F-8** (2026-12-10) says "Projects contain tasks: Tasks is unhidden this
release", reversing the Tasks part of the 2026-11-17 hide decision. Goals stays hidden (R6). Tasks therefore
joins the UI/UX release scope at the same bar as Projects (R6 "release quality"; UX-101 to UX-113). The main
register was written before F-8 and does not cover Tasks.

**In scope:** `lib/features/tasks/` (7 files, 1,259 lines), its relation to `lib/features/projects/`, how Tasks
is hidden today, the task/project link in Drift, sync and the backend model, l10n, accessibility, tests, and
naming against the Engineer's agent tasks (`/agents/tasks`, client `/engineer-tasks`).

**Not in scope:** the Google Tasks API behaviour itself, server-side tool policy for `create_task` and
friends (Tools module), and erasure/export of tasks (Storage module).

**Read-only.** No application code, test or config was changed. One test run (below).

## Counts

| Severity | Open | IDs |
|---|---|---|
| P0 | 0 | none |
| P1 | 5 | UX-201, 202, 203, 204, 205 |
| P2 | 9 | UX-206, 207, 208, 209, 210, 211, 212, 213, 214 |
| P3 | 5 | UX-215, 216, 217, 218, 219 |

---

## As-is map

### How Tasks is hidden today

| Step | Evidence | Effect |
|---|---|---|
| `/tasks` route | *read* `lib/core/routing/router.dart:866` `GoRoute(path: '/tasks', redirect: … '/life?type=tasks')` | Never builds a page |
| `/life` route | *read* `router.dart:865` `redirect: … appLandingRoute` | Lands on Copilot (mobile/web) or the IDE (desktop) |
| Reachability rule | *read* `router.dart:775-782`: mobile refuses `/today` and `/life`; desktop allows only `/ide` and `_desktopScreens` (`router.dart:760-768`, no `/tasks`, no `/projects`) | Belt and braces: even without the redirect, `/life` is unreachable |
| The Tasks page itself | *grep* `TasksPage` is constructed nowhere in `lib/` or `test/` (only `AgentTasksPage` matches) | `lib/features/tasks/presentation/tasks_page.dart` (252 lines) is dead code |
| Where tasks *were* shown | *read* `lib/features/life_hub/presentation/life_hub_page.dart:107-108` (add), `:201-222` (`_TasksPane` = `EmptyStateTasks` / `TaskItemCard` list / `AuraFailureView` with Retry) | Hidden with Life Hub |
| Test pinning the hide | *read* `test/ux/navigation_and_destructive_actions_test.dart:70-72` (`/life` → `/chat` on mobile) | A test will need to change when Tasks is unhidden |

### Still-live entry points that create or list personal tasks

| Entry | Evidence | Today's result |
|---|---|---|
| Chat suggested action `add_task` | *read* `lib/features/chat/presentation/chat_view_model.dart:243`, `pending_actions_executor.dart:104-113` | Task created locally and synced, then invisible to the user |
| Server tools `create_task` / `list_tasks` / `update_task` / `delete_task` | *read* `aura_backend/aura_core/tools/records.py:1-8,199-320,346-356`. Docstring: a created task "is on the user's Tasks tab after their next sync" | That tab does not exist in any build |
| Gmail / GitHub "make a task" (Automations, itself hidden by R7) | *read* `lib/features/automations/presentation/gmail_view_model.dart:79`, `github_view_model.dart:107` | Same |
| Command palette task search | *read* `lib/features/command_palette/command_palette.dart:185-192`: each matching task's `onTap` is `_go('/life?type=tasks')` | Tapping a found task lands on Copilot: a dead end visible today |
| Today page | *read* `lib/features/home/presentation/home_page.dart:370` `context.go('/life?type=tasks')` | Today is hidden too |

### Screens and states (`TasksPage`, as it would ship if simply routed)

| State | Evidence | Assessment |
|---|---|---|
| Loading | `tasks_page.dart:235-237` raw `CircularProgressIndicator` | No `AuraSkeleton` |
| Empty | `tasks_page.dart:225-227` → `widgets/empty_state_tasks.dart:12-39` hand-made, no action | No create button; "All caught up!" (`app_en.arb:1826`) also shown to a first-time user |
| Error | `tasks_page.dart:238-242` `AuraFailureView(failure: AuraFailure.from(err))`, **no `onRetry`** (Life Hub's copy has one, `life_hub_page.dart:217-220`) | Localized, no raw exception text, but no way to retry |
| Offline | Local Drift + outbox (`task_repository.dart:23-27,93-96`) | Create/complete/delete work offline and sync later; no offline indicator needed. Not run on a device |
| Raw exception text | Only in Google Tasks sync logs (`task_repository.dart:207-210,309-311,334-336`; `tasks_view_model.dart:59`) shown verbatim in `task_sync_logs_sheet.dart:123-130` | UX-212 |
| Header | `tasks_page.dart:49-88`: avatar, "Welcome back,", name, sign-out; `Scaffold` without `appBar` (`:30`) | Same leftover hub header as Projects (UX-107) |

### Actions

| Action | Evidence | Assessment |
|---|---|---|
| Create | `widgets/add_task_dialog.dart:205-218`: validates non-empty title, then `addTask(...)` **not awaited**, dialog pops at once | Failures are silent (UX-207) |
| Edit | *grep* `TaskRepository.updateTask` (`task_repository.dart:99-106`) has **no caller**; card has no `onTap` | Not possible (UX-203) |
| Complete / reopen | `task_item_card.dart:46-54` `IconButton` → `toggleTaskComplete` (`task_repository.dart:77-86`), result not awaited or handled | Works; errors silent |
| Delete | `task_item_card.dart:147-158` → `deleteWithUndo` (`lib/core/undo/undoable_deletes.dart:227-251`): hidden at once, Undo snackbar, real delete + outbox `delete` after the window | **Undo yes, confirmation no** (UX-204). One tap on a 20 px icon |
| Category filter | `tasks_page.dart:187-220` (All, Personal, Academic, Client, Project) | Hand-made chips (UX-209, UX-211) |
| Google Tasks sync | `tasks_page.dart:118-168` → `tasks_view_model.dart:47-63` → `task_repository.dart:109-339` | Only on the dead page; Life Hub never offered it (UX-212) |

### Task ↔ project link

| Layer | Evidence | Has a project link? |
|---|---|---|
| Backend `Task` | *read* `aura_backend/infrastructure/db/models.py:127-142`: `title_enc, description_enc, priority, category, due_date, completed_at, google_task_id` | **No** |
| Backend `Project` | *read* `models.py:195-211`: docstring "A container for tasks toward some outcome" | Nothing points at it except `Goal.project_id` (`models.py:229-231`, FK `ON DELETE SET NULL`) |
| Sync registry | *read* `models.py:356-366` `SYNCABLE_MODELS` includes `tasks` and `projects` | Both sync, independently |
| Sync contract | *read* `aura_backend/api/v2/sync.py:112-130` (`payload_contract`, unknown keys ignored, `:614-617`); fixture `test/fixtures/sync_payload_contract.json:107-` | `tasks.columns` has no `project_id` |
| Client Drift `Tasks` | *read* `lib/core/database/database.dart:35-49` (`schemaVersion` 18, `:392`) | **No** (Drift `Goals` has `projectId`, `:193`) |
| Client push payload | *read* `lib/core/sync/sync_payloads.dart:13-21` | **No** (goal payload carries `project_id`, `:81-90`) |
| Client pull mapper | *read* `lib/core/sync/sync_client.dart:472-493` | **No** |
| Assistant tools | *read* `records.py:346-356` `create_task` params: title, description, due_date, priority, completed | **No**, and no `category` either |
| Task "category" | *read* `database.dart:43` `// personal, academic, client, project`; `add_task_dialog.dart:123` | A free category literally named "Project", unrelated to the Projects table (UX-214) |

**Conclusion:** "Projects contain tasks" (F-8) has no data model anywhere. It needs a backend migration, a
Drift schema step, sync payload/pull/contract changes and tool parameters before any UI can show it.

### l10n

*ran* (grep) 36 `task*`/`tasks*` keys in `lib/l10n/app_en.arb` and the same 36 in `app_ar.arb`; no key missing
on either side. Dates use `DateFormat.yMMMd()` (`task_item_card.dart:34`, `add_task_dialog.dart:174`), which
follows `Intl.defaultLocale` set in `lib/main.dart:158` (unlike Projects, UX-111). English-only text remains in
the Google sync logs (UX-212) and one fallback title (UX-219). Copy problems: page title "Task Workspace"
(`app_en.arb:1722`) and subtitle "Prioritize and manage your goals" (`:1726`) while Goals is hidden (UX-208).

### Accessibility (read, not run with a screen reader)

Present: tooltips on complete (`task_item_card.dart:47`), delete (`:150`), sync log (`tasks_page.dart:121`),
sign-out (`:84`), clear date (`add_task_dialog.dart:184`). Title/description contrast is tested
(`test/life_hub_contrast_test.dart:65`). Gaps: UX-210, UX-211.

### Tests that exist

| File | What it covers | Result |
|---|---|---|
| `test/task_google_sync_outbox_test.dart` (3 tests) | Google reconcile queues upserts/deletes to the outbox; mock import queued | *ran*, passed |
| `test/life_hub_contrast_test.dart` | `TaskItemCard` title/description AA in light and dark | *ran*, passed |
| `test/ux/navigation_and_destructive_actions_test.dart:281-326` | Task delete Undo restores with no outbox row; without Undo the row is deleted and queued | *ran*, passed |
| same file `:70-72,105` | `/life` hidden | *ran*, passed (will need updating for F-8) |
| none | `TasksPage`, `AddTaskDialog`, toggle, empty/error states, l10n, RTL, any project link | **absent** (UX-205) |

### Naming against agent tasks

| Surface | Personal Tasks | Engineer agent tasks (`/agents/tasks`, client `/engineer-tasks`) |
|---|---|---|
| List label (EN / AR) | "Tasks" / "المهام" (`lifeHubFilterTasks`, `app_en.arb:5790`, `app_ar.arb:1195`) | "Builds" / "عمليات البناء" (`agentTasksTitle`, `app_en.arb:7500`) |
| Detail and dialogs | none yet | "Task" / "المهمة" (`agentTaskDetailTitle`, `app_en.arb:8354`, `app_ar.arb:1829`); "This task is waiting for your approval" (`:7593`); "Stop this task?" (`:8489`); "Choose a task" (`webTasksPaneTitle`, `:8886`) |
| Engineer menu | none | "Describe a task" (`voiceTaskTitle`, `:10001`; menu `engineer_home_page.dart:237`); "Background tasks" / "المهام في الخلفية" (`:9945`, `app_ar.arb:2462`; menu `:241`) |
| Server tools / events | `create_task`, `list_tasks` (`records.py`) | `POST/GET /agents/tasks` (`aura_core/api/agent_tasks.py:611,689`); R9a trigger "task/run finished" |

No two navigation entries share a label today (the Engineer list says "Builds"), so this is **not** the
identical-label collision of the two "Projects" (UX-109, F-6). It is a softer collision: once personal Tasks
is visible, the Engineer's detail page, approval titles and "Background tasks" all say "task", in both
languages, and the assistant's "I created a task" is ambiguous. See UX-213.

---

## P1

| ID | Finding | Evidence | Impact | Correction | Verification |
|---|---|---|---|---|---|
| UX-201 | **Tasks has no reachable page and no navigation entry; the page that exists is dead code.** F-8 unhides Tasks. | *read* `router.dart:865-866` (`/tasks` → `/life?type=tasks` → landing), `:775-782`; *grep* `TasksPage` constructed nowhere; *read* `command_palette.dart:185-192` task results go to `/life?type=tasks`; You-hub links are Knowledge, Memory, Automations only (`router.dart:564-576`, `settings_page.dart`). | Decided release feature is unreachable. Meanwhile chat (`pending_actions_executor.dart:104-113`) and the server's `create_task` (`records.py:6-7`) create tasks the user can never see, and a palette search shows tasks that open Copilot. | Route `/tasks` to a reworked Tasks page (WP-UX-T-03) inside the main shell; You-hub tile and palette destination; palette results open the task; keep `/life` hidden. Desktop per Q-T1. | UXR-T-01; router tests replace the `/life`-only assertion. |
| UX-202 | **A task cannot belong to a project in any layer.** F-8: "Projects contain tasks". | *read* backend `models.py:127-142` (no `project_id`); Drift `database.dart:35-49`; payload `sync_payloads.dart:13-21`; pull `sync_client.dart:472-493`; contract fixture `test/fixtures/sync_payload_contract.json:107-`; tool params `records.py:346-356`. Contrast: `Goal.project_id` exists in all of them. | The decided relationship cannot be shown, created or synced. Any UI built first would have nowhere to store the link. | Backend migration after `0050` adding nullable `tasks.project_id` (FK to `projects.id`, index `(user_id, project_id)`, working `downgrade()`); Drift schema 19 with migration; payload, pull, contract fixture on both sides; `project_id` param on `create_task`/`update_task`, filter on `list_tasks` (coordinate with the Tools module). | UXR-T-02: contract test both sides, `test_migration_roundtrip_postgres`, Drift migration test, sync round trip. |
| UX-203 | **A task cannot be edited.** Title, description, priority, category and due date are write-once; there is no detail view. | *grep* `updateTask` (`task_repository.dart:99-106`) has no caller; `TaskItemCard` has no `onTap` (`task_item_card.dart:40-163`). | Fails R6/F-8 "release quality"; a typo means delete and re-create (and loses Google link and history). | Shared create/edit form, prefilled; open on row tap; project picker (UX-202); date picker range fixed (UX-217). | UXR-T-04; widget + repository tests. |
| UX-204 | **Task delete is one tap with Undo but no confirmation.** The decided standard is confirm + Undo (R1, F-5). | *read* `task_item_card.dart:147-158` → `deleteWithUndo` (`undoable_deletes.dart:227-251`). Test `navigation_and_destructive_actions_test.dart:281-326` *ran*, passed (Undo path). | A mis-tap on a small icon next to the complete toggle hides the task; if the snackbar is missed the task is deleted on every device. | `AuraDialog` naming the task, then the existing `deleteWithUndo` (WP-UX-03 helper). Applying R1/F-5 to tasks is by analogy (Q-T5). | UXR-T-05; widget test counts delete calls across Cancel, Confirm, Undo, expiry. |
| UX-205 | **No tests for the Tasks page, dialog or view model.** | *grep* no test imports `tasks_page.dart`, `add_task_dialog.dart`, `empty_state_tasks.dart`, `task_sync_logs_sheet.dart` or `tasks_view_model.dart`; existing coverage is in the table above. | No regression net for a feature the owner just put in release scope. | Tests per UXR-T-12. | Tests present and green in Client CI. |

## P2

| ID | Finding | Evidence | Impact | Correction | Verification |
|---|---|---|---|---|---|
| UX-206 | **Deleting a project that has tasks is undefined** once UX-202 lands. | *read* sync deletes are soft (`SyncableMixin.deleted_at`, `models.py:78-120`; `task_repository.dart:88-92`), so an FK `ON DELETE SET NULL` never fires on a synced project delete; Projects delete today is a hard local delete + outbox `delete` (`project_repository.dart:87-90`, UX-103). | Tasks would point at a tombstoned project, or vanish, depending on who implements it. The confirm text (F-5) cannot be written without knowing. | Owner answers Q-T2; implement on server (sync apply) and client (local) together; confirm dialog states the task count and outcome; Undo restores the links. | UXR-T-06. |
| UX-207 | **Create and complete failures are silent; titles over 200 characters fail silently.** | *read* `add_task_dialog.dart:206-215` `addTask(...)` not awaited, `Navigator.pop` at once; Drift `title` `withLength(min: 1, max: 200)` (`database.dart:37`) while the field has no `maxLength` (`add_task_dialog.dart:91-104`); `task_item_card.dart:53` toggle result ignored. | User believes a task was saved when it was not; a long pasted title just disappears. | Await the save; busy state; keep the dialog open with a localized `AuraFailure` message on error; `maxLength: 200` with counter; toggle errors as a snackbar. | UXR-T-07 items 3-4. |
| UX-208 | **Leftover hub header and confusing title copy.** | *read* `tasks_page.dart:49-88` avatar, `tasksWelcomeBack`, name, sign-out `IconButton`; no `appBar` (`:30`). Title "Task Workspace" (`app_en.arb:1722`); subtitle "Prioritize and manage your goals" (`:1726`) though Goals is hidden (R6). | Out-of-place sign-out on a content page; no back control on web (not checked on a device); "Workspace" also names customer and cloud workspaces. | Standard title bar with back; title "Tasks" matching the nav label; subtitle without "goals"; remove greeting and sign-out (same as UX-107). | UXR-T-08 item 1. |
| UX-209 | **Design-system bypass, including sub-AA buttons.** | *read* `ElevatedButton` `tasks_page.dart:145,169`, `add_task_dialog.dart:205`; raw `Dialog` `:67`, `TextFormField` `:91,106`, `DropdownButtonFormField` `:119,138`; `Card` `task_item_card.dart:40`; spinner `tasks_page.dart:236`; hand-made empty state and chips. Sync button uses `palette.brand` `#6366F1` with white = **4.47:1** (*computed*, as UX-008). | Inconsistent look; primary labels just under AA. | `AuraButton`, `AuraDialog`, `AuraTextField`, `AuraSelectTile`, `AuraCard`/`AuraListTile`, `AuraSkeleton`, `AuraEmptyState`, `FilterChip` or the kit's chip. | UXR-T-08 item 2; ratchet (NFR-UX-13). |
| UX-210 | **Priority chip text fails AA in the light theme.** | *read* `task_item_card.dart:99-112`: 10 px bold text in the priority colour on a 15 % tint of it over the card (`palette.surface`, `aura_theme_v2.dart:79-80`). *computed* light: high `#DC2626` **3.81:1**, medium `#B45309` **4.08:1**, low `#047857` **4.43:1**; dark 5.13 / 6.40 / 5.59 (pass). | Priority labels hard to read for low-vision users in light mode. 10 px is not large text. | Use the text colour on a tinted chip (or darker priority text in light), and at least 12 px. | UXR-T-09 item 4; extend `life_hub_contrast_test`. |
| UX-211 | **Row controls are not named per task; states are not exposed.** | *read* tooltips "Mark done"/"Delete task" without the title (`task_item_card.dart:47,150`); completion has no `checked` semantics (icon swap only, `:48-52`); filter chips are `InkWell`+`Text` with no `selected` semantics and about 40 dp high (`tasks_page.dart:194-215`); overdue shown only by red and bold (`task_item_card.dart:114-139`). | Screen-reader users hear a list of identical "Mark done" / "Delete task" buttons; cannot tell the active filter; colour-only overdue (WCAG 1.4.1). | `Semantics(checked:)` or a `Checkbox`-like control labelled with the title; `tooltip: l10n.taskDeleteNamed(title)`; real chips with `selected`; ≥ 48 dp targets; "Overdue" text. | UXR-T-09 items 1-3, 5. |
| UX-212 | **Google Tasks sync: English logs with raw exception text, partial failures reported as success, platform support unknown.** | *read* log strings `task_repository.dart:111-210` incl. `"Sync error occurred: $e"` (`:208`), `"Failed uploading '…': $uploadError"` (`:310`), `"Failed updating …"` (`:335`); `tasks_view_model.dart:49,59`; sheet shows them verbatim (`task_sync_logs_sheet.dart:123-130`). Success check `logs.any((l) => l.contains('error'))` (`tasks_page.dart:149`) does not match "Failed …" lines. `GoogleSignIn.instance.authorizationClient` (`task_repository.dart:159-166`) on Windows/web not verified. | Arabic users see English and stack-like text; a sync that failed for some tasks says "succeeded". | Owner decides scope (Q-T3). If kept: structured results with localized summary, count failures, hide the button where the platform cannot authorize. If not: remove the button from the page this release. | UXR-T-11. |
| UX-213 | **"Task" means two things once personal Tasks is visible.** | See "Naming against agent tasks" above: `agentTaskDetailTitle` "Task"/"المهمة", "Stop this task?", "This task is waiting for your approval", "Describe a task", "Background tasks"/"المهام في الخلفية"; server `create_task` vs `/agents/tasks`; R9a "task/run finished" trigger. | Users and the assistant conflate a to-do with an Engineer build; an approval push titled "task" may be read as a personal reminder. Softer than UX-109: no identical nav labels. | Reserve "task/المهمة" for personal Tasks; Engineer strings say "build" consistently (detail, approval, stop); "Background tasks" → "Background work" (owner wording, Q-T6); the R9a trigger name says "build/run". | UXR-T-10. |
| UX-214 | **Task category "Project" will duplicate real project membership.** | *read* `database.dart:43`; `add_task_dialog.dart:123`; filter `tasks_page.dart:190`; `tasksCategoryProject` (`app_en.arb:1810`). | After F-8, a task can be in category "Project" and in no project, or in a project and category "Personal": two meanings of one word. | Retire the `project` category value (map existing rows to `personal` or keep as legacy, read-only) once the project link exists; filter by project instead. | UXR-T-03 item 4. |

## P3

| ID | Finding | Evidence | Correction |
|---|---|---|---|
| UX-215 | Tasks without a due date list above tasks due soon: SQLite sorts NULL first in `ASC`. | *read* `task_repository.dart:33-36,42-45` (`isCompleted asc, dueDate asc, createdAt desc`). | `OrderingTerm(..., nulls: NullsOrder.last)` or a computed sort key. |
| UX-216 | Empty state says "All caught up!" to a first-time user and has no create action. | *read* `empty_state_tasks.dart:12-39`; `app_en.arb:1826,1830`. | `AuraEmptyState` with "Add task"; first-run vs all-done copy. |
| UX-217 | Due-date picker allows only today to +365 days. | *read* `add_task_dialog.dart:35-38` `firstDate: DateTime.now()`, `lastDate: … days: 365`. | Wider range; for edit, `firstDate` must not exceed an existing past due date (Flutter asserts `initialDate >= firstDate`). |
| UX-218 | Developer mock sync seeds English sample tasks ("Complete AURA RAG implementation") and queues them to the server whenever auth is the mock user **or null**. | *read* `task_repository.dart:113-155`; `tasks_view_model.dart:51-52`; mock sign-in `auth_provider.dart:467-473`. | Gate on a debug flag, not on `auth == null`; never enqueue mock rows. |
| UX-219 | Chat suggested-action fallback title is English `'Task'`. | *read* `pending_actions_executor.dart:108`. | Localized fallback or refuse an untitled action. |

## Open questions for the owner

| ID | Question | Recommendation | Blocks |
|---|---|---|---|
| Q-T1 | Does the desktop IDE show Tasks (add `/tasks` to `_desktopScreens`)? F-7 put Projects on every client. | **Yes**, same as F-7: a project page without its tasks is half the feature | UX-201, WP-UX-T-03 |
| Q-T2 | Deleting a project that has tasks: keep the tasks (unlinked) or delete them with it? | **Keep and unlink**; the confirm dialog says how many tasks stay; Undo restores the links. Matches `Goal.project_id ON DELETE SET NULL` | UX-206 |
| Q-T3 | Is Google Tasks sync in this release? | **No, hide the button this release** (no decision covers it; logs are English; desktop/web support unverified). Existing `google_task_id` links stay | UX-212 |
| Q-T4 | Must every task belong to a project? | **No, optional.** The assistant, chat actions, Gmail/GitHub and Google import create tasks without one; Tasks page shows "No project" as a group or filter | UX-202, UXR-T-03 |
| Q-T5 | Apply R1/F-5 (confirm + Undo) to deleting a task? | **Yes**, for consistency | UX-204 |
| Q-T6 | Wording for Engineer agent tasks once personal Tasks is visible | "Build" everywhere in Engineer (detail, approval, stop); "Background tasks" → "Background work" (EN) with matching AR | UX-213 |

---

## Requirements

### UXR-T-01 Tasks is reachable (MUST)
- **Acceptance criteria:**
  1. `/tasks` builds the Tasks page (not a redirect) on phone and web; on desktop per Q-T1.
  2. A You-hub tile and a command-palette destination "Tasks" open it; `isReachableRoute('/tasks', …)` is true
     for each build that shows it; `/life` and `/today` stay hidden (test).
  3. A command-palette task result opens that task (edit form or detail), not `/life?type=tasks`.
  4. The chat confirmation for an executed `add_task` action offers "Open" to the created task.
- **Source:** F-8; UX-201.

### UXR-T-02 A task can belong to a project end to end (MUST)
- **Acceptance criteria:**
  1. Backend: nullable `tasks.project_id` (FK to `projects.id`) and an index, in a new Alembic revision whose
     `downgrade()` restores the parent schema exactly (`tests/load/test_migration_roundtrip_postgres.py`).
  2. `payload_contract()["tasks"]["columns"]` includes `project_id`; the client fixture
     `test/fixtures/sync_payload_contract.json` matches; `test/sync_payload_contract_test.dart` passes.
  3. Drift `Tasks.projectId` (nullable) with a schema 18 → 19 migration test that keeps existing rows.
  4. `SyncPayloads.task` sends `project_id`; `_applyTasks` reads it; a pull of a task created on another device
     with a project shows it under that project (in-memory sync fixture test).
  5. `create_task` and `update_task` accept `project_id` (owner-scoped: a project of another user is refused);
     `list_tasks` can filter by it (backend unit tests).
- **Source:** F-8; UX-202. Option per Q-T4 (optional link).

### UXR-T-03 Projects show their tasks (MUST)
- **Acceptance criteria:**
  1. A project's page lists its tasks (open first, then completed) with complete, edit and delete.
  2. "Add task" on a project's page prefills the project.
  3. The task form has a project picker (including "No project").
  4. The Tasks page filters or groups by project; the `project` category value is retired or shown as legacy
     (UX-214).
- **Source:** F-8, R6; UX-202, UX-214. Depends on WP-UX-07 (Projects detail/edit, UX-101).

### UXR-T-04 Full edit (MUST)
- **Acceptance criteria:** tapping a task opens a form prefilled with title, description, priority, category,
  due date and project; saving calls `updateTask` and enqueues one outbox `upsert` (repository test); an overdue
  task's past due date can be kept (no assertion, widget test).
- **Source:** F-8 (release quality, by R6); UX-203, UX-217.

### UXR-T-05 Delete is confirmed and undoable (MUST)
- **Acceptance criteria:** per UXR-03 items 1-4, for tasks: `AuraDialog` names the task; Cancel makes no change;
  Confirm hides it and shows Undo; no outbox `delete` until the window closes; Undo makes none.
- **Source:** R1, F-5 (by analogy; Q-T5); UX-204.

### UXR-T-06 Project delete with tasks (MUST)
- **Acceptance criteria (assuming Q-T2 = keep and unlink):** the project delete confirmation states the number
  of tasks that stay; after the Undo window, those tasks have `project_id = null` locally and on the server
  (one outbox upsert each, or a server-side unlink in the same sync transaction); Undo leaves every link intact.
- **Source:** F-5, F-8; UX-206.

### UXR-T-07 States and failures (MUST)
- **Acceptance criteria:**
  1. Loading uses `AuraSkeleton`; empty uses `AuraEmptyState` with "Add task", and first-run copy differs from
     "all done" copy.
  2. Error uses `AuraFailureView` **with** Retry.
  3. Create/edit awaits the save; Save is disabled while saving; on failure the dialog stays open with a
     localized message; no raw exception text anywhere on the page.
  4. Title field enforces 200 characters with a counter; a failed complete toggle shows a localized snackbar.
- **Source:** F-8; UX-207, UX-216.

### UXR-T-08 Page chrome and design system (MUST)
- **Acceptance criteria:**
  1. Normal title bar "Tasks" with back navigation; no greeting, avatar or sign-out; no "goals" in the subtitle.
  2. Kit components replace raw Material ones (list in UX-209); primary buttons at least 4.5:1.
- **Source:** F-8, R6; UX-208, UX-209.

### UXR-T-09 Accessibility (MUST)
- **Acceptance criteria:**
  1. The complete control exposes `checked` and is labelled with the task title.
  2. The delete control's label names the task.
  3. Filter chips expose `selected`; every tap target is at least 48 dp (`androidTapTargetGuideline`).
  4. `textContrastGuideline` passes on the page in light and dark, priority chips included.
  5. Overdue is stated in text, not only colour.
  6. Text scale 2.0 and RTL (Arabic) render without overflow (widget test).
- **Source:** F-8; NFR-UX-03, NFR-UX-04, NFR-UX-10; UX-210, UX-211.

### UXR-T-10 One word, one concept (MUST)
- **Acceptance criteria:** in EN and AR, no Engineer screen title, dialog title or menu entry uses the word for
  personal tasks ("task"/"المهمة"/"المهام") for an agent build; a test over the You hub, Engineer menu and
  command palette destinations asserts unique labels (extends UXR-06).
- **Source:** F-6 (by analogy), F-8; UX-213. Wording per Q-T6.

### UXR-T-11 Google Tasks sync (SHOULD; scope per Q-T3)
- **Acceptance criteria if hidden:** no sync button or log sheet on any build; existing `google_task_id` values
  survive sync. **If kept:** localized summary (imported, uploaded, failed counts), any failure shown as failure,
  no raw exception text, button absent where authorization is unsupported.
- **Source:** F-8 (no decision on Google sync yet); UX-212.

### UXR-T-12 Tests (MUST)
- **Acceptance criteria:** widget tests for list, empty, error + Retry, create (success, empty title, 201-char
  title, failure), edit, complete/reopen, delete (confirm, Cancel, Undo, expiry), filter, project grouping,
  text scale 2.0, RTL; repository tests for outbox rows (upsert with `project_id`, delete); router tests for
  UXR-T-01; contract and migration tests for UXR-T-02.
- **Source:** F-8; UX-205.

---

## Work packages

### WP-UX-T-01 Task ↔ project data model (backend)
- **Closes:** UX-202 (backend half). **Requirement:** UXR-T-02 items 1, 2, 5.
- **Prerequisites:** [OWNER] Q-T2, Q-T4.
- **Steps:** Alembic revision after `0050` (column, FK, index, downgrade); `Task.project_id` in `models.py`;
  `payload_contract` picks it up; owner-scoped check that the project belongs to the same user on push and in
  `create_task`/`update_task`; `list_tasks` filter; server-side unlink on project tombstone if Q-T2 = keep.
- **Coordinates with:** Tools module (tool params), Storage module (export mirrors erasure, R21).
- **Test strategy:** backend unit tests; real-Postgres migration round trip (CLAUDE.md rule for new migrations).
- **Blocks production:** Yes (F-8).

### WP-UX-T-02 Task ↔ project in the client store and sync
- **Closes:** UX-202 (client half). **Requirement:** UXR-T-02 items 2-4.
- **Depends on:** WP-UX-T-01.
- **Steps:** Drift `projectId` + schema 19 migration + `build_runner`; `SyncPayloads.task`; `_applyTasks`;
  update `test/fixtures/sync_payload_contract.json`; `TaskRepository` methods take/return the project.
- **Test strategy:** Drift migration test, contract test, in-memory sync round trip.
- **Blocks production:** Yes.

### WP-UX-T-03 Tasks page to release quality and reachable
- **Closes:** UX-201, UX-203, UX-205 (page half) (P1); UX-207 to UX-211 (P2); UX-215 to UX-217, UX-219 (P3).
  UX-204 via WP-UX-03.
- **Prerequisites:** [OWNER] Q-T1.
- **Depends on:** WP-UX-03 (shared confirm + Undo helper); WP-UX-11 (contrast fixes, `AuraButton`
  `brandFill`); WP-UX-07's navigation pattern (You-hub tile, palette destination).
- **Steps:** route `/tasks` to `TasksPage` and drop the redirect; You-hub tile, palette destination, palette
  results open the task; title bar, no hub header; kit components; skeleton, empty with action, error with
  Retry; shared create/edit form with awaited save, busy state, 200-char limit, wider date range; semantics
  (checked, named controls, selected chips, overdue text); priority chip contrast; null-last sort; localized
  chat fallback title; update `navigation_and_destructive_actions_test` for the new reachability.
- **Acceptance:** UXR-T-01, 04, 05, 07, 08, 09.
- **Test strategy:** UXR-T-12 widget and router tests; golden light/dark × en/ar captured in WP-UX-01.
- **Blocks production:** Yes.

### WP-UX-T-04 Projects contain tasks (UI)
- **Closes:** UX-206, UX-214; UX-202 (UI).
- **Depends on:** WP-UX-T-02, WP-UX-T-03, WP-UX-07 (project detail/edit, UX-101), WP-UX-03 (project delete).
- **Steps:** project page lists its tasks with add/edit/complete/delete; project picker in the task form;
  project filter/grouping on the Tasks page; retire the `project` category; project delete confirmation with
  task count and unlink per Q-T2.
- **Acceptance:** UXR-T-03, UXR-T-06.
- **Test strategy:** widget tests on both pages; repository test for the unlink outbox rows.
- **Blocks production:** Yes (F-8).

### WP-UX-T-05 Task vocabulary
- **Closes:** UX-213.
- **Prerequisites:** [OWNER] Q-T6.
- **Depends on:** none; do together with WP-UX-07's F-6 rename and WP-UX-12 (localization).
- **Steps:** rename Engineer agent-task strings (EN + AR) per Q-T6; align R9a trigger names with the Agents
  module; label-uniqueness test.
- **Acceptance:** UXR-T-10.
- **Blocks production:** No (P2), but cheap; do before WP-UX-01 capture so screenshots show final wording.

### WP-UX-T-06 Google Tasks sync decision
- **Closes:** UX-212, UX-218.
- **Prerequisites:** [OWNER] Q-T3.
- **Steps:** if hidden, remove the button and sheet from the page and gate the mock seed on a debug flag; if
  kept, structured results, localized summary, failure counting, platform gating.
- **Acceptance:** UXR-T-11.
- **Blocks production:** No if hidden; Yes if kept as is.

### WP-UX-T-07 Evidence
- **Depends on:** WP-UX-T-03, WP-UX-T-04, WP-UX-01.
- **Steps:** Client CI run with the UXR-T-12 tests; Tasks and project-with-tasks screens in the WP-UX-01
  capture (light/dark × en/ar, screen reader).
- **Blocks production:** Yes (UX-001 applies to Tasks as to every signed-in screen).

**Order:** owner answers Q-T1 to Q-T6 → WP-UX-T-01 → WP-UX-T-02 → (WP-UX-T-03 in parallel from the start, it
does not need the link) → WP-UX-T-04 → WP-UX-T-07. WP-UX-T-05 and WP-UX-T-06 any time.

---

## Commands run

| Command (from `aura_client`, `TMP=TEMP=E:/aura_audit_tmp/tmp`) | Result |
|---|---|
| `flutter test test/task_google_sync_outbox_test.dart test/life_hub_contrast_test.dart test/ux/navigation_and_destructive_actions_test.dart` | `00:04 +22: All tests passed!` (22 tests, 0 failures). Only output besides progress: expected `MissingPluginException` notices from `EncryptionService` in the test host. |
| `git status --short` (repo root, after the run) | 7 generated plugin files modified by the implicit `pub get` (`linux/flutter/generated_plugin_registrant.{cc,h}`, `linux/flutter/generated_plugins.cmake`, `macos/Flutter/GeneratedPluginRegistrant.swift`, `windows/flutter/generated_plugin_registrant.{cc,h}`, `windows/flutter/generated_plugins.cmake`) |
| `git checkout -- <those 7 files>` then `git status --short` | Clean apart from the untracked `docs/module-readiness/` audit folders |
| `node scratchpad/contrast.js` (WCAG relative-luminance formula, outside the repo) | Light priority chips 3.81 / 4.08 / 4.43; dark 5.13 / 6.40 / 5.59; secondary text on `surfaceVariant` 9.45 (light), 6.17 (dark) |
| ARB key comparison (`grep` of `"task*"` keys in both ARB files, `diff`) | 36 = 36, no difference |

Not run: `flutter analyze`, the full client suite, the backend suite, any device or screen-reader check.
No Projects test exists to run (UX-102).

## Owner answers (2026-12-10, after this supplement was written)

Q-T1..Q-T6 are answered as F-11..F-16 in [the decision log](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md): Q-T2 **ask each time** (keep unlinked or delete with the project; Undo restores either), Q-T4 project link optional, Q-T1 Tasks on all clients incl. the desktop IDE, Q-T5 confirm + Undo, Q-T3 Google Tasks sync hidden, Q-T6 "Build" / "Background work" wording. Only Q-T2 differs from the recommendation above; UX-206 and WP-UX-T-02 follow the decision log.
