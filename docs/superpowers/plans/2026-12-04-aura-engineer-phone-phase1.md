# Phone Engineer tab, Phase 1: new look, sessions and session page. Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Engineer tab becomes a list of code sessions with its own session page and new-session sheet, in the new colours, with nothing that works today lost.

**Architecture:** Client only. The chat engine stops assuming one app-wide conversation: streaming state, pending actions and pending images are keyed by conversation, and the chat widgets take a conversation id. The Engineer tab then shows its own session page on that engine without touching Copilot's open chat or persona.

**Tech Stack:** Flutter 3.44.6 (CI pin), Riverpod, go_router, Drift, `flutter_test`.

**Spec:** `docs/superpowers/specs/2026-12-04-aura-engineer-phone-redesign-design.md` (phase 1 of section 9; sections 6.1 to 6.3 and 7). Colours and names: section 4 of `2026-12-04-aura-desktop-ide-redesign-design.md`.

## Global Constraints

- Commands run from `aura_client/`. `flutter` is at `E:\Flutter\flutter\bin`.
- No backend, daemon or database schema change.
- Engineer screens use `AuraPalette.engineerLight` / `engineerDark`. No hex literals in widgets.
- Opening or using an Engineer session never changes `activeConversationIdProvider` or `activeAgentIdProvider`.
- A control that cannot work yet is greyed with the tooltip "Not available yet". Nothing looks live and does nothing.
- Nothing the tab does today is removed without another way to reach it.
- Every new string goes in `lib/l10n/app_en.arb` and `app_ar.arb`, then `flutter gen-l10n`; generated files are committed. Code and paths stay left to right.
- Status is never shown by colour alone.
- Projects are not shown in this phase.

## Before Task 1

- [ ] **Needed before Tasks 3, 6, 7 and 8** (Tasks 1, 2, 4 and 5 can go first): desktop phase 1 Task 2 (Engineer palette and theme) and Task 3 (`AuraUnavailable`) are merged into `main` (`2026-12-04-aura-ide-phase1-frame-and-theme.md`). **Stop at Task 3 if they are not**: do not create a second palette. This needs `AuraPalette.engineerLight` / `engineerDark`, `AuraThemeV2.engineerLight` / `engineerDark`, `AuraUnavailable` and `l10n.ideNotAvailableYet`.
- [ ] Branch from the current `main`.
- [ ] `flutter pub get`, `dart run build_runner build --delete-conflicting-outputs`, `flutter analyze`, `flutter test`. Record the baseline counts. Report failures that already exist; do not fix them here.

## Review Focus

1. Sending in an Engineer session leaves Copilot's open chat, persona, attached images and suggested actions as they were. (Tasks 1, 2, 7)
2. Two replies streaming at once: each lands in its own chat, and Stop stops only its own. (Task 1)
3. A session this phone did not run: its first reply never goes silently to the remembered folder. (Task 7)
4. A held call older than the server's one-hour window does not show as "Needs approval". (Task 4)
5. A link to `/engineer-session/:id` on an account without the Engineer shows the locked state, not a composer. (Task 7)

Also watch: the server may refuse a second reply running at once (its per-person generation limit). That refusal must appear in the chat that sent it, with the message kept.

## File Structure

| File (under `aura_client/`) | Responsibility |
|---|---|
| `lib/features/chat/data/chat_repository.dart` | Per-conversation streaming, pending actions |
| `lib/core/ai/vision/chat_images.dart` | Pending images per conversation |
| `lib/core/design_system/engineer_theme.dart` (new) | Wraps a screen in the Engineer theme |
| `lib/features/engineering/data/engineer_sessions.dart` (new) | Session summaries and their status |
| `lib/features/engineering/presentation/engineer_activity_page.dart` (new) | Today's tool-run list |
| `lib/features/engineering/presentation/engineer_workspaces_page.dart` (new) | Cloud workspaces |
| `lib/features/engineering/presentation/engineer_home_page.dart` (replaces `engineer_history_page.dart`) | Sessions list and menu |
| `lib/features/engineering/presentation/engineer_session_page.dart` (new) | One session |
| `lib/features/engineering/presentation/new_session_sheet.dart` (new) | Start a session |
| `lib/core/routing/router.dart` | Routes, theme, shell rules |

