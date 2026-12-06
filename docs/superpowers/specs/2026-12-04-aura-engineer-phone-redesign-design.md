# AURA phone app: Engineer tab redesign

**Date:** 2026-12-04 · **Status:** approved by the owner 2026-12-04 · **Scope:** the Engineer
tab of `aura_client/` (phone, and the web build, which runs the same code), plus the
`aura_backend/` work only the phone needs · **Not in scope:** the desktop IDE (its own spec),
Copilot, You, the web console.

Facts about today's code come from reading it on 2026-12-04 at `0ee1f077`. **Nothing was run.**

> **Amendment 2026-12-06 (cloud sessions, phase 5).** Four decisions the owner gave on
> 2026-12-06 change this spec: **P6 is superseded** (cloud sessions are open to Pro and Team
> customers, not operator accounts only), and P10 to P12 are added (scope, approval wait,
> retention). Sections 3, 4, 6.2, 8, 9 and 11 are marked where they change. The reasoning,
> alternatives and closed decisions are in **ADR-072** (`docs/architecture/072-cloud-sessions.md`,
> Accepted 2026-12-06); the evidence is `docs/module-readiness/engineer-agent/cloud-sessions/2026-12-06/`.
> Nothing in this amendment is built. Phases 1 to 4 and 6 are unchanged.

**Shared contract.** Section 4 of `2026-12-04-aura-desktop-ide-redesign-design.md` (the "IDE
spec", approved by the owner, owned by that work) is binding for colours, names, pairing, approvals, joining
sessions, projects and the data the phone gets. This document does not restate it. Where the two
disagree, the IDE spec wins, except for the points listed in section 11.

## 1. Intent

Rebuild the Engineer tab to the designer's phone "AURA AI IDE" screens, so the phone does three
things the owner named: **"Control the desktop sessions, Open new cloud sessions, Create
projects"**, and tells the person when a session needs them, even with the phone locked.

**Goals**

- Open any Engineer session, wherever it started, and watch, reply, approve and stop it.
- Start a session on a chosen computer or in the cloud.
- Create projects that group sessions and files and know where their code lives.
- Be alerted when a session needs approval, finishes or fails.
- Everything the Engineer tab does today still works and can still be found.

**Non-goals:** the design's Home, side drawer, Chats, general Settings and Appearance screens; its
accent picker; a "chat replies" notification; editing files on the phone; browsing files the
session did not change.

**Anti-goals**

- A control that looks live and does nothing.
- Losing a working feature because the design has no place for it.
- Any approval or pairing rule weaker than IDE spec 4.3 and 4.4.
- Opening an Engineer session changing which chat or persona Copilot is on.

## 2. Design sources

- Phone design (11 screens): https://claude.ai/artifact/25bu3DQsaT5aFgEBXUR82w
- Screens used here: Code sessions, Code session chat, File view, Connected desktops,
  Notifications, Projects.
- The designer's navy palette, five accents and `A7K-92X` pairing code are **not** used (IDE spec
  4.1 to 4.3). Save the six screens into the repository in the first phase.

## 3. Today

- The Engineer tab (`/engineer-history`) is a history page: cloud workspaces, projects in progress,
  a list of tool runs, a "New project" button, and icons for tasks, run search, usage and the
  computer daemon (`features/engineering/presentation/engineer_history_page.dart`).
- The app already has **Engineer Projects** (`docs/superpowers/plans/*engineer-projects*`,
  `/engineer-tasks`): a description with attached files gets a written plan, the person approves it,
  it is built and delivered as a draft pull request, a ZIP or the person's folder. The server already
  waits 24 hours for their approvals and sends push when they need the person or finish. This
  document calls them **builds** from here on (P9).
- Engineer chats live inside Copilot's chat, chosen with the persona picker. The persona
  (`features/chat/data/active_agent.dart`) and the open conversation
  (`features/chat/data/chat_repository.dart`) are app-wide state.
