# UI/UX module: requirements and acceptance criteria (2026-12-10)

Base `main` at `a4db16dd`. Decision IDs (R1, D-5 and so on) refer to
[02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).
Paths: Flutter relative to `aura_client/`, console to `aura_admin/`, backend to `aura_backend/`.

**ID scheme.** `UXR-` = experience requirements (conformance, states, destructive actions, navigation);
`FR-UX-` = functional UI requirements; `NFR-UX-` = non-functional (accessibility, localization, fonts,
performance, test gates). Gap IDs (`UX-0xx`, `UX-1xx`) are a separate series in `04-gap-and-risk-register.md`.

**MUST** = required for production. **SHOULD** = required before general availability unless the owner waives it.

**Standard test tools named below.** Flutter: widget tests; `matchesGoldenFile` goldens; `meetsGuideline` with
`textContrastGuideline`, `androidTapTargetGuideline`, `iOSTapTargetGuideline`, `labeledTapTargetGuideline`;
semantics finders (`find.bySemanticsLabel`, `tester.getSemantics`). Console: Playwright e2e with an axe
check. Device steps are owner-only and listed in `05-implementation-plan.md`.

---

## 1. Experience requirements (UXR)

### UXR-01 Design conformance (MUST)
Every designed screen matches its design in light and dark, English and Arabic.
- **Rationale:** No signed-in screen has been compared with its design (UX-001); "built" is not "proven".
- **Acceptance criteria:**
  1. A committed report in `docs/reports/` gives MATCH / PARTIAL / DEVIATES for each of the 24 designs in
     `docs/reports/client-ui-conformance-2026-12-06.md` (designs under `docs/design/aura-ide/` and
     `docs/design/aura-phone/`), for light × dark × en × ar, captured on a real phone and the Windows IDE.
  2. No DEVIATES remains without an owner-approved waiver.
  3. Golden tests exist for each principal screen (Copilot empty and with messages, Engineer home, Engineer
     session with an approval card, Knowledge, You hub, IDE workspace, IDE agent panel) in light/dark and en/ar.
- **Source:** UX-001; CLAUDE.md "built, not proven" rule.

### UXR-02 Complete states on every data screen (MUST)
Each screen that loads data shows loading, empty, error with Retry, and offline states; errors are plain,
localized words, never exception text.
- **Acceptance criteria:**
  1. A widget test per screen feeds a thrown `SocketException` and a server 500 and finds a localized message
     and a Retry control; no string containing `Exception`, `Error:` or a stack fragment is rendered.
  2. The compact `AuraFailureView` exposes Retry as its own semantics node (see NFR-UX-03).
- **Source:** UX-007, UX-009, UX-021, UX-105.

### UXR-03 Destructive actions are confirmed and undoable (MUST)
Deleting a Knowledge document or a memory asks first, naming the item, and then offers Undo before the
server delete happens.
- **Rationale:** R1 chose **both** a confirmation and an Undo. Chat deletes already use `deleteWithUndo`
  (`lib/features/chat/presentation/widgets/chat_sidebar.dart:194-201`).
- **Acceptance criteria:**
  1. Tapping delete opens an `AuraDialog` that names the document or memory; Cancel leaves it untouched.
  2. Confirming hides the item and shows an `AuraSnackbar` with Undo; the server delete call is not made until
     the Undo window closes (widget test with a fake repository counts calls).
  3. Undo restores the item and makes no delete call.
  4. A failed server delete brings the item back and shows a localized message (no server text).
  5. **Projects (SHOULD, by analogy to R1; owner to confirm):** same pattern for deleting a project (UX-103).
- **Source:** R1; UX-003, UX-023, UX-103.

### UXR-04 Hidden surfaces are unreachable (MUST)
Today, Life Hub, **Goals** and **Automations** have no visible entry and cannot be opened by URL on any build.
- **Acceptance criteria:**
  1. `isReachableRoute('/goals', desktop: false)` and `isReachableRoute('/automations', desktop: false)` are
     false (unit test beside `test/core/routing/desktop_ide_route_test.dart`).
  2. Opening `/goals` or `/automations` redirects to the landing route.
  3. No You-hub tile, command-palette destination or rail shortcut points at them (widget tests on
     `SettingsPage`, the command palette and the rail).
  4. Automations stays hidden after recurring/triggered runs ship; those are managed on each agent's page (R7).
