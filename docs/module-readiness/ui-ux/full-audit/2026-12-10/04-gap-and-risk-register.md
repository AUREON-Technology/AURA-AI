# UI/UX module: gap and risk register (2026-12-10)

Base `main` at `a4db16dd`. Paths: Flutter relative to `aura_client/`, console to `aura_admin/`, backend to
`aura_backend/`. Decision IDs refer to
[02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).

**Evidence labels:** *read* = the cited lines were read in this audit; *ran* = command output in this audit;
*computed* = WCAG arithmetic from token values, not a render; *grep* = a code search, absence included.

**Severity:** P0 = cannot ship; P1 = must fix before production; P2 = before general availability;
P3 = should fix, not blocking.

**ID series:** UX-001 to UX-029 carry the discovery findings, updated for today's decisions. UX-030 to UX-039
are decided-but-unbuilt UI. UX-101 to UX-113 are the Projects audit.

## Counts

| Severity | Open | IDs |
|---|---|---|
| P0 | 1 | UX-001 |
| P1 | 14 | UX-002, 003, 004, 005, 030, 033, 034, 035, 036, 037, 101, 102, 103, 104 |
| P2 | 18 | UX-007, 008, 010, 011, 012, 013, 014, 015, 016, 031, 032, 039, 105, 106, 107, 108, 109, 110 |
| P3 | 18 | UX-006, 009, 017 to 023, 025 to 029, 038, 111, 112, 113 |
| Closed | 1 | UX-024 (superseded by UX-031 and UX-104) |

---

## P0

| ID | Finding | Evidence | Impact | Correction | Verification |
|---|---|---|---|---|---|
| UX-001 | **No design-conformance evidence for any signed-in screen** (carries UI-002). | *read* `docs/reports/client-ui-conformance-2026-12-06.md` §2-3, §10: 24 designed screens not captured, 0 MATCH (no staging backend, no test account, no phone). *grep* no `matchesGoldenFile` and no `meetsGuideline` in `aura_client/test`. | Every "built" claim for the IDE and phone designs, light/dark, Arabic and screen reader is unproven. | WP-UX-01: staging backend, owner-signed test account, Android phone, Windows theme/language switching; capture each design; commit the report. Add goldens for the principal screens (WP-UX-11). | Committed report with MATCH / PARTIAL / DEVIATES per design × light/dark × en/ar, plus a screen-reader pass (UXR-01, NFR-UX-03). |

## P1