- Chat sync carries text, tool calls and persona only. Turn id, steps, status and the approval card
  do not sync (`core/sync/sync_payloads.dart:54-63`).
- A streamed turn is cancelled when the device that sent it disconnects
  (`aura_backend/aura_core/api/v3.py:158-188`).
- The app has no push library, so no phone receives anything. The server already **sends** push for
  every held turn (`kernel/kernel.py:3407-3420`, `push/notifier.py:59-95`) and for build updates,
  when a sender is configured. The held-turn push ignores notification settings, has fixed English
  text, is limited to one per 20 s per person, and can carry the action's headline when the operator
  sets `AURA_PUSH_INCLUDE_DETAIL`.
- A held chat approval expires after one hour (`execution/confirmations.py:72`).
- Notification settings are a list of switched-off kinds (a switched-off kind is not stored in the
  inbox either); there are no quiet hours.
- A cloud workspace is one per person and repository, deleted after about three idle days
  (`domain/engineering.py`, `AgentWorkspace`). Startup refuses the sandbox together with the
  Engineer for customers (`config/settings.py`, about line 3174). *(2026-12-06: that refusal's
  sandbox clause is to be replaced by per-request checks, ADR-072 decision 2; its other clauses stay.)*
- The tab's list (`/api/v3/engineering/runs`: PR links, branch, commit, diffs, output) is a
  different thing from "Run history" (`/api/v3/agents/runs`).

## 4. Decisions

By the owner, in this spec's session (2026-12-04):

| # | Decision |
|---|---|
| P1 | The redesign applies to the Engineer tab only. Copilot and You stay as they are, apart from the one row in P8. |
| P2 | The phone joins sessions already running in the IDE (watch, reply, approve, stop) and starts new ones on that computer. |
| P3 | A project is a folder of chats and files, optionally linked to code: a folder on a computer, or a GitHub repository for cloud. |
| P4 | Real alerts when the phone is locked. |
| P5 | The server runs each session, so work continues when the phone locks or the IDE closes. |
| P6 | ~~Cloud sessions are for operator accounts only for now. Customers see the choice greyed.~~ **Superseded 2026-12-06 by the owner:** cloud sessions are open to staff **and** paying customers (plans with `engineer`: Pro, Team), checked per request on the server (ADR-072 decision 2). Customers see the choice greyed only for a stated reason: no `engineer` plan, cloud off, GitHub not connected, consent needed, hours used up, or no capacity. |
| P7 | A held approval in an Engineer session stays valid for 24 hours (one hour today). |
| P8 | Remote Control opens from the Engineer tab and also from one row under You > Settings. |
| P9 | "Project" means the new folder. Today's Engineer Projects are renamed **Builds**, and a build can belong to a project, using its code link and files. A build without a project still works. |
| P10 | **(2026-12-06)** Cloud sessions are specified with their prerequisites in one body of work: server-run turns (phase 4) and the cloud session record come first, and phase 5 is not shippable without them. |
| P11 | **(2026-12-06)** While an approval waits (up to 24 hours, P7), a cloud session's workspace is saved and its sandbox released; on Approve the sandbox is restored and exactly the approved call runs. If the saved workspace is gone, nothing runs and the session says so. |
| P12 | **(2026-12-06)** Cloud session records are encrypted at rest and kept 30 days after last activity. They are deleted with the chat, when the person deletes the session, and on account erasure, together with the workspace, its checkpoints and any sandbox. Not end-to-end: the server reads them to run the session. |

By the owner, in the IDE spec's session: grey and `#3170DC` with light and dark (4.1); "Remote
Control" and "Connected desktops" (4.2); pairing with a key shown on the phone and typed into the
IDE (4.3); phone auto-approve of file edits per computer, shipping last (4.4); both IDE-side
switches off by default.

## 5. Approaches considered

How a session is shared between devices:

