# AURA client UX modernization: Phase 0 audit

Checked against `main` at `b0bea58` on 2026-12-11, by reading the code. Nothing here was measured on a
device: no screen-reader output, no performance figures and no live backend were observed. Where a
row says EXISTS it means the code is there, not that it was proven live.

## 1. What this changes in the plan

Four findings change the plan before any design work starts:

1. **The backend is richer than the plan assumes.** `/chat/stream` already sends `step`, `critic`,
   `budget`, `context_pressure`, `stuck`, `redirected`, `pause_timeout`, `actions` and `tool_calls`
   frames as well as the six the plan names. A live execution timeline can be built from observed
   events, with no inferred progress.
2. **The client already has most Priority 1 pieces, scattered.** A token-based design system
   (`core/design_system`, four palettes, spacing/radius/elevation/motion tokens), a chat sidebar with
   search, rename, pin, archive, checkpoint and export, an in-chat approval card with risk flags and
   diff previews, a step log, and a full desktop IDE shell (explorer, git, terminal, editor) driven
   by the local `aura_hostd` daemon. The work is mostly unifying and surfacing, not building.
3. **Turn status is not synced between devices.** `SyncPayloads.message` sends no `turn_id` or
   `turn_meta`, so steps, held calls, usage, `interrupted` and degraded reasons exist only on the
   device that ran the turn. Any "session status" another device shows is therefore partial. This is
   the main blocker for cross-device continuity of execution state.
4. **The server cannot search conversations** (titles and messages are client-encrypted; this is by
   design, `api/chats.py:11-13`). Session search must stay on the device.

Two items from the plan need correcting:

- **The trust-channel issue is closed.** `03-turn-pipeline.md` §3.3 records KAN-101: the running
  summary now travels on `DATA`, nonce-fenced (`context/engine.py:582`), taint is stored with
  history and OR-ed into the next turn (`kernel.py:1818`), with tests
  (`tests/unit/test_history_summary_taint.py`). No separate remediation is needed; the UI must still
  never claim that untrusted context is isolated.
- **The console has 25 pages, not 11.** 15 top-level pages and 10 Settings tabs, plus `/login` and
  `/step-up/callback`. The sidebar has 13 entries (`aura_admin/src/lib/nav.ts`). `CLAUDE.md` (12) and
  `docs/architecture/diagrams/01-system-context.md` (11) are out of date.

Still true from the plan: Phase J server workspaces are **built, not proven** (production runs with
`AURA_SANDBOX_ENABLED=false`); the UI must not present them as production-verified.

## 2. Screen inventory: `aura_client`

One `GoRouter` in `core/routing/router.dart:835-1110`. Landing route is `/ide` on Windows/Linux
desktop and `/chat` everywhere else. Guards send signed-out users to `/login` and un-onboarded users
to `/onboarding`; unreachable routes fall back to the landing route.

**Shells.** `ShellLayout` (bottom `NavigationBar` under 768 px, `NavigationRail` above, extended at
1100 px; web adds a readable 840 px column and `AuraMasterDetail` for You pages) and
`DesktopShell` (title bar menus, activity bar, sidebar, editor, agent panel, bottom panel, status bar;
breakpoints 900 / 1280 px).

**Tabs.** Mobile and web: Copilot (`/chat`), Engineer (`/engineer-history`), You (`/you`). Desktop:
Desktop IDE (`/ide`), You.

| Area | Routes |
|---|---|
| Chat | `/chat`, `/voice` (not on web) |
| You and account | `/you`, `/profile`, `/appearance`, `/plan`, `/approvals`, `/sign-in-methods`, `/two-step`, `/invite`, `/team-chats[/:sid]`, `/workspaces/:id`, `/server-environment`, `/desktop-devices` |
| Your AURA | `/knowledge`, `/knowledge/graph`, `/memory`, `/automations`, `/custom-agents`, `/feedback`, `/analytics`, `/models` |
| Engineer | `/engineer-history`, `/engineer-session/:id`, `/engineer-cloud-session/:id`, `/engineer-cloud-files/:id`, `/engineer-file`, `/engineer-remote-control`, `/engineer-projects[/:link/:project]`, `/engineer-remote-session/:id`, `/engineer-notifications`, `/engineer-activity`, `/engineer-workspaces`, `/engineer-tasks[/new\|/describe\|/:id]`, `/engineer-runs`, `/engineer-subtasks`, `/usage`, `/github-connect`, `/engineer-daemon[/browse]`, `/engineer-preferences` |
| Desktop IDE | `/ide`, `/ide/workspace` |
| Auth | `/login`, `/desktop-sign-in`, `/onboarding` |

