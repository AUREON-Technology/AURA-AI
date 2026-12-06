# AURA AI IDE: desktop redesign design

**Date:** 2026-12-04 · **Status:** approved by the owner 2026-12-04 (two points still open, section 13) · **Scope:**
`aura_client/lib/desktop/`, with the `aura_hostd` and `aura_backend` changes it needs · **Not in
scope:** the phone screens (their own spec), Copilot, You on phone and web, the web console.

Facts about today's code come from reading it on 2026-12-04 at `0ee1f077`. **Nothing was run.**

## 1. Intent

Rebuild the Windows and Linux IDE to the designer's "AURA AI IDE", and make it one product with the
phone's Engineer tab, which controls it. The owner's words for what the phone is for: "Control the
desktop sessions, Open new cloud sessions, Create projects."

**Goals**

- The IDE looks and is laid out like the design.
- Everything that works today still works and can still be found.
- Not-yet-built features are visible but greyed, and never look clickable.
- A phone can only control a computer it was paired with at that computer.
- A session at the desk can be watched, answered, approved and stopped from a paired phone.
- One set of rules (colours, names, pairing, approvals, data) shared with the phone.

**Non-goals** (greyed, no behaviour): Search across files, Remote Explorer, Extensions, Ports,
Comments, **Connectors**, **Test & Debug** (the last two get their own spec later), language-server
features (go to definition, references, rename, format, outline).

**Anti-goals**

- A control that looks live and does nothing.
- Losing a working feature because the design has no place for it.
- Any safety rule getting weaker than this spec states.

## 2. Design sources

- Desktop design (20 screens): https://claude.ai/artifact/4gYHsw9Zmzd1AjMgb47iU7
- Designer's requirements chat: https://claude.ai/share/8dea4f5a-747d-43b7-b041-2bb77276eeeb
- Phone design (11 screens): https://claude.ai/artifact/25bu3DQsaT5aFgEBXUR82w

The designs open in a browser; Claude's artifact reader returns "not found" for them. **Before
phase 1, save every screen into the repository** so later work does not depend on the links.

## 3. Owner decisions (2026-12-04)