- **A, the server runs the session (chosen).** Any device watches, replies, approves and stops;
  work continues with no device connected; alerts are reliable. Costs the most backend work, and
  the server now keeps readable session records.
- **B, the starting app relays to the others.** Nothing new stored, but it works only while that
  app is open, so a cloud session started on the phone would still die when the phone locks.
- **Dropped: refresh from chat sync.** Not live, and cannot reach a running turn.

## 6. Screens

All Engineer screens use the IDE spec's "Engineer" palette (4.1), Inter, monospace for code and
Cairo for Arabic. That includes the existing pages the tab opens (builds, run search, usage, GitHub,
preferences, daemon). The app's bottom bar keeps its current look. The floating "Ask Copilot" button
is hidden on Engineer screens, where it would cover the composer.

### 6.1 Engineer home

```
Engineer                              ⋯   +
● Work desktop online
[ Sessions ]  [ Projects ]

ACTIVE
  ● Needs approval                 Just now
    Add pagination to /items
    Inventory API · feature/pagination
    >_ npm install zod
  ● Running                       4 min ago
    Fix flaky login tests

EARLIER
  ● Done                          Yesterday
    Migrate notes storage to SQLite
```

- A card shows status, time, title, project and branch, last command, and whether it runs on a
  computer or in the cloud.
- A **session** is any chat with at least one Engineer reply.
- **Active:** Needs approval, Waiting at the computer, Running, and every build still in progress
  (queued, running, waiting for plan review or approval). **Earlier:** Done, Failed, Stopped
  sessions. Needs approval sorts first. Finished builds are under Builds.
- Titles use the chat's existing title or rename. Search and archive stay available.
- The status line names the computer when there is one; with several it says how many are online
  and opens Remote Control. With none paired it offers pairing.
- The existing "locked" and "no model available" states stay, replacing the whole page.
- With the phone offline the list comes from what the phone already has, and actions are disabled.
- A session on a computer this phone is not paired with is read-only, with "Pair to control".