**Unreachable or dead ends** (code exists, no way in):

| Item | Why |
|---|---|
| `HomePage`, `LifeHubPage`, `TasksPage`, `CalendarPage`, `FinancePage`, `HealthPage` | `/home`, `/today`, `/life` redirect to the landing route |
| `/projects`, `/goals` | Only linked from the unreachable `LifeHubPage` |
| `/ide/workspace` | Nothing navigates to it |
| Notification bell | Mounted only in the unreachable `HomePage` |
| Command palette task and event results | Point at `/life?type=…`, which redirects away |

## 3. Screen states

There is no connectivity monitoring (`connectivity_plus` is not a dependency) and no global offline
banner. "Offline" appears only through `AuraFailureView`'s unreachable tone (about 46 files), the
parked-outbox `SyncAlertBanner`, the chat sync pill, and screen-specific host or router checks.
Loading is almost always a bare spinner (102 `CircularProgressIndicator` uses against 11 skeleton
uses).

| Gap | Screens |
|---|---|
| No error state | LinkedAccountsPage, TwoStepPage, InviteAcceptPage, HostFileBrowserPage, ModelManagerPage |
| Error only as a snackbar or plain text | Automations tabs, HostDaemonPage, NewProjectPage, BackendEnvironmentPage |
| Error shown as empty | KnowledgeGraphPage |
| No loading state | ModelManagerPage, LiveVoicePage |
| No empty state | GithubConnectionPage, EngineerNotificationsPage, PlanPage |

Admin console: every page has a skeleton, an `<Alert>` error and an i18n empty message, except
`/users` (no skeleton). No page has a route-level `error.tsx` or `loading.tsx`.

## 4. Feature parity matrix (against the Claude Code benchmark)

| Benchmark pattern | AURA today | Verdict |
|---|---|---|
| Session sidebar | `ChatSidebar`: new, title search, pinned, sessions, collapsed archive, rename/pin/archive/checkpoint/export/delete with undo | PARTIAL: no status grouping or filter |
| Status-grouped sessions | Only the Engineer home sorts by derived status (needs approval, running, done, failed, stopped) | PARTIAL |
| Parallel sessions | One stream per conversation is supported (`streamingMessagesProvider`) | EXISTS (no overview) |
| Project overview | No conversation-to-project link in data | MISSING (needs backend field) |
| Agent view | Run history, tasks, subtasks, activity pages exist separately under Engineer | PARTIAL: no single overview |
| Workspace panes | Desktop IDE has resizable panels; chat has none | PARTIAL |
| Live tool activity | `StepLogPanel`, `ToolCallChips`, loop notes in chat | PARTIAL: not expandable cards, no view modes |
| Approval interface | `EngineerConfirmationCard` with risk flags, previews, per-call selection; server-held banner; approvals ledger page | EXISTS |
| Diff viewer | `SandboxDiffView` (line colouring) in approval cards, git panel, cloud files | PARTIAL: no side-by-side, no file tree |
| Preview | Task artifact ZIP only | MISSING |
| View modes | None | MISSING |
| Context monitoring | `usage` parsed and stored, never shown; `context_pressure` frames shown only as loop notes | PARTIAL |
| Cross-device continuity | Messages, titles, pins, archive sync; turn meta does not | PARTIAL |
| Composer | Multiline, Enter to send, images (capability-gated), voice transcription, model chip, options, stop | PARTIAL: no queued messages, prompt history, drag and drop, slash menu outside the IDE |
| Markdown and code | `flutter_markdown`, code blocks with copy and language label | PARTIAL: no syntax highlighting in chat, links not tappable, citations are plain pills |
| Keyboard shortcuts | IDE has a full set and a command palette; app has Ctrl/Cmd+K palette | PARTIAL: no shortcut reference |