---

### Task 1: One reply in flight per conversation, not per app

**Files:**
- Modify: `lib/features/chat/data/chat_repository.dart`, `lib/features/chat/presentation/chat_view_model.dart`, `chat_page.dart`, `widgets/chat_composer.dart`, `widgets/message_bubble.dart`, `widgets/engineer_confirmation_card.dart`, `lib/desktop/agent/agent_panel.dart`, `lib/features/voice_live/presentation/live_voice_view_model.dart` (only if it reads the changed names)
- Test: `test/chat_parallel_turns_test.dart` (new); update existing tests that name `streamingMessageIdProvider`

**Interfaces:**
- Produces: `final streamingMessagesProvider = NotifierProvider<StreamingMessages, Map<String, String>>` (conversation id to assistant message id), with `void start(String conversationId, String messageId)` and `void finish(String conversationId, String messageId)`.
- Produces: `final streamingMessageIdProvider = Provider.family<String?, String>` (by conversation id).
- Produces: `void ChatRepository.stopStreaming(String conversationId)`.
- Produces: `ChatUiState.sendingIn` (`Set<String>`, replaces `sendInFlight`); `bool composerLocked(String conversationId, {required bool isStreaming})`; `bool canSend(String text, {required String conversationId, required bool isStreaming, bool hasImages = false})`.

- [ ] **Step 1: Failing tests**, with a fake SSE client whose streams the test controls:

```dart
test('a reply streaming in one chat does not block a send in another', ...);
// send in 'a' (stream left open); sendChatMessage in 'b' returns true.
test('a second send in the same chat is still refused', ...);
test('stopStreaming stops only its own chat', ...);
// stop 'a'; 'b' keeps receiving tokens and ends unmarked, 'a' is marked interrupted.
test('tokens land in the chat that asked, with two streams interleaved', ...);
testWidgets("another chat's reply leaves this composer enabled and showing Send", ...);
```

- [ ] **Step 2:** `flutter test test/chat_parallel_turns_test.dart`. Expected: FAIL.
- [ ] **Step 3: Implement.** `_activeStream` becomes a map by conversation id; `_stoppedMessageId`, `_claimingSend` and `_retrying` become sets. Every in-flight gate (`sendChatMessage`, `retryLastFailedTurn`, `confirmPendingCalls`, `approveServerHeld`) checks its own conversation.
- [ ] **Step 4:** Run the new file, then `flutter test`. Expected: PASS, no fewer tests than the baseline plus the new ones.
- [ ] **Step 5:** Commit: `git commit -am "refactor(client): one reply in flight per conversation"` (add the new file first).

### Task 2: The chat widgets work on a named conversation

**Files:**
- Modify: `lib/features/chat/presentation/chat_view_model.dart`, `chat_page.dart`, `widgets/chat_composer.dart`, `widgets/chat_image_attachments.dart`, `widgets/engineer_confirmation_card.dart`, `widgets/message_bubble.dart`, `widgets/pending_actions_card.dart`, `widgets/server_approvals_banner.dart`, `lib/core/ai/vision/chat_images.dart`, `lib/features/chat/data/chat_repository.dart` (pending actions), `lib/features/workspaces/presentation/share_with_team_button.dart`, `lib/desktop/agent/agent_panel.dart`, `lib/features/voice_live/presentation/live_voice_view_model.dart`
- Test: `test/chat_conversation_scope_test.dart` (new)