**The ⋯ menu** keeps everything the tab has today: Remote Control, New build, Builds, **Activity**
(today's list of what the Engineer did, with PR links, diffs and output), Run history, Cloud
workspaces, Usage, GitHub, Engineer preferences, Computer daemon, Notifications.

**Renaming (P9).** Today's "New project" is shown as **"New build"**, and its Projects list as
**"Builds"**. Planning, approval and delivery do not change.

### 6.2 New session (+)

A sheet: project (optional) → where → first message.

- **Computer:** choose which paired computer, then a shared folder. Keeps today's "Initialize git
  here" for a folder that is not a repository.
- **Cloud:** choose a GitHub repository. Open to staff and to Pro and Team customers (P6 as
  superseded 2026-12-06). The choice is greyed, **with the reason in words**, when: the account has no
  `engineer` plan or role; the server has cloud workspaces switched off; cloud sessions are not built yet
  (section 9); GitHub is not connected (with a Connect button); the cloud consent is not on record (the
  sheet opens it); the monthly sandbox hours are used up; or there is no capacity. The server's
  `GET /agents` `execution` block is the one source for all of these (ADR-072 decision 7), so the sheet
  never offers a choice the server will refuse. The choice is made here at creation and fixed for the
  session.
- One open cloud session per repository: a workspace is shared by repository, so a second would mix
  its changes with the first. The sheet offers to open the existing one.
- **No code:** just ask the Engineer, as is possible today without a computer or a workspace.
- A folder-linked or repository-linked project fills "where" and can be changed.
- The existing Engineer consent is asked before the first turn, as today.

### 6.3 Session

```
‹  Add pagination to /items            ⋮
   ● Needs approval · Inventory API

   [ Add pagination to the /items endpoint ]
   I will read the route handler first…
   Read    server.js
   Edited  server.js                 +9 -2
   >_ npm test                      Passed
      Tests: 12 passed, 12 total
   ┌ NEEDS YOUR APPROVAL ───────────────┐
   │ Run  npm install zod   [risk]      │
   │ [ Deny ]              [ Approve ]  │
   └────────────────────────────────────┘
   Message this session…              ↑
```

- A page inside the Engineer tab. It shares the chat engine with Copilot but never changes Copilot's
  open conversation or persona.
- Text, tool rows, line counts and command output arrive live (IDE spec 4.6, 4.8).
- The approval card keeps what today's card does: risk label, per-action ticks, command or diff
  preview, "tell it what to change", and **Deny** and **Approve**. It also shows when it expires
  (24 hours after it was raised, P7).
- The composer keeps attachments and voice, and has Stop while a turn runs.
- Menu: rename, move to project, changed files, share with team (as today), archive.
- Copilot's history still lists Engineer chats and opens them as today.
- A Copilot reply in progress does not block sending in an Engineer session (today one app-wide
  lock does).
- **Before live sessions are built:** in a session this phone did not run, the first reply asks for
  the folder rather than using the remembered one, and today's "waiting on another device" approval
  banner stays, saying the details are not available here.

States the page must show in words, never as an error or a dead button:

| State | What the person sees |
|---|---|
| Terminal not allowed | The command was refused or is held for the desk; how to allow it at the computer. No Approve button. |
| Waiting at the computer | Needs a yes at the computer. |
| Computer offline | History readable; composer disabled. Never moved to the cloud silently. |
| Busy | A message sent while a turn runs is refused, and the text is kept in the composer. |
| Remote session ended (inactivity) | One-tap reconnect (4.5). |
| Not paired | Read-only, "Pair to control". |
| Approval expired | Says so and offers to ask again. |

### 6.4 File view

Opened from an edited file's name or from "changed files".

- Tabs **Changes** and **Full file**; copy; **Ask Aura about this change…**, which sends into the
  session with the file named.
- **Undo** on a change (IDE spec 4.8). The design has none.
- Only files the session changed (4.8). A file that was only read is not a link.
- Long lines scroll sideways. Code stays left to right in Arabic.
- Cloud sessions get the same view, read from the cloud workspace (section 8).

### 6.5 Projects

List with search and **New project**; each card shows name, description, number of sessions and
files, and when it changed. A project page shows its description, code link, sessions, builds,
files, **New session** and **New build**.

- **Builds in a project (P9):** a build started there takes the project's code link (repository, or
  computer and folder) and its files, and can change where it runs. "New build" elsewhere offers an
  optional project. An existing build can be moved into a project; until then it has none.

- Create and edit: name, description, code link (none, a folder on a computer, or a GitHub
  repository).
- **Files** are documents the person attaches to the project, which its sessions can read. They are
  not a listing of the code folder. They stay private to that project's sessions and do not join the
  knowledge Copilot searches.
- Projects are personal, not shared with a team workspace.
- Deleting a project keeps its sessions and builds; they become unfiled. Its attached files are
  deleted after a confirmation that says so.
- These are separate from the goal projects under You.

### 6.6 Remote Control

Opened from Engineer's ⋯ menu, the home status line, and one row under You > Settings (P8; phone
and web only). All three open the same page, in the Engineer theme. The row is the only change to
You.

- **Connected desktops:** name, online or last seen, and what the computer allows (Remote Control,
  terminal, require approval). **Disconnect** unpairs this phone from that computer; it does not
  sign the computer out.
- **Pair a desktop:** shows `XXXX-XXXX-XXXX`, copy, "expires in 10 minutes", and "At your computer:
  Settings > Remote Control".
- Per computer: **Auto-approve file edits**, greyed "Not available yet" until the IDE spec's phase
  6, then with its limits stated beside it. A note shows when "Require approval" at the computer
  overrides it.
- No "Ask before running commands" switch; a line says commands always ask.
- Existing remote-control users are told they must pair once.
- You > desktop devices (sign-ins) is unchanged.