| ID | Finding | Evidence | Impact | Correction | Verification |
|---|---|---|---|---|---|
| UX-002 | **Approval push for IDE (and likely cloud) sessions opens the phone's local-chat page.** | *read* `aura_core/push/notifier.py:100-104`: data is `type, turn_id, session_id` only; sole caller `aura_core/kernel/kernel.py:3619-3627`. *read* `lib/core/notifications/push_registrar.dart:97-104` falls back to `/engineer-session/<id>`. Client tests pass `sessionKind` explicitly, so they cannot catch it (`test/features/engineering/engineer_notifications_test.dart`, *ran*, passed). | The alert that says something is waiting opens an empty or unrelated chat; the user cannot approve from it. Not confirmed on a device. | Backend: add `session_kind` and `link_id` (and `agent_run` for R9c) to approval pushes. Client: contract test with the backend's real payload. | FR-UX-01 tests; owner taps an approval push from an IDE, cloud and local turn. |
| UX-003 | **Knowledge document and Memory deletes are one tap, no confirmation, no Undo.** R1 requires **both**. | *read* `lib/features/knowledge/presentation/knowledge_center_page.dart:281-286` `IconButton(onPressed: …remove(doc.id))`; `lib/features/memory/presentation/memory_page.dart:130-131,143-160` → `memory_view_model.dart:98-102` deletes at once. Chat uses `deleteWithUndo` (`chat_sidebar.dart:194-201`). | A mis-tap permanently deletes an uploaded document (needs re-ingest) or a memory. | `AuraDialog` confirm naming the item, then `deleteWithUndo`; server delete only after the Undo window. | UXR-03 widget tests (call counts on a fake repository). |
| UX-004 | **Cloud session waiting for approval dead-ends on the phone.** R2: approve on the phone. | *read* `lib/features/engineering/presentation/cloud_session_page.dart:492-493` shows `engineerCloudApprovalNotYet` (`app_en.arb:9632`). ADR-072 (Accepted) says any signed-in device may approve. No cloud approve route in `aura_core/api/cloud_sessions.py:81-148`. | A started cloud session stops with no way forward; contradicts an accepted ADR. | Backend cloud approve route with checkpoint/restore (ADR-072); approval card on the cloud session page. | FR-UX-03; staging E2E. |
| UX-005 | **IDE agent panel phase 2 incomplete.** | Built: `lib/desktop/agent/composer_suggestions.dart`, `chat_history.dart`. *grep* empty in `lib/desktop` for Accept all / Reject, line counts, branch picker, phone banner. *read* `lib/desktop/agent/agent_panel.dart:296-298` `ChatComposer(isMobile: true)`. | The IDE's main designed interaction, reviewing and accepting a turn's edits, is missing. | Finish against `docs/design/aura-ide/agent-conversation.jpg`, `agent-popovers.jpg`. | FR-UX-12 widget tests + UXR-01 capture. |
| UX-030 | **Automations is still visible though R7 hides it.** | *read* You-hub tile `lib/features/settings/presentation/settings_page.dart:177-184`; palette `lib/features/command_palette/command_palette.dart:33`; rail shortcut `lib/core/routing/router.dart:572-576`; route `router.dart:891`; `isReachableRoute` (`router.dart:775-782`) does not exclude it. | Users reach a page the owner removed from the product, which also leaks raw exceptions (UX-009). | Remove the three entries; exclude `/automations` in `isReachableRoute`; redirect to landing like `/life`. Leave the Gmail/Drive/GitHub view models only if other code needs them (`auth_provider.dart:7-9` imports them). | UXR-04 tests. |
| UX-033 | **Tool chips show the model's intent, not executed calls and outcomes; no enabled-tools list** (R16). | *read* `lib/features/chat/presentation/widgets/tool_call_chip.dart:18-29`: one chip per entry in the `tool_calls` SSE frame; it settles when the turn ends; no per-call outcome. *grep* `GET /api/v3/tools` used only to decorate chips (`message_bubble.dart:395`, `engineer_confirmation_card.dart:617`); no settings page lists tools. | A refused or failed call looks like a normal chip; users cannot see which tools are on. | Backend (Tools audit): emit per-call outcome frames. Client: outcome chips (text + icon), enabled-tools page under You. | FR-UX-04, FR-UX-05. |
| UX-034 | **Stop all is only on the Engineer run-history page** (D-5: reachable for every user). | *read* `lib/features/engineering/presentation/run_history_page.dart:73-94`; only entry `engineer_home_page.dart:240`. *grep* no other caller of `stopAll()`. | A Copilot-only user, or one whose scheduled agent misbehaves, has no visible kill switch. Cross-ref Agents AG-113. | Add Stop all to the You hub and command palette on every build; show per-kind counts (needs D-5 backend response). | FR-UX-06. |
| UX-035 | **No UI for schedules, triggers, guardrails or unattended run history on an agent's page** (R9, R9a, R9b, R12; R7 says these live on the agent's page). | *read* `lib/features/agents/presentation/custom_agents_page.dart` (377 lines); *grep* no "schedule", "trigger" or "team" in it. | The decided headline capability of this release has no way in for users. | Agent detail page with schedule/trigger editor, cap display, skipped/failed/auto-paused states and 90-day history. Depends on the agents scheduling API (Agents audit, AG-125). | FR-UX-07. |
| UX-036 | **No pre-approval picker** (R9c, R9c-taint). | Same file and grep as UX-035. | Unattended runs either cannot proceed or would need a rule nobody can set; the accepted taint risk is not disclosed to the owner of the agent. | Per-agent tool picker (named tools only), plain-words disclosure of R9c-taint, run-summary flag. Needs the R9c-taint ADR first. | FR-UX-08. |
| UX-037 | **No UI for team agents** (R13, R13a). | Same file and grep as UX-035. | Decided release scope has no client. | Team-agent list in team workspaces; admin-only controls; billing statement. Depends on Agents backend for team ownership. | FR-UX-09. |
| UX-101 | **Projects: "Edit" does nothing; status, title, description and date cannot be changed; a project cannot be opened.** | *read* `lib/features/projects/presentation/projects_page.dart:271-279`: `onSelected` handles only `delete`; `// TODO: add edit, duplicate, etc.` at `:274`; Edit item is enabled. *grep* `updateProjectStatus` / `updateProject` have no UI caller. `ListTile` has no `onTap` (`:256-281`). | The page offers an action that silently does nothing; a project is write-once. Fails R6 "release quality". | Edit form (prefilled), status menu, optional detail view; wire to `updateProject` / `updateProjectStatus`. | UXR-05 items 2-3; widget tests. |
| UX-102 | **Projects has no tests at all.** | *grep* no file under `aura_client/test/` imports any of the four Projects files; `test/desktop/remote_project_test.dart` covers the unrelated desktop helper. | No regression net for a page the owner wants at release quality. | Widget, repository and sync tests per UXR-05 item 12. | Tests present and green in Client CI. |
| UX-103 | **Projects delete is one tap from the row menu, no confirmation, no Undo; it propagates to the server.** | *read* `projects_page.dart:140,272-273` → `projects_view_model.dart:34-36` → `project_repository.dart:87-90` (hard local delete + outbox `delete`). | A mis-tap deletes the project on every device. | Same pattern as R1 (confirm + Undo). R1 named Knowledge and Memory only, so applying it here is **by analogy; owner to confirm** (Q-1). | UXR-03 item 5. |
| UX-104 | **Projects has no navigation entry** (R6) (carries the Projects half of UX-024). | *read* `router.dart:1079-1082`; only link `lib/features/life_hub/presentation/life_hub_page.dart:110` (hidden page). Not in `_desktopScreens` (`router.dart:760-768`). | Decided feature is unreachable except by typed URL on web. | You-hub tile + palette destination (+ rail shortcut SHOULD) after UX-109's naming is settled. Desktop: owner question Q-3. | UXR-05 item 1; navigation widget test. |