- **Source:** R6 (Goals), R7 (Automations), Today/Life Hub plan 2026-11-17; UX-030, UX-031.

### UXR-05 Projects at release quality (MUST)
Projects is a first-class page with a navigation entry, full create/read/update/delete, and the same quality
bar as Knowledge and Memory.
- **Acceptance criteria:**
  1. **Entry:** a You-hub tile and a command-palette destination open `/projects` on phone and web; on a wide
     window a rail shortcut is SHOULD. Whether the desktop build shows Projects is an owner question (Q-3 in the
     register); until answered, desktop keeps it unreachable.
  2. **Edit:** the row menu's Edit opens a form prefilled with title, description, status and target date;
     saving writes through `updateProject` and enqueues a sync upsert (repository test).
  3. **Status change** is possible without the full form (for example a status menu), and the card shows the
     status as text, not only as icon colour.
  4. **Validation:** an empty title shows an inline localized error; Create is disabled while saving; a failed
     save keeps the dialog open and shows a localized message.
  5. **Delete:** per UXR-03 item 5.
  6. **States:** loading uses `AuraSkeleton`; empty uses `AuraEmptyState` with a create action; error keeps
     `AuraFailureView` with Retry.
  7. **Header:** the page has a normal title bar with back navigation; no sign-out button and no "Welcome back"
     greeting on this page.
  8. **Design system:** `AuraDialog`, `AuraTextField`, `AuraButton`, `AuraCard`/`AuraListTile` replace the raw
     Material widgets.
  9. **l10n:** dates formatted with `DateFormat` for the current locale; every string in both ARB files.
  10. **Accessibility:** each row's menu button is labelled with the project name; `meetsGuideline` text
      contrast and tap-target checks pass on the page in light and dark.
  11. **Naming:** the personal Projects page and the Engineer "Projects" page have distinct labels (UXR-06).
  12. **Tests:** widget tests cover list, empty, error, create (success, empty title, failure), edit, status
      change, delete with confirm and Undo; a repository test covers the outbox rows for upsert and delete; a
      sync round trip (pull of a project created elsewhere) is covered by a test against the in-memory sync
      fixture.
- **Source:** R6; UX-101 to UX-113.

### UXR-06 One label, one destination (MUST)
No two different pages share the same visible title in navigation.
- **Acceptance criteria:** a test over the You hub, Engineer menu and command palette destinations asserts the
  set of visible labels has no duplicates pointing at different routes.
- **Source:** UX-109.

### UXR-07 Unsaved input is not lost silently (SHOULD)
Forms with typed content (Projects create/edit, agent schedule editor, custom agent editor) ask before
discarding on back or barrier tap.
- **Acceptance criteria:** widget test: type, press back, a discard dialog appears; Cancel keeps the text.
- **Source:** dimension "Data integrity" in the findings; only the second-factor dialog guards today.

---

## 2. Functional UI requirements (FR-UX)

### FR-UX-01 Every push opens the page where the user can act (MUST)
- **Rationale:** The approval alert, the most important one, opens the wrong page for IDE and cloud sessions (UX-002).
- **Acceptance criteria:**
  1. The backend's `approval_needed` payload carries `session_kind` (`local`, `ide`, `cloud`, and for R9c
     unattended runs `agent_run`) and `link_id` where relevant.
  2. A contract test feeds the exact payload the backend builds (shared fixture, not a hand-written map) through
     `routeForPush` and asserts the route for each kind.
  3. New push types introduced by R9b (auto-pause after 3 failures) and R9c (unattended approval waiting) route
     to the agent's page and the paused run respectively.
  4. Owner device check: tap an approval push from an IDE turn, a cloud turn and a local turn; each opens the
     page that shows the approval card.
- **Source:** UX-002; R9b, R9c.

### FR-UX-02 Lock-screen push text is generic and localized (MUST)
- **Acceptance criteria:**
  1. Every Engineer and agent push uses a fixed generic title and body; no action headline, file name, tool
     argument or goal text (R8).
  2. The text appears in the user's app language (English or Arabic), either via client-side rendering of a
     typed data message or via server localization keyed on the user's language. A test asserts both languages
     for every push type.
  3. `PUSH_INCLUDE_DETAIL` cannot enable detail in production (setting removed, or refused at start when
     `AURA_ENVIRONMENT` names production); a backend test pins it.
  4. Detail is visible only inside the app after opening the push.
- **Source:** R8; UX-032.