**Interfaces:**
- Consumes: Task 1.
- Produces: `ChatViewModel.sendMessage(String text, {String? conversationId, String? agentId, String? workspaceRoot, bool desktopTaskIsolation = false})`, `confirmTools(List<PendingToolCall> calls, {String? conversationId})`, `revisePlan(calls, feedback, {String? conversationId})`. A null id means the app's active conversation, as today.
- Produces: `ChatComposer({required controller, required isMobile, required onSend, required String conversationId, required String agentId})`; `EngineerConfirmationCard(..., String? conversationId)`; `PendingActionsCard({required String conversationId})`; `ShareWithTeamButton(..., String? conversationId)`.
- Produces: `pendingChatImagesProvider` and `pendingActionsProvider` become families by conversation id (live voice sets actions for its own conversation).

- [ ] **Step 1: Failing tests**, each with Copilot's active conversation `'copilot'` and persona `'orchestrator'`:

```dart
test("a send for 'eng' as engineer changes neither the active conversation nor the persona", ...);
// the reply row in 'eng' has agentId 'engineer'.
testWidgets("approving a card in 'eng' resends in 'eng'", ...);
testWidgets("retry on a bubble in 'eng' resends in 'eng'", ...);
test("an image attached in 'copilot' is not sent with a message in 'eng'", ...);
test("sending in 'eng' keeps the suggested actions of 'copilot'", ...);
```

- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3: Implement.** `MessageBubble` takes the id from `message.conversationId` and passes it to its card. `ChatPage` and the desktop panel pass their active conversation and persona, so they behave as before.
- [ ] **Step 4:** Run the file, then `flutter test`. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -am "refactor(client): chat widgets work on a named conversation"`

### Task 3: Engineer theme on Engineer screens

**Files:**
- Create: `lib/core/design_system/engineer_theme.dart`
- Modify: `lib/core/routing/router.dart` (`ShellLayout._isEngineerPath`, `_showCaptureFab`, the Engineer `GoRoute`s), `lib/core/design_system/design_system.dart`
- If `AuraUnavailable` is still in `lib/desktop/shell/unavailable.dart`, move it to `lib/core/design_system/aura_unavailable.dart` and update its imports.
- Test: `test/features/engineering/engineer_theme_test.dart` (new), `test/shell_ia_test.dart`

**Interfaces:**
- Produces: `class EngineerTheme extends StatelessWidget { const EngineerTheme({super.key, required this.child}); }`, choosing the light or dark Engineer theme from the ambient `Theme.of(context).brightness`.

- [ ] **Step 1: Failing tests.**

```dart
testWidgets('an Engineer route reads the engineer palette in light and in dark', ...);
// AuraPalette.of(ctx).brand == const Color(0xFF3170DC)
testWidgets('Copilot and You keep the indigo palette', ...); // 0xFF6366F1
testWidgets('the Ask Copilot button is hidden on Engineer paths and still shown on /you', ...);
testWidgets('the bottom bar keeps the app theme on the Engineer tab', ...);
```

- [ ] **Step 2:** Run both files. Expected: FAIL.
- [ ] **Step 3:** Wrap every route `_isEngineerPath` matches (builds, run search, usage, GitHub, preferences, daemon included) in `EngineerTheme`; the shell stays outside it. Add `/engineer-session`, `/engineer-activity`, `/engineer-workspaces` to `_isEngineerPath`.
- [ ] **Step 4:** Run both files. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): Engineer theme on the Engineer screens"`

### Task 4: Session summaries

**Files:**
- Create: `lib/features/engineering/data/engineer_sessions.dart`
- Modify: `lib/features/chat/data/chat_repository.dart` (one query)
- Test: `test/features/engineering/engineer_sessions_test.dart` (new)

**Interfaces:**
- Consumes: `agentConversationsStreamProvider(kEngineerAgentId)`, `conversationTitlesProvider`, `conversationSettingsProvider`, `serverApprovalsClientProvider`, `streamingMessageIdProvider`.
- Produces:

```dart
Stream<Map<String, Message>> ChatRepository.watchLatestAssistantMessages(); // by conversation id

enum EngineerSessionStatus { needsApproval, running, done, failed, stopped }

class EngineerSession {
  final String id;
  final String? title;
  final EngineerSessionStatus status;
  final DateTime updatedAt;
  final String? lastCommand;   // latest `run_command` call's command, else null
  final String? workspaceRoot; // set only when this phone ran the turn on a computer
  final bool archived;
}

EngineerSession engineerSessionFrom({required String id, required Message latestAssistant,
    required bool streaming, required bool serverPending, required DateTime now,
    String? title, bool archived = false});

final engineerSessionsProvider = Provider.autoDispose<AsyncValue<List<EngineerSession>>>;
```

Status, first match wins: `running` when streaming; `needsApproval` when the server lists a pending approval for the conversation, or the latest turn holds unresolved calls newer than `kHeldTurnTtl`; `failed` when the content starts with `kChatConnectionErrorPrefix`; `stopped` when the turn is interrupted; else `done`. Order: `needsApproval`, then `running`, then the rest, newest first within each.

- [ ] **Step 1: Failing tests:** one per status; `'a held call older than one hour is not needsApproval'`; `'a server-listed approval makes a synced session needsApproval'`; `'a synced reply with no turn data is done, with no workspaceRoot'`; `'a chat with no Engineer reply is not listed'`; `'a renamed chat shows its new title'`; `'order is needsApproval, running, then newest'`; `'an approvals request that fails leaves the list showing'`.
- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3: Implement.** One query for the latest assistant rows (as `watchConversationTitles` does for first messages), no stream per row.
- [ ] **Step 4:** Run the file. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): Engineer session summaries"`

### Task 5: Activity and Cloud workspaces get their own pages

**Files:**
- Create: `lib/features/engineering/presentation/engineer_activity_page.dart`, `engineer_workspaces_page.dart`
- Modify: `engineer_history_page.dart` (move the run list, tile, sheet and detail body out), `router.dart`, arb files
- Test: `test/features/engineering/engineer_activity_page_test.dart` (new); move the run-list assertions from existing tests

**Interfaces:**
- Produces: `EngineerActivityPage({isWeb})` at `/engineer-activity`; `EngineerWorkspacesPage()` at `/engineer-workspaces` (hosts `EngineerWorkspacesPanel`, pull to refresh).

- [ ] **Step 1: Failing tests:** runs are listed newest first; a failed run says "Failed" with an icon; tapping a run shows branch, commit, PR link and output; a wide web window shows list and detail; the workspaces page shows the panel and its disabled and error states.
- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3:** Move the widgets without changing their behaviour.
- [ ] **Step 4:** Run the file. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "refactor(client): activity and workspaces get their own pages"`

### Task 6: Engineer home

**Files:**
- Create: `lib/features/engineering/presentation/engineer_home_page.dart`
- Delete: `engineer_history_page.dart`
- Modify: `router.dart`, arb files
- Test: `test/features/engineering/engineer_home_page_test.dart` (new); update `engineering_projects_test.dart`, `features/engineering/engineer_tab_gate_test.dart`, `shell_ia_test.dart`, `ux/web_master_detail_test.dart`, `ux/navigation_and_destructive_actions_test.dart`, `tool_catalog_ui_test.dart`

**Interfaces:**
- Consumes: `engineerSessionsProvider`, `agentTasksProvider` + `groupProjects`, `hostFoldersProvider`, `agentsProvider`, `AuraUnavailable`.
- Produces: `EngineerHomePage({isWeb})`, still at `/engineer-history`.

Layout (spec 6.1): app bar "Engineer", menu, `+`; computer status line; search field; **Active** (needs approval, running, builds in progress); **Earlier**; "Show archived".

Menu, in order, with keys `engineer-menu-<name>`: Remote Control (unavailable), New build `/engineer-tasks/new`, Builds `/engineer-tasks`, Activity `/engineer-activity`, Run history `/engineer-runs`, Cloud workspaces `/engineer-workspaces`, Usage `/usage`, GitHub `/github-connect`, Engineer preferences `/engineer-preferences`, Computer daemon `/engineer-daemon`, Notifications (unavailable).

- [ ] **Step 1: Failing tests:**

```dart
testWidgets('sessions are grouped Active and Earlier, each with its status in words', ...);
testWidgets('a build in progress is under Active and opens its latest task', ...);
testWidgets('every menu entry opens its route; Remote Control and Notifications are unavailable', ...);
testWidgets('the status line says connected, remote control off, or not connected', ...);
testWidgets('when the computer check cannot reach the server, + is disabled and the list still shows', ...);
testWidgets('a locked account and an unservable server show their states, with no menu and no +', ...);
testWidgets('search filters by title; archived sessions show only on request', ...);
testWidgets('no sessions and no builds: an empty state that offers a new session', ...);
testWidgets('a wide web window opens the session beside the list', ...);
testWidgets('Arabic lays out right to left without overflow at 320 px', ...);
```

- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3: Implement.** Keep the locked and unservable logic exactly as the history page has it. Rows open `/engineer-session/:id`; `+` calls `showNewSessionSheet` (Task 8; until then a stub that returns null).
- [ ] **Step 4:** Run the new and updated files. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): Engineer home lists code sessions"`