| # | Decision |
|---|---|
| O1 | IDE and phone Engineer tab use the desktop design's grey and blue. Copilot, You (phone and web) and the console keep indigo. |
| O2 | Everything inside the desktop app, account and sign-in screens included, is grey and blue. |
| O3 | Light and dark both stay. One accent only; the phone's 5-accent picker is not built. |
| O4 | Names: "AURA AI IDE"; the feature is "Remote Control" on both sides. |
| O5 | ~~Auto-approving file edits from the phone is allowed. The switch is **on the phone, per computer**.~~ **Superseded 2026-12-06 by decision D2** (`docs/module-readiness/client-ui/all-clients/2026-12-06/02-business-interview-and-decisions.md`): there is **no auto-approve**. The daemon keeps confirming every remote command or write (`_requireRemoteConfirmation`), and the phone's "Auto-approve" row stays greyed. O6 (which only narrowed ADR-006 "for auto-approve only") is moot with it. See ADR-073. |
| O6 | For auto-approve only, reading files in a shared folder does not count as untrusted content. |
| O7 | Pairing is a real lock. The phone shows the key, it is typed into the IDE, format `XXXX-XXXX-XXXX`. |
| O8 | IDE switches: "Require approval for each action" off by default and overriding auto-approve; "Allow terminal commands from phone" off by default. *(2026-12-06, D2: both stand. "Allow terminal commands from phone" is built and enforced by the daemon. "Require approval for each action" no longer has an auto-approve to override; decision D3 redefines it: when on, the IDE also asks on the computer before each remote action, on top of the phone's approval. Built. See ADR-073.)* |
| O9 | The IDE has a project picker for Engineer projects. |
| O10 | Connectors and Test & Debug are deferred (greyed). |
| O11 | Control Center moves into Source Control as "Agent tasks". |
| O12 | The Output tab keeps working, though the design greys it. |
| O13 | Build by rebuilding the current IDE in place, in phases. |

Decided by the owner **in the phone spec session** and relayed here (confirm if wrong):

| # | Decision |
|---|---|
| P1 | The phone joins sessions already running in the IDE (watch, reply, approve, stop) and starts new ones on that computer. |
| P2 | A project is a folder of chats and files, optionally linked to code: a folder on a computer, or a GitHub repo for cloud. Sessions inside it work there. |
| P3 | The server runs each Engineer turn independently of the device that sent it. |

## 4. Shared contract with the phone app

This section is binding for both specs. The desktop spec owns it.

### 4.1 Colour and type

| Role | Dark | Light |
|---|---|---|
| background (title bar, rail, sidebar, status bar) | `#181818` | `#F3F3F3` |
| panel (bottom panel, chat) | `#1A1A1A` | `#F8F8F8` |
| surface (editor, cards, phone page) | `#1E1E1E` | `#FFFFFF` |
| surfaceVariant (inputs, composer) | `#242424` | `#ECECEC` |
| textPrimary | `#E4E4E4` | `#1F1F1F` |
| textSecondary | `#A8A8A8` | `#454545` |
| textDisabled (hints) | `#8C8C8C` | `#616161` |
| brand fill (buttons, white text) | `#3170DC` | `#3170DC` |
| brand text and links | `#6BA1F5` | `#1D58B8` |
| success | `#10B981` | `#047857` |
| warning | `#F59E0B` | `#9A4A08` |
| danger | `#F87171` | `#C42020` |
| info | `#38BDF8` | `#0369A1` |
| pending | `#C4B5FD` | `#6D28D9` |

- Dark backgrounds and the accent are sampled from screenshots, so close, not exact. Text and all
  light values are this spec's own. Every text pair was calculated at 4.5:1 or better on all four
  backgrounds; white on `#3170DC` is 4.69:1. Borders are left to the builder.
- It is a new `AuraPalette` light and dark pair ("Engineer") in `core/design_system`, not
  hard-coded hex, and its text pairs join `test/design_system_contrast_test.dart`.
- Type: Inter on Engineer screens (today's app uses Outfit), the existing monospace stack for code,
  Cairo as the Arabic fallback.

### 4.2 Names

| Thing | Name |
|---|---|
| Desktop product (window title, welcome, menus) | AURA AI IDE |
| The feature, on both sides | Remote Control |
| Phone's Remote Control page | lists "Connected desktops" |
| A computer's entry | the computer's name |
| A phone or browser entry in the IDE | the device's name and platform |

Only visible text changes. Installer, update feed and package identifiers stay. "Pair mobile" is
not used.

### 4.3 Pairing

1. On the phone (or web app): Remote Control > pair a desktop. On the phone, Remote Control opens
   from the Engineer tab and from one row under You > Settings (owner's answer, given in the phone
   spec session). The server issues a key
   `XXXX-XXXX-XXXX`, from the 31-character alphabet today's codes use (no `0 O 1 I L`).
2. At the computer: IDE Settings > Remote Control, type the key, Connect.
3. The key works once, for 10 minutes, with a cap on wrong tries.
4. Both ends must be signed in to the same account and entitled to the Engineer.

Rules:

- The key is redeemed **by that computer's own `aura_hostd`**, which only the local IDE can ask.
  A stolen password alone cannot pair a device to someone's computer.
- The lock applies to **every session except the IDE on that same computer**, including the
  desktop app signed in on another computer. Today any desktop-app token counts as local
  (ADR-011, WP8 amendment), so without this the lock would be bypassed.
- The web app pairs the same way as a phone. A second computer's desktop app does too: its Remote
  Control page can also show a key ("Control another computer"), and its actions follow 4.4.
- A computer may have several paired devices, and a device several computers.
- Unpairing from either side takes effect on the next call.
- Existing remote-control users must pair once.
- Today's `XXXX-XXXX` codes that link `aura_hostd` to an account are a different step and stay.

The server enforces the lock. As ADR-011 already says, none of this defends against a compromised
backend.

### 4.4 Approval rules for work asked for from a paired device

Preconditions for anything: paired, and Remote Control on at the computer (off by default).

| Action | Default | Phone auto-approve on | "Require approval" on at the IDE |
|---|---|---|---|
| Read, list, search files; git status, diff, log | no prompt | no prompt | no prompt |
| Secret files; hard denylist; `.git` writes; outside shared folders | refused | refused | refused |
| Create or edit a file | approve on phone | runs, if all limits below hold | approve on phone **and** at computer |
| Delete or rename | approve on phone | approve on phone | both |
| Git changes (commit, branch, push) | approve on phone | approve on phone | both |
| Shell command, terminal allowed | approve on phone | approve on phone | both |
| Shell command, terminal not allowed | refused | refused | refused |

**"Terminal" means shell commands only.** Today the agent reads files on a paired computer by
running shell commands, and each one asks. So reading needs its own read-only tools (read, list,
search) that work with terminal off and never prompt. `aura_hostd` already allows a remote task to
read non-secret files. Git tools keep working with terminal off.

**Auto-approve limits.** All must hold, otherwise the phone is asked:

- It was switched on for this computer. Off by default.
- The action creates or edits a file inside a shared folder, and is not a secret file.
- The work is on the conversation's own git worktree (an "agent task"), so the live folder changes
  only when the task is accepted at the computer.
- The turn has read no untrusted content, **except** through the new read-only file tools on a
  shared folder (O6). Shell command output, web pages, attachments, retrieved knowledge, other
  tool output, caller context, and history tainted by any of these still force a prompt. Where
  the source of a taint is unknown, ask.
- "Require approval for each action" is off at the computer.

Each auto-applied edit is listed on the phone and in the IDE and can be undone from either. The IDE
shows that auto-approve is on and can switch it off. It switches itself off on unpair, inactivity
disconnect, or Remote Control being turned off.

**Phone screen consequences:** "Ask before running commands" is not a toggle (commands always ask).
"Auto-approve file edits" stays, per computer, and is **greyed until desktop phase 6 ships**.
"Terminal not allowed" and "waiting for approval at the computer" are states the phone shows, not
errors or approval cards.

**Security note.** O5 and O6 are weaker than today. O5 reverses part of D-10 and D-10c ("every
change is approved on the remote device"). O6 narrows ADR-006: a booby-trapped file already in a
project could steer the agent into writing harmful code with no prompt, and the review when the
task is accepted is then the only check. A new ADR is required before phase 4, and a security
review before phase 6.

### 4.5 "Disconnect after inactivity"

Default 30 minutes. After it, the remote session ends and auto-approve switches off. Pairing stays;
the phone reconnects with one tap, no new key.

### 4.6 Joining a running session (P1)

None of this exists: synced chats carry text but no turn id, steps, status or approval card, and no
route to attach to a running turn was found.

- The server keeps each Engineer turn's live state: turn id, steps, text, and status (running,
  waiting for approval, waiting at the computer, done, failed, stopped). Paired devices can follow
  it live and re-read it after reconnecting.
- Each session records its project, branch, computer and last command.
- **Reply:** a message from the phone goes into the same session. One turn runs at a time; a send
  while busy is refused with a clear message.
- **Approve:** held actions are readable by paired devices with their arguments, preview and risk.
  The approver's rules apply (4.4). So with terminal not allowed, the phone cannot approve even a
  command raised at the desk; it stays held for the desk.
- **Stop:** the phone can stop the running turn.
- Sessions started from the phone appear in the IDE's history, and the reverse.
- Only sessions of a computer the device is paired with.
- **Exception (added after approval; phone spec section 11.3; the phone spec session reports the
  owner approved it there):** cloud and no-code sessions have no computer, so pairing does not apply to
  them. Any of the owner's signed-in devices may follow and approve them, under today's
  confirmation rules; auto-approve does not apply. **The lock is checked on the computer a call
  would actually reach, not on the session's label:** an unpaired device can never reach a
  computer from such a session, including through today's "most recently connected computer"
  default.
- **In the IDE:** a banner "<device> is in this chat", messages and approvals from the phone
  labelled with the device, live progress, a working Stop, and the status bar remote item showing
  who is connected. The desk can always take over by typing or stopping.

**IDE closed, computer on:** the phone can still start and continue sessions through
`aura_hostd`; accepting a task needs the IDE. **Computer off or daemon offline:** history stays
readable, nothing runs, the phone says offline. Work meant for a computer never moves silently to
a cloud sandbox.

**Turns outlive their device (P3).** Today a streamed turn is cancelled when the app that sent it
disconnects (`with_keepalive`, `aura_core/api/v3.py:158-188`). It must become a server-run turn:

- Closing the IDE, locking the phone or losing the network does not stop it.
- A client that comes back follows the same turn from where it is.
- **Stop is an explicit request**, from any paired device or the desk, never a disconnect. Today's
  Stop buttons must change with it, and "stop all" must still reach every running turn.
- The turn keeps the origin and rules of whoever started or last approved it. So a desk-started
  turn can go on writing in a trusted folder (on its task branch) after the IDE closes; anything
  that needs a yes waits.
- Existing step, time and spend limits bound a turn nobody is watching.

**How long an approval waits:** a held action in an Engineer session stays valid **24 hours**;
Copilot holds stay at 1 hour (owner's answer, given in the phone spec session). Today a held chat
action expires after 1 hour (`confirmations.py:72`), so this is a change, and the longer window
belongs in the phase 4 ADR.

**Cloud sessions** ~~are for operator accounts only for now; customers see them greyed~~ are, from
2026-12-06 (owner; phone spec P6 superseded), open to staff and to paying customers (Pro, Team),
checked per request on the server. Their turns are server-run like any other here; the approval wait,
record retention and the customer sandbox gate are in **ADR-072** (Accepted 2026-12-06).

### 4.7 Projects (P2, O9)

One server record: name, description, code link (a folder on a computer, or a GitHub repo), its
sessions, its files. The phone spec defines the phone screens.

**Projects and today's "Engineer Projects" are linked, not one** (owner's answer, given in the
phone spec session). "Project" means the record above. Today's Engineer Projects (a task with a
written plan, approval, build and delivery; `/engineer-tasks`) are renamed **"Builds"** in every
UI. A build can optionally belong to a project and then takes its code link and files; builds
without a project keep working; planning, approval and delivery are unchanged. The build-to-project
link and its migration are the phone spec's (section 8, P9). Any "Projects" text for those tasks
that the desktop app shows takes the same rename; the desktop build does not route
`/engineer-tasks` today. Phase 5 should reuse that feature's alerts and approval waiting where it
can.

In the IDE (the designer drew none, so reuse the design's popover style):

- The composer's project chip lists projects with their linked folder, plus "New project" and
  "Open folder". Picking a folder-linked project opens that folder.
- A new desk chat takes the project linked to the open folder (the last used one if several), or
  none.
- History can be filtered by project; the chat menu has "Move to project"; the project's files can
  be listed.
- A GitHub-linked project is shown, but running it is a cloud session, which the IDE does not do.

### 4.8 Data the phone needs

| Need | Today | Required |
|---|---|---|
| Edit line counts | "Edited <path>"; no counts; the run record has no path | every file change (write, edit, multi-write, delete, rename) reports path, lines added and lines removed, live and on the stored run |
| Command output | live `step` events carry no output on success; kept in the run's `sandbox_transcript` | live events carry exit code and a size-capped tail; the run records which computer it ran on |
| Changed files and diffs | no HTTP route | for a conversation's agent task: list changed files, get one file's diff and content. Size-capped. Secret files never. Paired devices only. A clear "computer offline" answer. **No general file browsing.** |
| Undo | none | revert one change in an agent task, from a paired device or the IDE |
| Online status | one presence record per user; no per-device flag, no last seen | paired computers with name, online, last seen, Remote Control on, terminal allowed, "require approval" on, auto-approve state |
| Choosing a computer | `host_device_id` accepted; else the most recently connected | the phone always sends the computer it shows |
| Held actions | arguments only on the originating turn; `/approvals` has none | 4.6 |
| Pairing, auto-approve, live sessions | none | 4.3, 4.4, 4.6 |
| Projects | none; today's "Engineer Projects" become "Builds" (4.7) | 4.7 |

Approval itself stays `POST /chat` with `approval_ids`. Push alerts (needs approval, finished,
failed), their sending for held actions, push registration, quiet hours and "chat replies"
notifications belong to the phone spec; they hang off the turn states in 4.6, which this contract
provides. "Needs approval" must not be sent as if the phone can act when the action is waiting at
the computer or is a command with terminal not allowed.

## 5. Approaches considered

- **A, rebuild in place (chosen).** Restyle and extend the current IDE region by region, keeping
  its state, daemon clients and editor. Each phase ships something usable. Editor features the
  current package cannot do wait.
- **B, swap the editor first.** Richer editor sooner, but delays everything and risks the save,
  dirty-state and diagnostics behaviour already built.
- **C, new shell beside the old.** Old IDE untouched while building, but two to maintain and
  nothing visible until the end.
- **Dropped:** Monaco in a webview, or a VS Code fork. Discards the existing Flutter IDE.

## 6. Design by region

The existing breakpoint rules (`desktop_breakpoint.dart`) and floating panels stay.

### Title bar (new)

Custom bar: logo; File, Edit, Selection, View, Go, Run, Terminal, Help; "<file> — <folder> — AURA
AI IDE"; layout toggles, command search, window buttons. Needs one window-management package on
Windows and Linux (none is a dependency today). Menus are built from the same command list as the
palette (`desktop_commands.dart`), so a command is greyed or live in one place. Menus must work by
keyboard.

### Rail and sidebar

- Live: **Explorer**, **Source Control** (badge: changed files plus agent tasks).
- Greyed: Connectors, Test & Debug, Search, Remote Explorer, Extensions.
- The Settings gear at the foot stays (added by the running "reach Settings and sign-out" fix).
- Today's Go to File and Panel items move to the title bar search, shortcuts and View menu.
- Explorer: the project tree with the design's context menu. Outline and Timeline greyed.
- The computer connection panel (`host_panel.dart`) is reached from the status bar's remote button
  and from Settings.

### Editor

Tabs with unsaved dot and the design's context menu; breadcrumbs from the file path (no symbol part
without a language server); the empty-state logo and "Code with Agent Ctrl+L". Change markers,
minimap and multi-cursor commands are delivered only if the current editor package can do them
without risking saved content; otherwise greyed. Folding stays off (it can drop folded text on
save). Quick open and save behave as today.

### Chat (right)

- Titled "Chat"; it still talks only to the Engineer persona.
- Its own composer, replacing the reused phone one: project (4.7) and branch pickers, `@` mentions
  (file, folder, terminal output, git changes, problems), `/` actions (explain, fix, tests, docs,
  new, clear), model picker, stop button.
- History list grouped Today / Yesterday / Earlier, with search.
- Turn view: thinking time, tool rows with ticks and **+N −M** (4.8), code blocks with copy and
  Apply.
- Model picker: Fast, Balanced, Deep reasoning map to the existing `routing_policy` values
  `fastest`, `balanced`, `quality_first`. Greyed where the server has only one model pool, so it
  never pretends to change something.
- Chat menu items with no support today (export, share) are greyed.
- The phone-in-this-chat state is in 4.6.

**Accept all / Reject, and a gap to close first.** Engineer edits go to the conversation's git
worktree. Merge brings over only what was **committed** there, and nothing commits automatically:
only the model choosing `git_commit` does. Uncommitted edits show in no task diff, are not merged,
and are destroyed by Discard. So:

- `aura_hostd` commits each applied change on the task branch. These bookkeeping commits ask no
  approval and **run with git hooks disabled**, because a hook kept in the working tree could
  otherwise run agent-written code without a prompt.
- **Accept all** squash-merges the task. **Reject** reverts that turn's changes only. Discarding
  the whole task stays in Agent tasks, with its confirmation.

### Source Control

Today's commit box, staged and changed lists, fetch, pull, push, branch and merge, restyled, plus:

- **Graph** of branches, merges and tags. `aura_hostd`'s log must also return parent commits and
  refs (today: hash, author, date, subject).
- **Agent tasks** (was Control Center): view diff, merge, squash-merge, discard and conflicts. The
  daemon's task list is held in memory, so after a restart a task is missing until its chat touches
  it; it must be rebuilt from disk.

### Bottom panel

- Live: Terminal, Problems, Debug Console, **Output**. Greyed: Ports, Comments.
- Terminal gains several sessions, split, shell picker and the design's "more" menu. The daemon
  already keeps a map of sessions; confirm limits when planning.
- Debug Console keeps its own start controls and breakpoint list, so debugging still works with
  Test & Debug greyed. Run menu debugging items drive the same code.

### Status bar and popovers

Remote button (connection, pairing and who is connected), branch (picker), errors and warnings,
Ln/Col, spaces, encoding, language, tab settings, AURA (account menu), notifications. Update
notices appear in notifications and stay visible in the bar. Remote popover entries other than
computer connection are greyed.

### Approval prompts (missing from the design)

The design has no way to approve a command before it runs. Keep today's two, restyled: the inline
card in chat with risk label and command or diff preview, and the status bar "N approvals" item
with its dialog for actions queued at the computer. Phone requests waiting for a local yes (O8)
appear in the same dialog, marked with the device's name, and expire into a refusal.

### Settings, account, sign-in

- Settings opens as an editor tab with the design's categories and search: Commonly Used, Text
  Editor, Workbench, Window, Features, Agent, **Remote Control**, Extensions (greyed). Only
  settings that really do something are live.
- An added **Account** category links to the existing screens: profile, appearance, plan,
  workspaces, sign-in methods, two-step, server, approvals, Engineer preferences, computer daemon,
  sign out. They take the Engineer theme in the desktop app (O2).
- The design has no sign-in screen. The existing browser sign-in stays, in the Engineer theme.
- A separate session is fixing "the IDE cannot reach Settings or sign-out" (`7a1d046b`, with
  uncommitted additions, on `Anas/heuristic-carson-d59810`). This work starts **after** it merges
  and keeps its gear, "Open Settings" command and route list.

### Settings > Remote Control

As designed: Enable Remote Control; "Connect your phone" with key field and status; connected
device card with platform, connected time, masked key, Disconnect and "Change key"; "Require
approval for each action"; "Allow terminal commands from phone"; "Disconnect after inactivity".
This spec adds: one card per paired device; "Change key" means unpair and enter a new key; an
auto-approve notice with a switch-off button; "Control another computer"; and a link to the shared
folders. The three switches are stored in the daemon's local configuration and can be changed only
from this computer.

### Greyed items

Visible, not actionable, announced as unavailable to screen readers, with a "Not available yet"
tooltip. This includes menu and popover entries that would start a greyed feature.

## 7. Changes outside the desktop UI

- **`aura_hostd`:** git log with parents and refs; task-branch commits with hooks off, revert, and
  task discovery from disk; read-only file tools for remote tasks; pairing redemption; new settings
  set only through the loopback server; refuse remote shell commands when terminal is off; queue
  remote actions locally when required (today a remote task never queues, by ADR-011); receive
  auto-approval as something **distinct** from a person's `confirmed`, so the daemon applies the
  4.4 limits it can check itself; serve changed files, diffs and revert over its backend
  connection.
- **`aura_backend`:** pairing issue, list, unpair and enforcement; per-computer presence and last
  seen; **server-run turns** with explicit stop and re-attach; taint recorded **by source** (O6); auto-approve state and its use in the tool policy; the
  read-only tools; live turn state, session record and held-action previews; projects; line counts,
  paths and output; the file and diff routes. Schema changes are Alembic migrations with working
  downgrades.
- **Privacy:** synced chat text is encrypted by the client today. Server-held live turn state is
  readable by the server; the ADR must set what is stored and for how long.
- **Compatibility:** an older daemon or app must fail closed (ask, or refuse remote control), never
  open.

## 8. Relationship to earlier decisions

- **2026-11-17 client design refresh** (one indigo brand): amend it with an exception for the
  desktop app and the phone Engineer tab. Its "no new Flutter packages" line applied to that work;
  this adds a window package.
- **ADR-011 WP8 amendment and D-10, D-10b, D-10c:** pairing strengthens them; auto-approve, silent
  reads and local queueing change them.
- **ADR-006** (taint): unchanged except for auto-approve as in O6.
- One new ADR before phase 4 covers all of the above. The hard denylist is unchanged.

## 9. Phases

Each phase is its own plan and pull request, and ships a working IDE.

| Phase | Content | Needs |
|---|---|---|
| 1 | Theme, title bar and menus, rail, status bar, panels, greyed items, Settings tab and Account, Agent tasks into Source Control, screens saved to the repo | the Settings fix merged |
| 2 | Chat panel, task-branch commits, Accept and Reject | 4.8 line counts for +N −M |
| 3 | Git graph, editor chrome, several terminals | daemon git log |
| 4 | Remote Control: pairing, switches, inactivity, read-only tools | new ADR |
| 5 | Server-run turns, joining sessions, and projects | phase 4 |
| 6 | Phone auto-approve | phases 2, 4, 5; security review |
| D (alongside 2–5) | Phone data: counts, output, files and diffs, undo, online status | files, diffs and undo need phase 4 |

Phases 2, 5 and 6 are the large ones; expect each to split when planned. For the phone: screens can
be built on today's remote control, but file reading needs phase 4 and joining needs phase 5.

## 10. Evidence required

"Built" is not "done" in this repository.

- Every phase: `flutter analyze` and `flutter test` counts quoted; `dart test` for daemon changes;
  `pytest` and the legacy suite for backend changes.
- Phases 1–3: screenshots on Windows and Linux beside the design, in light and dark, at the desktop
  breakpoints, in English and Arabic (code areas stay left-to-right).
- Phases 4–6: tests that each row of the 4.4 table and each auto-approve limit holds, including an
  unpaired device, a second computer's desktop app, each taint source, a git hook in the working
  tree and an old daemon; and a live check with a real phone and computer, written up in
  `docs/reports/`. Without it the phase is built, not proven.
- All new text goes in both `app_en.arb` and `app_ar.arb`.

## 11. Risks

- **Linking "the IDE on this computer" to its daemon** (4.3) is the hardest part of phase 4: today
  the app's device is not linked to the daemon's.
- Phase 5 is new server machinery with no starting point in the code, and server-run turns change
  how every Engineer chat streams and stops.
- A custom title bar behaves differently across Windows and Linux window managers.
- The current editor package may not support several drawn editor features.
- Auto-approve may still prompt often, since running tests (a shell command) ends it for that chat.
- Client CI has been unreliable; run the suites locally and say which were run.

## 12. This spec's own calls (please check)

1. Light palette and text values, and Inter.
2. A window-management package for the title bar.
3. Reading files from the phone no longer prompts (new read-only tools), **even with "Require
   approval for each action" on**, which therefore covers changes and commands, not reads;
   "terminal" means shell commands only.
4. Auto-approve only on agent-task worktrees; only the new read tools are exempt under O6.
5. The daemon commits each change on the task branch with hooks off; Accept squashes; Reject
   reverts one turn.
6. The lock covers other computers' desktop apps and the web app; "Control another computer".
7. Several paired devices per computer; "Change key" means unpair and re-enter.
8. Inactivity ends the session and auto-approve, not the pairing.
9. The phone reads only files changed in a conversation's task.
10. One turn at a time per session; a phone cannot approve a command when terminal is off.
11. The IDE's phone-in-chat banner, and the project picker's shape.
12. Both approval prompts kept; Account lives under Settings; the rail gear stays.
13. Model picker mapping, greyed when there is one pool.
14. Debugging stays reachable through the Debug Console.
15. The phase order, with auto-approve last.

## 13. Still undecided

- Whether Connectors (only GitHub has a user-facing backend today) and Test & Debug are specced
  next, and when.
- The phone's cloud sessions and GitHub tasks beyond what is said here (phone spec).

## Left to the builder

Window package choice, widget structure, graph drawing, storage of pairings, presence and live turn
state, exact size caps and expiry times other than those stated, and route names.