### FR-UX-03 Approve a paused cloud session on the phone (MUST)
- **Acceptance criteria:**
  1. `cloud_session_page.dart` shows the same approval card as local sessions, with expiry, offline and blocked
     states (reusing `engineer_confirmation_card.dart`).
  2. Approve and Reject call a server-checked cloud approve route (backend work, ADR-072); the card shows
     progress and the server's outcome.
  3. The "Approving from the cloud isn't available yet" message (`app_en.arb:9632`) is removed.
  4. Staging E2E: start a cloud turn that needs approval, approve on the phone, the bound call runs.
- **Source:** R2; UX-004.

### FR-UX-04 Tool chips show executed calls and their outcome (MUST)
- **Acceptance criteria:**
  1. A chip appears only for a call that the kernel executed or held, not for the model's intent alone.
  2. Each chip shows one of: done, failed, refused, awaiting approval, as **text and icon** (not colour only).
  3. Its semantics label reads "<tool name>, <outcome>" in the current language.
  4. Awaiting approval links to the approval card.
  5. Widget tests for each outcome; a contract test on the stream frame that carries outcomes (backend work).
- **Source:** R16; UX-033.

### FR-UX-05 Settings lists the user's enabled tools (MUST)
- **Acceptance criteria:**
  1. A page under You lists every tool the user can use, from `GET /api/v3/tools`, with its description and
     whether it needs approval.
  2. Loading, empty and error states per UXR-02.
  3. Localized; reachable from the You hub and the command palette.
- **Source:** R16; UX-033.

### FR-UX-06 Stop all is reachable by every user (MUST)
- **Acceptance criteria:**
  1. A Stop all control is reachable from the You hub and the command palette on phone, web and desktop, in
     addition to the Engineer run-history page (`run_history_page.dart:73-94`).
  2. It asks first (existing `stop-all-confirm` dialog), then shows the per-kind counts the server returns
     (running turns, sub-tasks, desktop sessions, queued, scheduled, awaiting approval, held analyst plans; D-5).
  3. Widget test: the control exists on the You hub for a user with no Engineer history; result counts render.
- **Source:** D-5; Agents audit AG-113; UX-034.

### FR-UX-07 Schedules and triggers on each agent's own page (MUST)
- **Acceptance criteria:**
  1. Each custom agent's page lets its owner add, edit, pause, resume and delete a schedule and an event trigger.
  2. The schedule picker cannot choose less than one hour between runs; the server's refusal is still shown in
     words if it disagrees.
  3. Trigger choices are limited to AURA-internal events (document added, task/run finished or failed, memory
     saved) and GitHub events (R9a). No mail/calendar, no webhook option.
  4. The page shows the plan's cap on active schedules/triggers and how many are used; adding past the cap
     explains why it is refused.
  5. A missed occurrence shows as "skipped", not as a failure.
  6. After 3 consecutive failures the agent shows "Paused after 3 failed runs" with the last error kind and a
     Resume control; a push is sent (FR-UX-01 item 3).
  7. A run history list on the page shows each occurrence (ran, skipped, failed, waiting for approval with its
     expiry, expired) and states that history is kept for 90 days (R12).
- **Source:** R7, R9, R9a, R9b, R12; UX-035.

### FR-UX-08 Pre-approval picker for unattended runs (MUST)
- **Acceptance criteria:**
  1. The agent's page lets its owner pick specific tools that may run without asking in unattended runs (R9c);
     there is no "all tools" option.
  2. The picker states, in plain words, that pre-approved tools also run after the agent has read third-party
     content (R9c-taint, accepted risk).
  3. A run summary marks each pre-approved call made on a run that read third-party content.
  4. Any step outside the pre-approval pauses the run; the paused run shows its expiry (before the next
     occurrence; 24 h for triggers).
- **Source:** R9c, R9c-taint; UX-036.

### FR-UX-09 Team agents (MUST)
- **Acceptance criteria:**
  1. In a team workspace, team agents are listed separately from personal agents.
  2. Only team admins see create, edit, delete, schedule and pre-approve controls; members see Run only
     (widget test per role; server refuses regardless).
  3. The page states that runs are billed to the team workspace's plan and use team data only for
     scheduled/triggered runs.
  4. An agent whose author left the team still appears and runs.
- **Source:** R13, R13a; UX-037.