### Task 7: Session page

**Files:**
- Create: `lib/features/engineering/presentation/engineer_session_page.dart`
- Modify: `router.dart`, `server_approvals_banner.dart`, arb files
- Test: `test/features/engineering/engineer_session_page_test.dart` (new)

**Interfaces:**
- Consumes: Tasks 1, 2, 3; `ensureEngineerConsent`, `EngineerConsentPromptListener`, `MessageBubble`, `ChatComposer`, `hostFoldersProvider`, `pendingConfirmationRehydrationProvider`.
- Produces: `EngineerSessionPage({required String sessionId, String? initialMessage, String? initialWorkspaceRoot})` at `/engineer-session/:id` (initial values passed as `extra`).

The folder a send uses, first match: the one chosen on this page; the latest local turn's `workspaceRoot`; `initialWorkspaceRoot`; none. When there is no local turn and no initial value but the session already has messages, the page asks ("Choose a folder or continue without one") and Send waits for the answer. It never takes the remembered folder from `engineerRemoteWorkspaceRootProvider` for such a session. A send with a folder sets `desktopTaskIsolation: true`.

Menu: Rename, Share with team, Archive. Today's server-approvals banner gains the line "Details are not available on this phone."

- [ ] **Step 1: Failing tests:**

```dart
testWidgets('shows the transcript, title and status', ...);
testWidgets('send asks for consent once, then sends as engineer', ...); // "Not now" keeps the text
testWidgets("send leaves Copilot's conversation and persona unchanged", ...);
testWidgets('a held call shows the card with risk label, ticks, preview, Deny and Approve', ...);
testWidgets('a session with no local folder asks before the first reply', ...);
testWidgets('computer offline: history shows, composer disabled, said in words', ...);
// applies only to a session that has a folder; a session without one stays usable.
testWidgets('a locked account sees the locked state, no composer', ...);
testWidgets('archive returns to the list; rename shows the new title', ...);
```

- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3: Implement.** Reuse the chat widgets with `conversationId: sessionId` and `agentId: kEngineerAgentId`; scrolling follows `ChatPage` (`StickyBottomController`).
- [ ] **Step 4:** Run the file. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): code session page"`

### Task 8: New-session sheet

**Files:**
- Create: `lib/features/engineering/presentation/new_session_sheet.dart`
- Modify: `engineer_home_page.dart`, arb files
- Test: `test/features/engineering/new_session_sheet_test.dart` (new)