## 5. SSE event handling (`core/ai/online_agents/sse_agent_client.dart`, `chat_repository.dart:1117-1279`)

| Frame | Required | Client today |
|---|---|---|
| `citations` | Show sources before the first token | Handled, replaces the list; shown as plain pills |
| `token` | Append | Handled, appends |
| `revision` | Replace the streamed text | Handled correctly, replaces (`displayText = event.text`) |
| `error` with `post_hoc` | Withdraw shown text | Handled, clears text and marks the turn withheld |
| `done` | Finalize, show usage and `degraded_reasons` | Handled; degraded reasons shown as one note; **usage never shown**; `model`, `provider`, `tools`, `vision` not parsed |
| `pending_tool_calls` (field of `done`) | Show approvals | Handled, approval card |
| `step`, `tool_calls`, `actions`, loop frames | Not in the plan | Handled |

Defects found: the parser keeps only the last `data:` line of a frame (SSE allows several) and does
not handle `\r\n`; the cloud-session page appends a non-post-hoc `error` message into the reply
text; `retryable` is parsed but unused. `docs/guides/api-reference.md` leaves
`private_context_skipped` out of the `degraded_reasons` list.

## 6. API capability matrix (what a client can actually call)

All under `/api/v3`.

| Capability | Endpoints | Verdict |
|---|---|---|
| Streamed turn | `POST /chat/stream`; detached runs with replay behind `AURA_SERVER_RUN_TURNS_ENABLED` (`/chat/runs/{id}`, `/events`, `/stop`) | EXISTS |
| Session list and edits | `GET/POST /chats`, `GET/PATCH/DELETE /chats/{id}`, `/chats/{id}/messages` (ciphertext). **Not used by the client**, which builds its list from Drift | EXISTS |
| Sync | `GET/POST /sync` (cursor, pages, per-row conflict results); `conversations` row has `title_enc, pinned, archived`, no status | EXISTS |
| Session status | No field anywhere; must be derived from the latest turn | MISSING |
| Conversation search | None, by design | MISSING |
| Agent runs | `GET /agents/runs`, `/{id}`, `/status`, `/logs?after_seq`, `POST /cancel`, `/search`, `/timeline` | EXISTS (poll only) |
| Task queue | `/agents/tasks` with approve, plan approve/feedback/reject, retry, artifact | EXISTS (poll only) |
| Approvals | `GET /approvals`, `GET /approvals/{id}`, `POST /approvals/{id}/reject`; approve by re-sending the turn with `approval_ids` | EXISTS (deliberate shape) |
| Server workspaces | `GET/POST/DELETE /engineering/workspaces`, start/stop/restart/stats | EXISTS, built not proven |
| Changed files, diff, content, undo | `/cloud/sessions/{sid}/files[...]` (flag-gated), `/remote/sessions/{sid}/files[...]`, `/engineering/runs/{id}/file` | PARTIAL: changed files only |
| Directory browse, git status, terminal, test runner over HTTP | None. Commands run only as agent tools inside a turn; `WS /host/agent` is daemon-only | MISSING |
| Local files, git, terminal | Through the local `aura_hostd` control server (loopback only): `/list`, `/read`, `/git/*`, `/terminal` WebSocket, `/approvals` | EXISTS on desktop only |
| Usage | `done.usage`, `GET /turns/{id}/usage`, `/usage/summary`, `/me/usage` | EXISTS |
| Context size | Not in `done`; only agentic `budget` and `context_pressure` frames, and `context_window` from `GET /models` | PARTIAL |
| Models, personas | `GET /models`, `/me/model-settings`, `GET /agents`, `/capabilities` | EXISTS |
| Team workspaces | `/workspaces` (members, invites, plan); `X-Aura-Workspace` header does not scope `/chats` or `/sync` | EXISTS |
| Projects for conversations | No `project_id` on conversations or messages | MISSING |