### FR-UX-10 Console support view is metadata-only (MUST)
- **Acceptance criteria:**
  1. Support staff see state, timings, error kind, tokens and tool names for a user's runs; no prompt, output or
     file content.
  2. Content is shown only for a run the user consented to; the app offers the consent per run and the console
     shows whether consent exists.
  3. Playwright test asserts no content field is rendered without consent.
- **Source:** R11; UX-038.

### FR-UX-11 Export wording is accurate (MUST)
- **Acceptance criteria:**
  1. The account data explainer (`accountDataExplainer`, `app_en.arb:8275`, and Arabic) lists the same
     categories that erasure removes, including team-agent runs the user started and feedback ratings (R21).
  2. No user-facing text, in the app or inside the export file (`aura_core/api/export.py:288`), claims
     "end-to-end encrypted"; the replacement wording is agreed with the Storage owner.
  3. A test greps both ARB files and the export builder for "end-to-end".
- **Source:** R21; UX-039.

### FR-UX-12 IDE agent panel phase 2 (MUST)
- **Acceptance criteria:** Accept all / Reject for a turn's edits, `+N −M` counts per file, project and branch
  pickers, task-branch commit, and the "phone is in this chat" banner exist, each with a widget test, and match
  `docs/design/aura-ide/agent-conversation.jpg` and `agent-popovers.jpg` in the UXR-01 report. The panel uses a
  desktop composer, not `ChatComposer(isMobile: true)` (`lib/desktop/agent/agent_panel.dart:296-298`).
- **Source:** UX-005.

### FR-UX-13 Remote-control pairing record (SHOULD)
- **Acceptance criteria:** `docs/architecture/073-remote-control-pairing.md` is Accepted with R3's accepted risk
  (owner: product owner) recorded; the duplicate ADR number 073 is resolved. No UI change.
- **Source:** R3; UX-006.

---

## 3. Non-functional requirements (NFR-UX)

### NFR-UX-01 Text contrast meets WCAG 2.x AA (MUST)
- **Thresholds:** at least **4.5:1** for normal text; at least **3:1** for large text (18 pt regular or 14 pt
  bold and larger), in all four Flutter palettes (`dark`, `light`, `engineerDark`, `engineerLight`) and the
  console in light and dark.
- **Current numbers (computed, not rendered):** theme `ElevatedButton`/`FAB` white on `#6366F1` = **4.47:1**
  (fails, UX-008); `brandFill` = 6.29:1 (passes); raw Automations snackbars 2.64:1 and 2.54:1 (UX-009); console
  dark `--faint` on hover 4.09:1 (UX-029, usage unverified); snackbars 4.69 to 7.60:1 (pass); console pills
  light 5.73 to 6.70:1 (pass).
- **Acceptance criteria:**
  1. Every text pair the theme uses is listed in `aaTextPairs` and `test/design_system_contrast_test.dart` checks
     each at 4.5:1 (or 3:1 when marked large).
  2. `meetsGuideline(textContrastGuideline)` passes on each principal screen in light and dark.
  3. Console: `tests/unit/pill-contrast.spec.ts` and an axe run report no contrast violation.
- **Source:** UX-008, UX-009, UX-016, UX-029; WCAG 1.4.3.

### NFR-UX-02 Non-text contrast at least 3:1 (MUST)
Icons that carry meaning, control boundaries and focus indicators reach 3:1 against their background.
- **Acceptance criteria:** palette test for the IDE close-button hover (today 2.77:1, UX-017) and git graph lane
  colours in light (today 1.34 to 1.69:1, UX-018; SHOULD, since a text label also carries the meaning).
- **Source:** WCAG 1.4.11.

### NFR-UX-03 Every control is exposed to screen readers (MUST)
- **Acceptance criteria:**
  1. `meetsGuideline(labeledTapTargetGuideline)` passes on principal screens.
  2. Semantics test finds a tappable, labelled Retry in compact `AuraFailureView` (UX-007).
  3. Row menus name their row (Projects, UX-110).
  4. Owner pass with TalkBack (Android), VoiceOver (iOS), NVDA or Narrator (Windows IDE) and a browser screen
     reader on `/app/` over the principal flows, recorded in `docs/reports/`.
- **Source:** UX-007, UX-110; WCAG 4.1.2.

### NFR-UX-04 Tap targets (MUST)
At least 48×48 dp on Android and 44×44 pt on iOS for every interactive control.
- **Acceptance criteria:** `meetsGuideline(androidTapTargetGuideline)` and `iOSTapTargetGuideline` pass on the
  chat screen (today `VisualDensity.compact` actions at `message_bubble.dart:424,439,461,649` and a 40×40 header
  button at `chat_header_action_button.dart:23-26`, UX-011) and the other principal screens.