**Interfaces:**
- Produces:

```dart
class NewSessionRequest { final String message; final String? workspaceRoot; }
Future<NewSessionRequest?> showNewSessionSheet(BuildContext context);
```

The home page turns a request into `context.push('/engineer-session/session_<millisecondsSinceEpoch>', extra: request)`.

- [ ] **Step 1: Failing tests:** "Computer" lists the granted folders and returns the chosen one; a non-git folder offers "Initialize git here"; with no computer, remote control off or no folder, "Computer" says which and cannot be chosen, and "No code" is selected; "Cloud" is `AuraUnavailable`; Start is disabled while the message is blank; closing the sheet returns null; a double tap on `+` opens one sheet.
- [ ] **Step 2:** Run the file. Expected: FAIL.
- [ ] **Step 3: Implement**, reusing `hostFoldersProvider`, `engineerRemoteFolderChoiceProvider` (for the preselected folder) and `CompactGitInitRow`.
- [ ] **Step 4:** Run the file and the home page tests. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -m "feat(client): start a code session from the Engineer tab"`

### Task 9: Projects become Builds in the words on screen

**Files:**
- Modify: `lib/l10n/app_en.arb`, `app_ar.arb`, generated files
- Test: `test/features/engineering/builds_wording_test.dart` (new)

| Key | English | Arabic |
|---|---|---|
| `newProjectTitle` | New build | بناء جديد |
| `agentTasksTitle`, `engineeringTasksTooltip` | Builds | عمليات البناء |
| `agentTasksSentTitle` | Recent builds | عمليات البناء الأخيرة |
| `historyProjectsHeading` | Builds in progress | عمليات بناء جارية |
| `historySeeAllProjects` | See all builds | عرض كل عمليات البناء |

- [ ] **Step 1: Failing test:** the table's keys have exactly these values in both files; no value whose key starts with `newProject`, `agentTask` or `history` in `app_en.arb` contains "New project" or "Projects".
- [ ] **Step 2:** Run it. Expected: FAIL.
- [ ] **Step 3:** Apply the table; change "project" to "build" in the other `newProject*` and `agentTask*` strings that mean the job ("A build can take several minutes…"). Keep "Package the project as a ZIP" (it means the code) and everything under You's goal projects. Then `flutter gen-l10n`.
- [ ] **Step 4:** Run it and `flutter test test/l10n`. Expected: PASS.
- [ ] **Step 5:** Commit: `git commit -am "feat(client): call Engineer Projects builds"`

### Task 10: Whole-phase check

- [ ] **Step 1:** `flutter analyze` (no issues) and `flutter test` (all pass; quote counts against the baseline).
- [ ] **Step 2:** `flutter test test/ux test/l10n test/design_system_contrast_test.dart`. Expected: PASS.
- [ ] **Step 3:** `flutter build apk --release --dart-define=BACKEND_URL=<url>` and `flutter build web` succeed; say which could not be run.
- [ ] **Step 4:** Run on a phone or emulator. Capture home, session, sheet and menu in light and dark, English and Arabic, beside the design screens. Say what was not looked at.
- [ ] **Step 5:** By hand: start a reply in Copilot, then send in an Engineer session; return to Copilot and confirm its chat and persona are unchanged.
- [ ] **Step 6:** Save the six phone design screens named in spec section 2 to `docs/design/aura-phone/` with a `README.md` (design link, date).
- [ ] **Step 7:** Update `docs/status/` for the mobile app with what was verified and what was not. Commit.

## Not in this phase

Remote Control and pairing, choosing among several computers (phase 2). Line counts, command output, file view, undo (phase 3). Live sessions, joining, projects, moving a session into a project (phase 4). Cloud sessions (phase 5). Alerts (phase 6). The 24-hour approval wait: the spec lists it as backend work but assigns it to no phase; it belongs with phase 4. Showing when an approval expires waits for it.
