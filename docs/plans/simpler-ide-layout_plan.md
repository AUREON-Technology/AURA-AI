# Plan: a simpler desktop IDE layout

Status: **approved 2026-12-13, built on branch `claude/simpler-ide-layout`** (based on `main` at
`a972401`), as its own draft PR. Written by Claude; `flutter analyze` and `flutter test` were not
run while building it (see "Verification"). Design reference: the "IDE after" mockup
(`IDE-After.dc.html`).

## Goal

Fewer places to look in the Windows/Linux/macOS IDE. Before this, the rail had eight items, five of
them greyed ("not built yet"); the agent's work was split across a Tasks panel, an "Agent tasks"
section at the foot of Source Control, an approvals dialog behind the status bar and a bell on the
status bar; Settings listed nine categories, six of them greyed; and the menus drew entries that do
nothing. After it, the rail has three items, the agent has one panel, the bell is the one inbox,
Settings has one list, and the menus list only what runs.

## User decisions (do not re-ask)

Approved Dec 13 2026: IDE activity bar Explorer·Source control·Agent; one Agent panel
Chats·Tasks·Approvals; bell = inbox; one Settings; built as its own draft PR.

## What changed per area

### Activity bar (`lib/desktop/shell/activity_bar.dart`)

- Explorer, Source Control, **Agent**; Settings stays at the foot.
- **Removed** (they were greyed, with no screen behind them): Connectors, Test & Debug, Search,
  Remote Explorer, Extensions. The Tasks item became Agent.
- Agent's badge counts what waits for the person: the daemon's approvals, the chats holding a call
  (`ideApprovalCountProvider`) and the tasks waiting on a plan review or an approval
  (`waitingTaskCountProvider`). Read aloud as "Agent, 2 need you".
- Source Control's badge counts changed files only (it used to add the daemon's task branches). The
  shell no longer asks the daemon for task branches when a folder opens; the Tasks tab asks when it
  is shown.

### Agent panel (`lib/desktop/agent/agent_hub_panel.dart` and its three tabs)

One panel in the primary sidebar, `PrimarySidebarPanel.agent`, with tabs (`IdeAgentTab`; the tab
is not saved, the panel opens on Chats):

- **Chats** (`agent_chats_tab.dart`): New chat, search and the conversations by day. Opening one
  shows it in the existing chat panel on the right, so there is still one chat view.
- **Tasks** (`agent_tasks_tab.dart`): the server's tasks, the recorded runs and the background work,
  grouped as "Waiting on you", "Running" and "Done recently" (records carry only a creation time, so
  not "Done today"), with New task, refresh, the activity page and all tasks. Under them, **Task
  branches**: the daemon's worktrees, which were "Agent tasks" at the foot of Source Control.
- **Approvals** (`agent_approvals_tab.dart`): the daemon's approvals on this computer, answered
  there (`HostApprovalTile`, shared with the inbox), and the chats holding a call, each opening its
  chat, where its card approves it (as the approval center does). A link to the full history at
  `/approvals`. The tab's name carries the count ("Approvals · 2").

`TasksPanel` is kept as a widget (its tile and cancel flow are reused) but is no longer placed in
the shell.

### Bell = inbox (`lib/desktop/inbox/`)

- The bell moved from the status bar to the title bar and is shown at every width.
- Its badge counts approvals, waiting tasks and an update that is ready (`ideInboxCountProvider`);
  its tooltip reads "Inbox, 2 need you".
- It opens a popover with up to three of each kind: daemon approvals (Reject/Approve), chats holding
  a call ("From a chat", Open chat), tasks waiting (to Agent › Tasks), the update offer or a failed
  update check (Retry), and "Open approvals" (to Agent › Approvals).
- The status bar keeps its approvals item; it now opens Agent › Approvals instead of a dialog.
  The update flow moved to `lib/desktop/update/update_flow.dart`.

### Settings (`lib/desktop/settings/ide_settings_view.dart`)

- Lists only Commonly Used, Remote Control and Account, then "More in account settings" (to
  `/settings`). **Removed:** the six greyed categories and the greyed search box.
- Account gains **Connections**: GitHub (`/github-connect`), This computer (opens Remote Control)
  and the computer daemon page.

### Menus and commands (`lib/desktop/shell/menu/desktop_menus.dart`, `desktop_commands.dart`)

- Menus: File, Edit, View, Go, Run, Terminal, Help. **Removed:** every greyed entry (Replace, Run
  Without Debugging, Open/Add Configuration and the rest) and the Selection menu, whose one live
  entry, Select All, is in Edit.