- **Source:** UX-011.

### NFR-UX-05 Text scale to 200% (MUST)
- **Acceptance criteria:** `test/ux/text_scale_test.dart` extended from sign-in, Copilot empty and You hub to
  Engineer home, Engineer session, the approval card, Knowledge and Projects at 2.0× with no overflow error.
- **Source:** UX-015; WCAG 1.4.4.

### NFR-UX-06 Every user-visible string is localized (MUST)
- **Acceptance criteria:**
  1. Plan-limit messages and month names move to ARB (`aura_failure.dart:162-228`); a test renders a plan-limit
     failure in Arabic.
  2. Dates use `DateFormat` with the current locale (no `toString().split(' ')`; UX-111; no hard-coded `en_US`).
  3. `letterSpacing` is zero when the text direction is RTL.
  4. The console Engineer page translates a reason code client-side instead of showing English server text (UX-025).
  5. A native Arabic speaker reviews the principal screens (owner step).
- **Source:** UX-010, UX-019, UX-020, UX-021, UX-025, UX-111.

### NFR-UX-07 RTL layout (MUST)
- **Acceptance criteria:** `test/ux/rtl_layout_test.dart` (passing today) extended to Projects, the agent page
  and the enabled-tools page; Arabic goldens per UXR-01.

### NFR-UX-08 Brand fonts are bundled (MUST)
- **Acceptance criteria:**
  1. Outfit (app) and Inter (IDE) are committed assets declared in `pubspec.yaml` next to Cairo.
  2. `GoogleFonts.config.allowRuntimeFetching = false` is set before the first frame; a test asserts it.
  3. Owner check: first launch in airplane mode shows the brand typeface.
  4. SHOULD: `fonts.googleapis.com` and `fonts.gstatic.com` are removed from the `/app/` CSP once nothing
     fetches from them, and `node scripts/web-app-smoke.js <url>` still shows no violation.
- **Source:** R5; UX-012.

### NFR-UX-09 Reduced motion (MUST)
Animated components honour the platform's reduced-motion setting.
- **Acceptance criteria:** existing tests for `AuraSkeleton` and motion widgets keep passing; new animated
  widgets (outcome chips, agent page) are covered.

### NFR-UX-10 Colour is never the only signal (MUST)
- **Acceptance criteria:** Projects status (UX-106) and tool outcomes (FR-UX-04) show text or an icon with a
  label as well as colour.
- **Source:** WCAG 1.4.1.

### NFR-UX-11 Long lists build lazily (SHOULD)
- **Acceptance criteria:** Knowledge library and the host file browser use `ListView.builder` or paging (UX-022);
  owner profile on a mid-range Android phone with 1,000 documents shows no frame over 16 ms during scroll
  (owner step).

### NFR-UX-12 Console accessibility (MUST)
- **Acceptance criteria:**
  1. Command palette uses combobox/listbox/option roles with `aria-selected` and `aria-activedescendant`.
  2. A skip link moves focus to `<main>`.
  3. A Playwright axe check on each console page reports no serious or critical violation.
  4. Console lint, typecheck, build and e2e run green (not run in this audit).
- **Source:** UX-014.

### NFR-UX-13 Test gates catch this class of defect (MUST)
- **Acceptance criteria:**
  1. Goldens and `meetsGuideline` checks per UXR-01 and NFR-UX-01/03/04 are in `aura_client/test`.
  2. The legacy colour ratchet also scans `lib/desktop`; ratchets cap raw `SnackBar(`, `AlertDialog(` and
     `TextField(` counts (UX-028).
  3. Widget tests pump `NotificationCenter`, `LiveVoicePage` and `AnalyticsPage` at least once.
- **Source:** UX-015, UX-028.

### NFR-UX-14 Light theme has no fixed-dark pages (SHOULD)
- **Acceptance criteria:** Analytics uses `AuraPalette.of(context)` (today `AuraTheme.background`,
  `analytics_page.dart:27`, UX-016); a light-theme golden.

### NFR-UX-15 Status documents match the code (SHOULD)
- **Acceptance criteria:** `docs/status/MOBILE_APP_STATUS.md`, `WEB_CONSOLE_STATUS.md` and
  `DESKTOP_APP_STATUS.md` carry current counts and dates (UX-013).