Consequence for the plan: the Engineer workspace (Feature 6) can show local files, git and a
terminal on desktop through the daemon, and changed files plus diffs for cloud and remote sessions.
A browsable server workspace, a git overview of a server workspace, and a terminal on web or mobile
each need a new, explicitly approved backend integration. They must not be simulated.

## 7. `aura_admin` and `aura_hostd`

**Console.** Next.js 16, React 19, Tailwind v4. Tokens live in `app/globals.css` and are copied by
hand from the Flutter palette; they have already drifted (light `--muted` is `#475569`, the app's
`textSecondary` is `#334155`). Dark by default, light only through `prefers-color-scheme`, no toggle.
English and Arabic with RTL. Shared UI kit in `src/components/ui`. Tests: 23 Playwright e2e specs
against a mock gateway and 6 unit specs on the Playwright runner. No `typecheck` script.

**Daemon.** CLI with `auth set-token|pair|unpair`, `grant|revoke|trust|untrust`, `roots`, `run`.
Reconnects with jittered backoff up to 30 s; close code 4401 stops and asks to pair again. A loopback
control server reports `authenticated`, `backend_connected`, `credentials_rejected`,
`last_close_code`. About 60 stable error codes, translated by the app
(`core/hostd/hostd_error_codes.dart`). The app's status bar and daemon page already show Not
running, Not paired, Connected, Reconnecting, Repair required and Paired to another server. No log
file is written. `aura_hostd/README.md`'s status section is stale (PTY, approval queue and pairing
all exist).

## 8. Prioritized backlog

Priority 1 (foundation):

| ID | Item | Needs backend? |
|---|---|---|
| UX-01 | One token source for Flutter and the console, generated, with a drift test | No |
| UX-02 | Session sidebar grouped by real status (Working, Needs attention, Completed, Failed, Archived) with a status filter | No |
| UX-03 | Workspace shell for wide windows: sidebar, conversation, collapsible session inspector (overview, activity, usage) | No |
| UX-04 | Show `done.usage` and degraded reasons in the inspector | No |
| UX-05 | Fix the SSE parser (multi-line `data:`, `\r\n`) and the cloud-session error append | No |
| UX-06 | Execution timeline from `step` and loop frames, with Summary / Normal / Detailed view modes | No |
| UX-07 | Approval center: one list of held calls across sessions, using `GET /approvals?status=pending` plus local held turns | No |
| UX-08 | Error states for the five screens without one; skeletons in place of bare spinners on lists | No |

Priority 2:

| ID | Item | Needs backend? |
|---|---|---|
| UX-09 | Agent activity center joining runs, tasks and subtasks | No |
| UX-10 | Syntax highlighting, tappable links (with the same gating as images), citation cards in chat | No |
| UX-11 | Composer: prompt history, queued message, drag and drop, slash menu outside the IDE | No |
| UX-12 | Engineer workspace on desktop through the daemon; changed-file tree and side-by-side diff for cloud and remote sessions | No |
| UX-13 | Sync turn status between devices (`turn_id`, a bounded `turn_meta` summary) | Yes: sync payload change |
| UX-14 | Keyboard shortcut reference and app-wide shortcuts | No |

Priority 3:

| ID | Item | Needs backend? |
|---|---|---|
| UX-15 | Reconnect the dead routes (Projects, Goals, notification bell) or remove them | Decision |
| UX-16 | Connectivity monitoring and one offline banner | No |
| UX-17 | Console: route-level error boundaries, `/users` skeleton, theme toggle, shared components from the token source | No |
| UX-18 | Conversation-to-project grouping | Yes: `project_id` on conversations |
| UX-19 | Server workspace browse, git and terminal APIs | Yes: new approved integration |
| UX-20 | Docs drift: console page count, hostd README status, `private_context_skipped` | No |

## 9. Baseline metrics to record before Phase 2

None of the plan's UX metrics (time to start or resume a session, approval comprehension, streaming
failure rate, navigation performance) can be measured from the code. They need either usability
sessions or client telemetry, which the app does not collect today (`/analytics` counts only
on-device events). Recording them is a Phase 7 prerequisite, not something this audit can supply.