## P2

| ID | Finding | Evidence | Impact | Correction | Verification |
|---|---|---|---|---|---|
| UX-007 | Compact `AuraFailureView` hides its Retry from screen readers. | *read* `lib/core/network/aura_failure_view.dart:118-148` wraps the `TextButton` in `Semantics(excludeSemantics: true)`; used with `onRetry` at `engineer_changes_view.dart:91`, `plan_page.dart:89`. | Blind users cannot retry a failed Changes or Plan load. | Exclude only the text group (same fix as UI-006). | NFR-UX-03 item 2; add to `design_system_a11y_test`. |
| UX-008 | Theme-level buttons: white on `#6366F1` = **4.47:1** (both app palettes). | *read* `lib/core/design_system/aura_theme_v2.dart:52-55,89-91,233-235`; *grep* 19 raw `ElevatedButton[.icon]`, 15 `FilledButton`, FABs. *computed*. | Primary labels just under AA wherever `AuraButton` is not used (including Projects' "New project" and "Create"). | Use `palette.brandFill` (6.29:1) for `primary`, `elevatedButtonTheme`, `filledButtonTheme`, `floatingActionButtonTheme`. | NFR-UX-01 item 1. |
| UX-010 | English-only and Arabic-unsafe text (carries UI-019). | *read* `lib/core/network/aura_failure.dart:162-228`; `chat_connection_error.dart:96` `en_US`; `letterSpacing` at `login_page.dart:275,285`, `settings_page.dart:300`, `chat_sidebar.dart:217`, `router.dart:516,545,603`. | Arabic users see English on a plan-limit error; spacing may break Arabic joining (device-unverified). | ARB keys; locale `DateFormat`; zero spacing in RTL. | NFR-UX-06. |
| UX-011 | Tap targets under 44 dp (carries UI-018). | *read* `message_bubble.dart:424,439,461,649` `VisualDensity.compact`; `chat_header_action_button.dart:23-26` 40×40. | Hard to hit Rate/Copy/Retry on a phone. | `AuraTapTarget` / minimum size. | NFR-UX-04. |
| UX-012 | Brand fonts fetched at runtime (carries UI-024). **R5: bundle.** | *read* `lib/core/design_system/typography.dart:13-15`; `pubspec.yaml:156-167` bundles only Cairo. `/app/` CSP allows Google Fonts (`aura_web/nginx/security-headers-app.conf:26`). Console already bundles (`aura_admin/app/layout.tsx:2`). | Offline first launch or a blocked font host falls back to a system font. | Bundle Outfit and Inter; disable runtime fetching; then trim the CSP. | NFR-UX-08. |
| UX-013 | Status documents contradict the code (carries UI-027). | *read* `docs/status/MOBILE_APP_STATUS.md:74,76`; `WEB_CONSOLE_STATUS.md:4,55,85` (Next 15.5.27, 10 pages, 207 keys vs `package.json:17` `^16.5.0`, 24 page files, 999 keys); `DESKTOP_APP_STATUS.md` "As of 2026-10-28". | Readers assume the wrong state. | Refresh the three files. | NFR-UX-15. |
| UX-014 | Console accessibility gaps (carries UI-020). | *grep* `src/components/command-palette.tsx` has no `role="listbox"`/`option`, `aria-selected`, `aria-activedescendant`; no skip link in `src/components/shell.tsx` (only `<main>` at `:186`). | The palette is not announced as a list; keyboard users tab through the sidebar on every page. | Roles and skip link; add axe to Playwright. | NFR-UX-12. |
| UX-015 | Test gates miss the classes of defect found here. | *grep* no `meetsGuideline` or goldens; `test/ux/text_scale_test.dart:63-87` covers 3 screens; no test pumps `NotificationCenter`, `LiveVoicePage`, `AutomationsPage`, `AnalyticsPage`. | UX-007, UX-008 and UX-009 passed the existing checks. | NFR-UX-13. | Tests present and green. |
| UX-016 | Analytics is a fixed dark page in light mode. | *read* `lib/features/analytics/presentation/analytics_page.dart:27` `AuraTheme.background`; reachable from `settings_page.dart:252`. | Jarring; contrast in light mode not designed. | `AuraPalette.of(context)`; extend the colour ratchet. | NFR-UX-14. |
| UX-031 | **Goals is still reachable by URL** (R6: hide like Today and Life Hub) (carries the Goals half of UX-024). | *read* `router.dart:1083-1086`; `isReachableRoute` (`router.dart:775-782`) excludes only `/today`, `/life`, `/ide`. | A hidden-by-decision page opens from a typed or old link. | Exclude `/goals`; redirect to landing. | UXR-04 items 1-2. |
| UX-032 | **Push text is English-only and the approval body can carry the action headline** (R8: generic, localized). | *read* `aura_core/push/notifier.py:100-101` (headline when `include_detail`), titles/bodies at `:101,113-114,138,155` are English literals; `aura_core/config/settings.py:2166-2173` `PUSH_INCLUDE_DETAIL` default off. | Default is safe for privacy; an operator can still turn detail on, and Arabic users get English on the lock screen. | Remove or production-refuse the detail flag; localize by user language (server) or render client-side from a typed data message. | FR-UX-02. |
| UX-039 | **Export wording does not match R21.** | *read* `aura_core/api/export.py:288` "synced chat history (end-to-end encrypted; export it from the app)"; `accountDataExplainer` (`app_en.arb:8275`) lists a subset of categories; `chatExportPartialNote` (`app_en.arb:9931`). | A false security claim inside the user's export; the explainer will be wrong once export mirrors erasure. | Agree wording with Storage (R21); update en and ar ARB and the export builder. | FR-UX-11. |
| UX-105 | **Projects: create failures are silent; empty title gives no message; double tap can create duplicates.** | *read* `projects_view_model.dart:16-27` catches into `AsyncValue.error`; the page watches the state (`projects_page.dart:22`) but never shows it, and the dialog pops anyway (`:213-221`). `:214` returns silently on an empty title. No busy state on Create. | The user believes a project was saved when it was not; an empty submit looks broken. | Inline validation; disable Create while saving; keep the dialog open on failure with an `AuraFailure` message. | UXR-05 item 4. |
| UX-106 | **Projects: status is shown only by icon colour** (WCAG 1.4.1). | *read* `projects_page.dart:238-260`: `_statusColor` tints the folder icon; no status text on the card. | Colour-blind and screen-reader users cannot tell active from on hold or completed. | Status text or chip with label. | NFR-UX-10. |
| UX-107 | **Projects: page header is a leftover hub header** (avatar, "Welcome back," name, sign-out) and there is no title bar or back control. | *read* `projects_page.dart:46-85`; `Scaffold` without `appBar` (`:27`). Route inside the main shell (`router.dart:887`, `:1079`). | Out-of-place sign-out on a content page; on web there may be no in-app way back (not checked on a device). | Standard title bar with back; remove greeting and sign-out. | UXR-05 item 7; golden. |
| UX-108 | **Projects bypasses the design system.** | *read* `AlertDialog` `:172`, `TextField` `:178,184`, `DropdownButtonFormField` `:190`, `FilledButton` `:111,212`, `Card` `:254`, `CircularProgressIndicator` `:144`, hand-made empty state `:122-134`. | Inconsistent look; inherits UX-008's 4.47:1 buttons. | `AuraDialog`, `AuraTextField`, `AuraSelectTile`, `AuraButton`, `AuraCard`/`AuraListTile`, `AuraSkeleton`, `AuraEmptyState`. | UXR-05 item 8; ratchet. |
| UX-109 | **Two different pages would be called "Projects".** | *read* `engineerProjectsTitle` = "Projects" (`app_en.arb:9464`), Engineer menu entry `engineer_home_page.dart:235` → `/engineer-projects` (desktop-linked repositories); personal `projectsTitle` = "Projects" (`app_en.arb:5634`). | Adding the R6 entry creates ambiguous navigation; the palette would list two "Projects". | Owner picks distinct labels (Q-2). | UXR-06 test. |
| UX-110 | **Projects: each row's menu is announced as a generic "Show menu".** | *read* `projects_page.dart:271` `PopupMenuButton` with no `tooltip`; Flutter's default is the localized "Show menu". | Screen-reader users cannot tell which project a menu belongs to. | `tooltip: l10n.projectActions(project.title)`. | NFR-UX-03 item 3. |

## P3

| ID | Finding | Evidence | Correction |
|---|---|---|---|
| UX-006 | ADR-073 (remote-control pairing) still **Proposed**. **R3:** keep IDE redemption; accepted risk, owner: product owner. Two ADRs share number 073. | *read* ADR header; `lib/desktop/remote/remote_control_client.dart:100-107`; interview "Documentation finding". | Mark Accepted with the R3 risk; renumber one 073. No UI change (FR-UX-13). |
| UX-009 | Automations shows raw exceptions and low-contrast error toasts (2.64:1, 2.54:1). **No longer blocks:** R7 hides the page (UX-030). | *read* `github_view_model.dart:87,102`, `gmail_view_model.dart:59,74`, `drive_view_model.dart:46` (`'$e'`); `github_tab.dart:123`, `gmail_tab.dart:66,98`, `drive_tab.dart:109`. *computed*. | Fix only if Automations ever returns; otherwise delete with UX-030. |
| UX-017 | IDE close-button hover: white on `#F87171` = 2.77:1 (non-text, dark). | *read* `lib/desktop/shell/title_bar.dart:280-281`. *computed*. | Use `onDanger` (6.42:1). |
| UX-018 | Git graph lane colours in light theme 1.34 to 1.69:1 (non-text; a text label also carries the meaning). | *read* `lib/desktop/git/git_graph_view.dart:12-19`. *computed*. | Darker light-theme lane set. |
| UX-019 | Create-account and forgot-password keep "Welcome back"; subtitle names hidden features ("schedules, studies"). | *read* `login_page.dart:296,302`; `app_en.arb:596,600`. | Mode-specific heading; new subtitle. |
| UX-020 | "Require approval" toggle failure says "Could not change the terminal setting". | *read* `lib/desktop/remote/remote_terminal_toggle.dart` (~`:139`) uses `ideRemoteTerminalFailed` (`app_en.arb:9312`). | Own string. |
| UX-021 | Raw error fallbacks. | *read* `lib/core/hostd/hostd_error_messages.dart:24` `'$error'`; `lib/desktop/editor/code_editor_view.dart:136` `'$e'`. | Generic localized fallback. |
| UX-022 | Non-lazy long lists. | *read* Knowledge loads up to 1000 pages × 100 (`knowledge_center.dart:428-444`), builds every row in `ListView(children:)` (`knowledge_center_page.dart:86,244`); `host_file_browser_page.dart:170-185`. | `ListView.builder` / paging. Jank unverifiable without profiling. |
| UX-023 | `memory_bank_dialog.dart` is unreferenced and deletes on one tap. | *grep* no importer; *read* `:150-162`. | Delete the file (or apply R1 if revived). |
| UX-025 | Console Engineer page shows an English server reason inside a localized message. | *read* `aura_core/api/admin_engineer.py:80,86`; `app/(console)/engineer/page.tsx` `engineer.runsUnavailable`. | Return a code; translate in the console. |
| UX-026 | Web shell `<html lang="en">` is static. | *read* `aura_client/web/index.html:2`. | Unverifiable whether the engine updates it for Arabic; check with a browser screen reader. |
| UX-027 | IDE shows "Require approval" Off when the daemon omits the field; the daemon treats an unreadable config as On. | *read* `lib/core/hostd/hostd_providers.dart:202` (`== true`) vs `aura_hostd/lib/src/config.dart:185-190`. | Show "unknown" when absent. |
| UX-028 | Design-system bypass and no ratchet on `lib/desktop`. | *grep* counts in `01-as-is-system-map.md` §6; `test/legacy_theme_color_ratchet_test.dart:30` scans `lib/features` only. | Ratchets (NFR-UX-13). |
| UX-029 | Console dark `--faint #7c8ba1` on hover `#2a2748` = 4.09:1, if faint text sits in hovered rows. | *read* `aura_admin/app/globals.css:20,25`. *computed*. Usage unverified. | Darken hover or lighten faint. |
| UX-038 | **R11 console support view:** shows metadata only today, but lacks timings, error kind and tokens, and there is no per-run content consent. | *read* `aura_core/api/admin_engineer.py:96-104` (`id, user_id, persona, tool, status, created_at`). | Add the metadata fields; build consent (app) and its indicator (console) with the Agents work. FR-UX-10. |
| UX-111 | Projects dates printed as `toLocal().toString().split(' ')[0]` (ISO `yyyy-mm-dd`). Western digits are intended for Arabic (`lib/main.dart:140`), but the format is not locale-aware. | *read* `projects_page.dart:200,268`. | `DateFormat.yMMMd(locale)`. |
| UX-112 | Projects dead or leaky code: `projectCategoryFilterProvider` is watched but drives nothing; dialog `TextEditingController`s are never disposed; the create dialog offers "completed" and "archived" as starting states. | *read* `project_providers.dart:11`, `projects_page.dart:21,164-165,192`. | Remove the provider or build the filter; stateful dialog with disposal; limit starting states to active / on hold. |
| UX-113 | Projects sort by the raw status string, so "archived" lists above "completed" and "on hold", and archived projects mix with active ones. | *read* `project_repository.dart:33-38` (`orderBy status asc`). | Explicit order (active, on hold, completed, archived) or an archived filter. |

## Closed in this pass

| ID | Was | Now |
|---|---|---|
| UX-024 | `/goals`, `/projects` routable by URL with no entry | Split by R6: Goals → UX-031 (hide); Projects → UX-104 (add entry) |

## Status of the 2026-12-06 findings

| Prior | Status | New ID |
|---|---|---|
| UI-001 Remote Control key and switches (P0) | Mostly fixed: 12-char key (`aura_core/domain/remote.py:5-11`), terminal switch and per-action approval built (`remote_terminal_toggle.dart:1-98,105+`; `aura_hostd/lib/src/control_server.dart:219,390-408`); "Pair mobile" gone (`remote_control_wording_test` *ran*, passed). R3 keeps IDE redemption | UX-006 (P3) |
| UI-002 No design-conformance evidence (P0) | **Still open** | UX-001 |
| UI-003 IDE-session push wrong route (P0) | Fixed for finished/failed/chat_reply (`notifier.py:141,159`); open for approval | UX-002 |
| UI-004 Snackbar contrast (P1) | **Fixed.** *computed* app dark 7.60/6.97/6.29, app light 5.48/4.83/6.29, IDE dark 7.00/6.42/4.69, IDE light 5.48/5.87/4.69; test *ran*, passed | — |
| UI-005 Button contrast (P1) | Fixed for `AuraButton` (6.29 app, 4.69 IDE; destructive 6.97 dark, 4.83/5.87 light); residual theme buttons and close hover | UX-008, UX-017 |
| UI-006 Empty state / banner hide actions (P1) | **Fixed** (`aura_empty_state.dart:85-106`, `aura_banner.dart:51-66`; test *ran*, passed); compact failure view residual | UX-007 |
| UI-007 Missing Retry / raw errors (P1) | Fixed on Chat, Knowledge, Engineer home, Approvals; residual Automations and the Knowledge delete banner (`knowledge_view_model.dart:259` shows server `e.message`) | UX-009; Knowledge banner folds into UX-003's failure path |
| UI-008 Desktop chat phase 2 (P1) | Partly built (`/` actions, `@` mentions, history) | UX-005 |
| UI-009 No-JS message hidden (P1) | **Fixed** (`web/index.html:61,72`; `web_shell_test` *ran*, passed). Not re-probed in a browser | — |
| UI-010 Console light pills (P1) | **Fixed** (*computed* 6.70/6.20/5.73 on card); spec not run | — |
| UI-011 Approval card states (P1) | **Fixed** (`engineer_confirmation_card.dart:226-296`, `approval_gate.dart:40-55`) | — |
| UI-012 Phone file view / cloud client (P1) | Mostly fixed (`engineer_file_page.dart:205-225`, `engineer_file_repository.dart:161-223`) | UX-004 |
| UI-015 | Commits `c02549cd`, `633ed089`; `keyboard_access_test` *ran*, passed; not re-read in depth | — |
| UI-016 | Changed: git ref chips fixed; terminal still fixed dark (`terminal_view.dart:28-36`, owner question Q-6); Analytics open | UX-016 |
| UI-017 | Still open (no goldens; `tool/check_contrast.dart` cited at `aura_palette.dart:333` does not exist) | UX-015 |
| UI-018 / 019 / 020 / 024 / 027 | Still open | UX-011 / 010 / 014 / 012 / 013 |
| UI-026 | Mostly fixed (`onboarding_page.dart:52-66`) | — |
| UI-028 | Fixed (theme colour `#0f0c1b`) | — |
| UI-035 | Fixed for `AuraSkeleton` and motion widgets | — |

## Accepted risks (owner: product owner)

| Risk | From | UI consequence |
|---|---|---|
| Pairing key redeemed by the IDE app, not the daemon | R3 | None; the daemon's confirm switches (D2) stay; record in ADR (UX-006) |
| Pre-approved tools run on tainted unattended runs | R9c-taint | The pre-approval picker must disclose it and the run summary must flag it (FR-UX-08) |

## Open questions for the owner

| ID | Question | Recommendation | Blocks |
|---|---|---|---|
| Q-1 | Apply R1 (confirm + Undo) to Projects delete too? | Yes, for consistency | UX-103 |
| Q-2 | Labels for the two "Projects" pages (personal vs Engineer linked repositories) | Keep "Projects" for personal; rename Engineer's to "Linked folders" or "Repositories" | UX-104, UX-109 |
| Q-3 | Does the desktop build show personal Projects (add `/projects` to `_desktopScreens`)? | Phone and web only for this release | UX-104 |
| Q-4 | Is a standalone project list enough for "release quality", given Tasks and Goals are hidden and the server model describes a project as "a container for tasks" (`aura_backend/infrastructure/db/models.py:196`)? | Yes for this release: title, description, status, target date, full edit | UX-101 scope |
| Q-5 | Localize push text on the server (by stored user language) or render it on the device from a typed data message? | Server-side by user language: works when the app is killed and on iOS without a notification service extension | UX-032 |
| Q-6 | IDE terminal in light theme: stay fixed dark or follow the theme (F-8)? | Follow the design | UX-016 family, minor |
