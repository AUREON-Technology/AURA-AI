# AURA AI IDE designs: shared findings (2026-12-04)

Input for two specs: the desktop IDE and the phone Engineer tab. Findings come from viewing the
designs and from reading and searching the code. **Nothing was run.** Verify before relying on a
claim. Design colours are sampled from screenshots, so they are close, not exact.

## Sources

- Desktop IDE design (20 screens): https://claude.ai/artifact/4gYHsw9Zmzd1AjMgb47iU7
- Designer's chat with the requirements: https://claude.ai/share/8dea4f5a-747d-43b7-b041-2bb77276eeeb
- Phone design (11 screens): https://claude.ai/artifact/25bu3DQsaT5aFgEBXUR82w
- Both artifacts open in the Browser pane without signing in; the play button steps through screens.
- Screenshots already taken are in
  `C:\Users\HP\.claude\projects\E--AURA-AI--claude-worktrees-determined-ritchie-b927f2\d9b17ca2-ee57-40eb-a7f2-aeda982a8f2d\tool-results\`,
  each named `mcp-Claude_Browser-blob-<id>.jpg`.

| Phone screen | id |
|---|---|
| Home | 1796414561046-gm8rkp |
| Sidebar drawer | 1796414578878-rfpe1v |
| Chats | 1796414578879-gy2qbu |
| Projects | 1796414578879-embv5t |
| Code sessions | 1796414604690-pmh528 |
| Code session chat | 1796414604690-dfp4no |
| File view (changes) | 1796414604690-e2viyp |
| Settings | 1796414604691-wrwxqf |
| Appearance | 1796414604691-8uxrr9 |
| Connected desktops | 1796414604691-8chfac |
| Notifications | 1796414604691-pc0dph |

| Desktop screen | id |
|---|---|
| Main window | 1796415481982-kjzy5u |
| File Explorer (small) | 1796415481982-hjtg9x |
| Search, greyed | 1796415481982-hxjdou |
| Git with graph (small) | 1796415481982-cjby5c |
| Test & Debug | 1796415481982-rkk2ua |
| Remote Explorer, greyed | 1796415481982-aknykq |
| Editor with file open | 1796415507990-tvww5n |
| Menus | 1796415507990-po4vs1 |
| Bottom panels | 1796415507990-6sttd7 |
| Agent conversation | 1796415507990-9kn1nu |
| Agent history | 1796415507990-k6lmna |
| Agent popovers | 1796415507990-p7nqmv |
| Status bar popovers | 1796415507990-wvzndu |
| Title bar popovers | 1796415522127-sg0nid |
| Settings | 1796415522127-r07eg9 |
| Connectors | 1796415522127-3d2el3 |
| Remote Control, not connected | 1796415522127-eb0xwg |
| Remote Control, connected | 1796415531845-mnbrvs |
| Old Testing screen (leftover) | 1796415531845-8ra2n7 |

The greyed Extensions screen was not opened.

## What the user has decided

- The phone design applies to the **Engineer tab only**. Copilot and You stay as they are.
- Spec the desktop IDE and the phone Engineer tab **in parallel, in separate sessions**.

## Earlier approved spec that this conflicts with

`docs/superpowers/specs/2026-11-17-client-design-refresh-design.md` (approved): one shared brand
(indigo to violet, Inter) across the app and the operator console. Both new designs use other
palettes. Whether these designs replace that decision is **not yet decided by the user**.

## Designer's requirements (from the shared chat)

- Product name AURA AI IDE with its logo.
- Working now: Chat (right); File Explorer, Git, Connectors, Test & Debug (left); Terminal,
  Problems, Debug Console (bottom); Editor (centre). Everything else stays visible but greyed.
- Git screen has a graph of branches, merges and tags.
- Settings has Remote Control: pair a phone with a key shown on the phone and typed into the IDE.
  Separate from Remote Explorer.

## Shared contract: the two designs disagree

| Topic | Desktop design | Phone design |
|---|---|---|
| Colours | neutral grey `#181818`/`#1E1E1E`, blue `#3170DC` | navy `#0C1220`/`#121A2D`, light blue `#6EA8FC`, 5 accent choices |
| Pairing key | `XXXX-XXXX-XXXX` | `A7K-92X`, expires in 10 minutes |
| Name | "Remote Control" | "Connected desktops"; says choose "Pair mobile" on desktop |
| Approvals | "Require approval for each action" asks in the IDE; terminal from phone off by default | approve on the phone; "Ask before running commands"; "Auto-approve file edits" |
| Extras | disconnect after inactivity; one phone shown | several desktops; quiet hours and notification toggles |

- Today pairing runs the other way: the computer shows the code and a signed-in app approves it
  (`POST /api/v3/auth/desktop/pair/start|approve|poll`, 10 minute lifetime).
- The daemon requires confirmation for every remote command or write
  (`aura_hostd/lib/src/task_handler.dart`, about lines 337-355). "Auto-approve file edits"
  contradicts that. Recommendation: do not build it. **Not yet decided by the user.**
- Palette and approval rule are **not yet decided by the user**.
- Today both apps use a purple-black/indigo theme (`aura_client/lib/core/design_system/aura_palette.dart`)
  and `typography.dart` uses the Outfit font.

## Desktop IDE today (`aura_client/lib/desktop/`)

- Native title bar, no menus. Rail: Explorer, Go to File, Source Control, Agents, Control Center, Panel.
- Git panel: fetch/pull/push, merge, branch, commit, staged/unstaged, flat history list. No graph.
- No connectors panel, no test explorer, no breadcrumbs or minimap. A DAP debug client and debug
  console exist (`debug/`).
- Agent panel reuses the phone chat composer (`agent/agent_panel.dart`, `ChatComposer(isMobile: true)`):
  no `@` mentions, `/` commands or model picker.
- Bottom: Terminal, Output, Problems, Debug Console; one terminal session.
- Format, go-to-definition, references and rename throw `UnimplementedError`.
- No button or command in the IDE reaches Settings or sign-out. A separate session is fixing that.
- Design gaps: no sign-in, account, plan or sign-out; no prompt to approve a command before it runs;
  menus and pop-ups still offer greyed features; no place for today's Control Center.

## Phone Engineer tab today

- Tabs: Copilot, Engineer (`/engineer-history`), You (`core/routing/router.dart`).
- A code session is chat with the Engineer persona. `EngineerConfirmationCard` has a risk label,
  per-call checkboxes and a command or diff preview; keep those.
- Engineer also runs cloud workspaces and GitHub tasks, which the design does not show. Proposed:
  keep them. **Not yet confirmed.**
- Connected devices: list and revoke only, no online status, no phone-side pairing screen.
- The client never calls `/api/v3/me/notification-settings` and never registers for push.

## Backend gaps

- Edit tools return only "Edited <path>"; no added/removed line counts. `EngineerRun` has no path field.
- Command output and diffs are stored in `EngineerRun.sandbox_transcript`
  (`GET /api/v3/engineering/runs`). Successful live `step` events carry no output.
- No route found that lets the phone read a file or its diff.
- No per-device online flag; no quiet hours; no "chat replies" notification kind.
- Exists: `/api/v3/approvals` (approval is `POST /chat` with `approval_ids`), `/agents/tasks`,
  `/runtime/status`, `/agents/stop-all`, push device registration.
