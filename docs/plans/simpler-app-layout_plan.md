# Plan: simpler app layout (Inbox, Chats, Code, Plan, Library)

Status: built on `claude/simpler-app-layout`, not yet run through `flutter analyze` or `flutter test`.
Scope: `aura_client/` (Flutter), mobile and web. The desktop IDE (`isDesktopIde`, `lib/desktop/**`) is unchanged.

## Goal
- Cut the menu down to five places: Inbox, Chats, Code, Plan, Library. Settings is reached from the profile row or the rail.
- Put everything that waits on the user (held approvals, waiting builds, remote sessions, updates) on one Inbox page, with a badge.
- Merge pages that were separate menu items into tabbed hubs (Plan, Library) and give Code three tabs and a short New sheet in place of its 15-item menu.
- Replace the long Settings list with six groups, each on its own page.
- Keep every old address working, as a route or a redirect.

## User decisions (do not re-ask)
approved Dec 13 2026: menu Inbox·Chats·Code·Plan·Library; Inbox for approvals; build app, IDE, admin+web as three separate draft PRs

## Route map (old → new)
| Old address | Now |
|---|---|
| `/approvals` | kept; the menu marks Inbox on it |
| (new) `/inbox` | Inbox: held approvals, waiting builds, remote sessions, updates |
| `/tasks` | `/planner?tab=tasks` |
| `/goals` | `/planner?tab=goals` |
| `/projects` | `/planner?tab=projects` |
| `/memory` | `/library?tab=memory` |
| `/knowledge` | `/library?tab=knowledge` |
| `/skills` | `/library?tab=skills` |
| `/custom-agents` | `/library?tab=agents` |
| `/tools` | `/library?tab=tools` |
| `/engineer-projects` | `/engineer-history?tab=projects` |
| `/engineer-history` | Code; takes `?tab=sessions|projects|activity` |
| (new) `/settings/:group` | `account`, `workspace`, `connections`, `code`, `help`; an unknown group goes to `/settings` |
| `/settings`, `/you` | unchanged (Settings root) |

The Plan and Library redirects apply only off the desktop IDE (`hubTabRedirect(..., desktop:)` returns null there), so the IDE's own routing is untouched. Sub-paths such as `/projects/:id` and `/knowledge/graph` keep their own pages.

Settings groups and their pages:
- Account: Profile, sign-in methods, two-step, sign out.
- Workspace: workspaces, team chats, plan, usage, analytics.
- Connections: remote control, desktop devices, daemon, GitHub, automations, server.
- Code: Code preferences, Code notifications (opened with `?from=settings`).
- Appearance: the existing `/appearance` page.
- Help: feedback, models, legal links, about.

## Changes per file area
- **Routing** (`lib/core/routing/`): new `app_destinations.dart` (menu destinations, shortcuts, hub paths); `router.dart` gets six rail tabs, the Inbox badge on the rail, the new routes and the redirects; `side_menu.dart` gets the five items with hints and the Inbox count.
- **Inbox** (`lib/features/inbox/`): `inbox_items.dart` (item model, badge count provider) and `inbox_page.dart`. `notification_center.dart` exposes `markAllNotificationsRead` and `NotificationTile`.
- **Hubs** (`lib/features/hubs/`): `hub_tabs_page.dart` (shared tab scaffold), `plan_hub_page.dart`, `library_hub_page.dart`. Memory, Knowledge, Skills, Custom agents, Tools, Goals and Projects pages get an `embedded` flag (no app bar inside a hub). Tasks loses its greeting and sign-out.
- **Code** (`lib/features/engineering/presentation/`): `engineer_home_page.dart` has Sessions / Projects / Activity tabs and a New button; new `code_new_sheet.dart` and `code_activity_view.dart`; `agent_activity_center_page.dart` exposes a reusable body.
- **Settings** (`lib/features/settings/presentation/`): new `settings_groups.dart`, `settings_group_page.dart`, `settings_rows.dart`; `settings_page.dart` shows the groups (desktop IDE keeps its old list and bell).
- **Command palette**: Inbox, Plan and Library destinations.
- **l10n**: 44 keys appended to `app_en.arb`, `app_ar.arb` (Egyptian Arabic) and the three generated files.
- **Tests**: menu, rail badge, Settings groups, Code tabs and New sheet, web panes and master-detail, RTL, text scale, old-address redirects; new tests for Inbox, the hubs and the destinations.

## Manual test checklist
Phone (Android or iOS, narrow):
- [ ] Side menu shows Inbox, Chats, Code, Plan, Library; Inbox shows a count when an approval is held.
- [ ] Inbox lists a held approval, a waiting build and an update; each opens its page; empty state shows when nothing waits.
- [ ] Plan opens on Tasks (no greeting, no sign-out); Goals and Projects tabs work; Add buttons still work.
- [ ] Library tabs Memory, Knowledge, Skills, Agents, Tools all load; Memory's and Agents' add buttons work.
- [ ] Code: Sessions, Projects, Activity tabs; New sheet starts a session, a build and a voice task; cloud workspaces open from Projects.
- [ ] Settings: profile row opens Account (sign out is there); each group opens and every row opens its page and comes back.
- [ ] 320 px wide with the largest text size: Code's tab labels and Settings rows do not overflow.

Tablet or wide window:
- [ ] Rail shows six destinations with the Inbox badge; Settings is last.
- [ ] Each hub keeps its selected tab after rotating or resizing.

Web (Chrome, ≥ 840 px):
- [ ] `/settings` shows the list beside the detail; a group opens in the pane and its rows stack inside the pane, back returns to the group.
- [ ] A Code page opened from Settings keeps the rail on Settings and the group row selected.
- [ ] Browser back and forward work across hub tabs and Settings groups.

Arabic (RTL):
- [ ] Menu, Inbox, hub tabs, Code tabs and Settings groups read right to left with icons on the right; no English text left.

Old deep links:
- [ ] `/tasks`, `/goals`, `/projects`, `/memory`, `/knowledge`, `/skills`, `/custom-agents`, `/tools`, `/engineer-projects`, `/approvals`, `/you` open the right page and tab.
- [ ] On the Windows desktop IDE these addresses behave as before.

## Follow-ups
- Ask Copilot is hidden on every Library tab (Library counts as a page with its own floating button), including tabs without one.
- Memory's app-bar refresh button is not shown inside Library.
- The Inbox badge counts held approvals only; waiting builds and sessions show on the page but not in the count.
- `/knowledge/graph` now counts as a hub path, so on wide web it shows as a single column.