### 6.7 Notifications

Opened from Engineer's ⋯ menu.

- Toggles: **Needs approval**, **Session finished**, **Errors and failed tests**. On by default.
  They cover Engineer sessions and builds ("plan ready" counts as needs approval). Off means no
  push and, as today, no inbox item. Copilot's approval push is not governed by them.
- **Quiet hours:** on or off, and a start and end time in the phone's time zone. No push of any
  kind is sent inside them; the items still appear in the app.
- "Finished" is the end of a turn. No alert while a device has that session open. Turns started at
  the desk alert too. Alerts about a computer go to the devices paired with it; cloud and no-code
  sessions alert all the person's phones.
- Alert text is in the app's language, and never carries the action's headline, whatever
  `AURA_PUSH_INCLUDE_DETAIL` says.
- Saving must keep the settings this page does not show (billing and others).
- "Failed" means the turn ended in failure, or ended with its last command or test failing. One
  alert per turn, not one per command.
- Lock-screen text names the kind and the computer only: no commands, code, file names or titles.
- Tapping opens the session. No approving from the notification.
- When the action is waiting at the computer, or is a command with terminal not allowed, the alert
  says it is waiting at the computer, not that the phone can approve it.
- Permission is asked when the first session is started, not at app launch. If refused, the page
  says alerts are off in the phone's settings.

## 7. Cross-cutting

- **Web build:** same screens. Wide windows keep a list beside the open page. Push alerts are phone
  only; the web build greys them.
- **Windows and Linux desktop app:** unaffected; it has no Engineer tab.
- All new text in `app_en.arb` and `app_ar.arb`. Status is never shown by colour alone. The new
  palette's text pairs join the contrast test.
- A phone with an older server keeps today's behaviour for what the server cannot do, and greys the
  rest.

## 8. Backend work only the phone needs

The IDE spec's section 7 covers pairing, presence, live turn state, held-action previews,
projects, counts, output and computer files and diffs. In addition:

- **Cloud sessions:** a session record bound to a repository, so the turn opens that workspace;
  the repository cloned into it; changed files, diffs, content and undo read from the cloud
  workspace. Today creating a workspace does not clone into it. Whether cloud workspaces are
  switched on for the live server was **not checked**. *(Amended 2026-12-06, per ADR-072: the turns
  are server-run and survive the device; one open session per owner and repository is a database
  constraint; the per-request eligibility checks, consent, hours allowance, per-person capacity and
  the `GET /agents` `execution` block are part of this work; a save on turn end and a production
  reaper are required; an HTTP read of a session's changed files, approved 2026-12-06 (ADR-072 D5), is an
  exception to ADR-006/011.)*
- **Project files:** attach, list and remove documents on a project, and make them available to its
  sessions.
- **Builds in projects (P9):** a build records an optional project and receives its files; a build
  for a folder-linked project runs on that computer, in that folder (today a build names only
  "computer" or "cloud"). Alembic migration with a working downgrade.
- **Approval lifetime:** Engineer session holds last 24 hours (P7), as build holds already do;
  Copilot's holds stay at one hour. What is approved is still bound to the exact call shown (ADR-006).
  The window is set by the session's kind, not by `task_id` (today only background tasks get it).
  For a cloud session the wait is spent saved and released, not running (P11).
- **Push:** change the existing held-turn push to follow this page's settings, quiet hours and
  wording; add finished and failed turns; a new "session finished" kind; quiet hours and time zone
  stored with notification settings. Alembic migrations with working downgrades.
- **App:** the push library, device registration (`/api/v3/push/devices` exists), unregistration on
  sign-out, and opening a session from a notification.

**Owner steps:** the server needs `AURA_PUSH_ENABLED` and a Firebase service-account file (whether
the live server has them was not checked). Android has its Firebase file in the app. iOS has none,
so iOS alerts need an Apple push key and the Firebase iOS setup. Android ships first.