- View has one **Agent** entry (`view.agent`) beside Chat. Help has Show All Commands and Keyboard
  Shortcuts.
- **Kept, unlike the mockup:** the Run menu, because its debugging entries drive the Debug Console.
- New commands `view.agent` and `view.approvals`.

### Routes and shortcuts that keep working

- `view.tasks` (Show Tasks) and `view.controlCenter` (Show Agent Tasks) open Agent › Tasks.
- A layout saved with the `tasks` panel restores as the Agent panel; `controlCenter` still restores
  as Source Control.
- Every keyboard shortcut is unchanged (Ctrl/Cmd+B, Ctrl/Cmd+Shift+P, Ctrl/Cmd+P, Ctrl/Cmd+L,
  Ctrl/Cmd+J, Ctrl/Cmd+, , F10 and the editor's own).
- `/ide/workspace` (the workspace manager) is unchanged and still reachable by its route; nothing in
  the IDE links to it, because the Welcome page and File › Open Recent do the same with the better
  folder picker. Follow-up: redirect it to `/ide` or retire it.
- `/github-connect` is now reachable on desktop (`core/routing/router.dart`, `_desktopScreens`),
  for the Connections row.

### Strings

30 new keys starting with `ide` in `app_en.arb` and `app_ar.arb` (Egyptian Arabic), and in the
three generated files. Commands and paths stay left to right inside Arabic text.

## Follow-ups

- The status bar's "This computer" popover from the mockup (optional) is not built.
- `/ide/workspace`: redirect or retire (see above).
- A task waiting on an approval can also appear among the chats holding a call; the inbox may count
  it twice.
- Strings no longer used (`ideStatusNotifications`, `ideMenuSelection`, `ideMenuTasks` and a few
  others) can be removed in a later clean-up.

## Verification

Not run while building (the build environment could not run Flutter). Run before merging:
`flutter analyze` (CI fails on info lints) and `flutter test` in `aura_client/`. New tests:
`test/desktop/agent_hub_panel_test.dart`, `test/desktop/ide_inbox_test.dart`; updated: the
activity bar, menus, commands, title bar, status bar, approvals, Settings, layout, shell smoke and
agent-tasks tests.

## Manual test checklist

Run on **Windows**, **macOS** and **Linux**, each in English and in Arabic (RTL).

- [ ] Rail shows Explorer, Source Control, Agent and, at the foot, Settings; nothing greyed.
- [ ] Agent opens the panel on Chats; a second click closes it. With a task waiting or an approval,
      Agent shows a count and a screen reader says "Agent, N need you".
- [ ] Chats: New chat opens an empty chat on the right; search narrows the list; a chat opens on the
      right.
- [ ] Tasks: waiting, running and done groups; Review and Stop on a task; New task; Task branches
      lists the daemon's worktrees with View diff, Merge, Squash merge and Discard.
- [ ] Approvals: approve and reject a daemon command; a write shows its diff; a chat holding a call
      opens that chat; "Approval history" opens `/approvals`.
- [ ] Bell: count and tooltip; popover lists approvals, chats, tasks, update; Approve in the popover
      works; Open approvals and the tasks row switch the Agent tab; an update still asks before it
      downloads; a failed check offers Retry.
- [ ] Status bar: approvals item opens Agent › Approvals; no bell on the status bar.
- [ ] Settings: Commonly Used, Remote Control, Account, More in account settings; Account ›
      Connections: GitHub, This computer, the daemon.
- [ ] Menus: File, Edit, View, Go, Run, Terminal, Help; no greyed entries; Edit › Select All; View ›
      Agent; Help › Keyboard Shortcuts.
- [ ] Shortcuts: Ctrl/Cmd+B (Explorer), Ctrl/Cmd+Shift+P (palette; "Show Agent Panel", "Show Approvals",
      "Show Tasks", "Show Agent Tasks" all work), Ctrl/Cmd+P, Ctrl/Cmd+L, Ctrl/Cmd+J, Ctrl/Cmd+,,
      F10 then arrows to View.
- [ ] A workspace last left on the old Tasks panel reopens on the Agent panel.
- [ ] Narrow window (about 800 px) and the minimum window: the bell stays in the title bar; the Agent
      panel's tabs and the inbox fit; the floating chat closes when Agent is clicked.
- [ ] Arabic: the rail, the Agent tabs and the title bar mirror; commands, paths and branch names
      read left to right; the window buttons stay on the physical right (Windows).