## 9. Phases

Each is its own plan and pull request, and leaves a working tab.

| Phase | Content | Needs |
|---|---|---|
| 1 | Theme, Engineer home, session page, new-session sheet (computer and no-code), ⋯ menu, renames. Sessions and status are what this phone knows; one computer, as today. Projects tab not shown yet. | nothing new |
| 2 | Remote Control page, pairing, choosing among computers | IDE phase 4 |
| 3 | Line counts, command output, file view, undo | IDE phases D and 2; files need IDE phase 4 |
| 4 | Server-run live sessions, joining, projects with their builds | IDE phase 5 |
| 5 | Cloud sessions: new, file view, undo | phase 4 |
| 6 | Alerts and quiet hours | phase 4 |
| later | Auto-approve switch goes live | IDE phase 6 |

Phase 4 is the large one; expect it to split when planned. Phases 5 and 6 do not depend on each
other.

## 10. Evidence required

"Built" is not "done" in this repository.

- Every phase: `flutter analyze` and `flutter test` counts quoted; `pytest` and the legacy suite for
  backend changes.
- Widget tests for each state in 6.3 and that opening a session leaves Copilot's conversation and
  persona unchanged.
- Screens beside the design in light and dark, English and Arabic.
- Phases 4 to 6: a live check with a real phone and computer (join a desk session, approve, stop,
  lock the phone mid-turn, receive each alert, quiet hours), written up in `docs/reports/`. Without
  it the phase is built, not proven.

## 11. Needs from the desktop spec

Covered by its approved section 4: server-run turns and joining (4.6), projects (4.7), phone data
(4.8), pairing (4.3), approvals (4.4).

**One pairing exception, approved by the owner with this spec** (recorded in its 4.6): cloud and
no-code sessions have no computer, so pairing does not apply to them. Any of the owner's signed-in
devices may follow and approve them, under today's confirmation rules; auto-approve does not apply.
The pairing lock is checked on the computer a call would actually reach, not on the session's
label: an unpaired device can never reach a computer from such a session, including through
today's "most recently connected computer" default.

Already written into it: the 24-hour wait (P7, its 4.6), where Remote Control sits (P8, its 4.3)
and how projects relate to builds (P9, its 4.7). Still open:

1. **Session records:** **decided 2026-12-06 (P12):** encrypted at rest, deleted with the chat and the
   account, and 30 days after the last activity; also deleted when the person deletes the session.
   The ADR (ADR-072, Accepted 2026-12-06) carries the detail: not end-to-end, a purge job and an orphan sweeper,
   and the key store still to be chosen by the builder.

## 12. This spec's own calls (please check)

1. Kept from today, as proposed and not objected to: cloud workspaces, builds, run history, usage,
   GitHub, and the fuller approval card.
2. A Sessions / Projects switch and a ⋯ menu replace the design's side drawer.
3. An existing build can be moved into a project, and a build can change where it runs.
4. Project files are attached documents, not the code folder.
5. Deleting a project keeps its sessions.
6. Lock-screen alerts carry no content; no approving from a notification.
7. What "failed" means, and one alert per turn.
8. "Chat replies" notification not built.
9. Undo added to the file view.
10. "Ask Copilot" button hidden on Engineer screens; bottom bar unchanged.
11. Android alerts first.
12. The phase order, with cloud sessions in phase 5.
13. One open cloud session per repository.
14. A "No code" choice for a new session.
15. Today's activity list gets its own menu entry.
16. When alerts fire, which devices get them, and what the toggles cover.
17. Project files are private to the project; projects are personal.
18. Until live sessions exist, approving another device's held call without its details stays, as
    today.
19. The 24-hour wait applies to Engineer sessions only; Copilot's stays at one hour.

## Left to the builder

Route names, widget structure, how the session page shares the chat engine, storage of quiet hours
and project files, the live-update transport, exact size caps.
