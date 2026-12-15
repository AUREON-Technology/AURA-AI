# UI/UX module: implementation plan (2026-12-10)

Base `main` at `a4db16dd`. This is a plan only; nothing here has been built. Requirement IDs are in
`03-requirements-and-acceptance-criteria.md`; gap IDs in `04-gap-and-risk-register.md`; decision IDs in
[02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).
Paths: Flutter relative to `aura_client/`, console to `aura_admin/`, backend to `aura_backend/`.

**Owner-only steps** are marked **[OWNER]**: they need a person, a signed-in account, a device or a decision and
cannot be done by an agent in this environment.

**Blocks production?** "Yes" means the work package must be done (and verified) before the module can be
called production-ready.

## Dependency summary (backend and other modules)

| Backend / module work | Owner audit | Needed by |
|---|---|---|
| Approval push payload carries `session_kind` (`local`/`ide`/`cloud`/`agent_run`) and `link_id` (`aura_core/push/notifier.py:84-104`, caller `aura_core/kernel/kernel.py:3619-3627`) | this audit (small backend change) | WP-UX-02 |
| Push text localized by user language; `PUSH_INCLUDE_DETAIL` refused in production (`aura_core/config/settings.py:2166-2173`) | this audit + Q-5 | WP-UX-02 |
| Cloud approve route with checkpoint/restore (ADR-072 §50-51; `aura_core/api/cloud_sessions.py`) | Engineer / Agents | WP-UX-04 |
| Per-call tool outcome frame on the chat stream | Tools | WP-UX-08 |
| Stop-all extended to every pending kind with per-kind counts (D-5, `aura_core/api/v3.py:2974`) | Agents (AG-101) | WP-UX-09 |
| Agent schedules/triggers API with R9b guardrails; pre-approval storage; R9c-taint ADR; team-owned agents (R13a) | Agents (AG-125 and related) | WP-UX-10 |
| Support metadata fields and per-run consent (R11) | Agents | WP-UX-15 |
| Export mirrors erasure; replacement for the "end-to-end encrypted" text (`aura_core/api/export.py:288`) | Storage | WP-UX-15 |
| Staging backend and a test account | [OWNER] | WP-UX-01 |

---

## Release blockers

### WP-UX-01 Design-conformance capture and screen-reader pass
- **Closes:** UX-001 (P0). **Requirements:** UXR-01, NFR-UX-03 item 4, NFR-UX-06 item 5.
- **Steps:**
  1. [OWNER] Provide a staging backend URL and sign in to a test account on the Windows IDE and on an Android phone.
  2. [OWNER] Allow switching the Windows theme and language during the run.
  3. Capture each of the 24 designs (`docs/design/aura-ide/*.jpg`, `docs/design/aura-phone/*.jpg`) in light and
     dark, English and Arabic; record MATCH / PARTIAL / DEVIATES with notes (the WP-01 prompt in
     `docs/module-readiness/client-ui/all-clients/2026-12-06/wp-01-local-session-prompt.md` is the procedure).
  4. [OWNER] Screen-reader pass: TalkBack on the phone, NVDA or Narrator on the IDE, a browser screen reader on
     `/app/`; VoiceOver on iOS when an iOS build exists.
  5. [OWNER] Native Arabic review of the principal screens.
  6. Commit the report to `docs/reports/`.
- **Acceptance:** UXR-01 items 1-2; every DEVIATES fixed or waived by the owner.
- **Test strategy:** manual capture plus the goldens from WP-UX-11 to keep it from regressing.
- **Blocks production:** Yes.

### WP-UX-02 Push routing and push wording
- **Closes:** UX-002 (P1), UX-032 (P2). **Requirements:** FR-UX-01, FR-UX-02.
- **Steps:**
  1. Backend: pass `session_kind` and `link_id` from the kernel's approval hold into `notify_approval_needed`;
     add `agent_run` for unattended runs (R9c) and the auto-pause push (R9b).
  2. Shared fixture of every push payload the backend builds; client test runs each through `routeForPush`.
  3. Decide Q-5, then localize titles and bodies (en, ar); remove the action headline path or refuse
     `PUSH_INCLUDE_DETAIL` in production.
  4. [OWNER] Device check: tap approval pushes from IDE, cloud and local turns; read the lock screen in Arabic.
- **Acceptance:** FR-UX-01 items 1-4; FR-UX-02 items 1-4.
- **Test strategy:** backend unit tests on payloads; client contract test; device check.
- **Blocks production:** Yes (UX-002).

### WP-UX-03 Delete protection (R1)
- **Closes:** UX-003 (P1), UX-103 (P1, after Q-1), UX-023 (P3).
- **Steps:**
  1. A shared helper: `AuraDialog` confirmation naming the item, then `deleteWithUndo` (reuse the chat one).
  2. Apply to Knowledge documents (`knowledge_center_page.dart:281-286`) and memories (`memory_page.dart:130-160`).
  3. Apply to Projects (`projects_page.dart:140,272-273`) once Q-1 is answered.
  4. Replace the Knowledge delete-failed banner's server text (`knowledge_view_model.dart:259`) with a localized message.
  5. Delete the unreferenced `memory_bank_dialog.dart`.
- **Acceptance:** UXR-03 items 1-5.
- **Test strategy:** widget tests with fake repositories counting delete calls across Cancel, Confirm, Undo and
  window expiry; failure path.
- **Blocks production:** Yes.

### WP-UX-04 Approve cloud sessions on the phone (R2)
- **Closes:** UX-004 (P1). **Requirement:** FR-UX-03.
- **Depends on:** backend cloud approve route (Engineer/Agents).
- **Steps:** reuse `engineer_confirmation_card.dart` on `cloud_session_page.dart`; wire Approve/Reject; remove
  `engineerCloudApprovalNotYet`; push routing from WP-UX-02.
- **Acceptance:** FR-UX-03 items 1-4.
- **Test strategy:** widget tests for every card state on the cloud page; [OWNER] staging E2E.
- **Blocks production:** Yes.

### WP-UX-05 IDE agent panel phase 2
- **Closes:** UX-005 (P1). **Requirement:** FR-UX-12.
- **Steps:** Accept all / Reject, per-file `+N −M`, project and branch pickers, task-branch commit, "phone is in
  this chat" banner, desktop composer in `lib/desktop/agent/agent_panel.dart`.
- **Acceptance:** FR-UX-12; captured in WP-UX-01.
- **Test strategy:** widget tests per control; `test/desktop/keyboard_access_test.dart` extended.
- **Blocks production:** Yes.

### WP-UX-06 Hide Goals and Automations (R6, R7)
- **Closes:** UX-030 (P1), UX-031 (P2), UX-009 (P3), UX-024 (closed).
- **Steps:**
  1. Exclude `/goals` and `/automations` in `isReachableRoute` (`router.dart:775-782`); add redirects to
     `appLandingRoute` like `/life` (`router.dart:862-878`).
  2. Remove the You-hub tile (`settings_page.dart:177-184`), palette destination (`command_palette.dart:33`)
     and rail shortcut (`router.dart:572-576`).
  3. Keep or remove the Gmail/Drive/GitHub view models depending on `auth_provider.dart:7-9`'s use.
- **Acceptance:** UXR-04 items 1-4.
- **Test strategy:** routing unit tests; widget tests asserting no entry.
- **Blocks production:** Yes (UX-030).

### WP-UX-07 Projects to release quality (R6)
- **Closes:** UX-101, UX-102, UX-104 (P1); UX-105 to UX-110 (P2); UX-111 to UX-113 (P3). UX-103 via WP-UX-03.
- **Prerequisites:** [OWNER] answer Q-2 (labels), Q-3 (desktop), Q-4 (scope).
- **Steps:**
  1. Navigation: You-hub tile, palette destination, wide-window rail shortcut; distinct label from the Engineer
     page (UXR-06).
  2. Page: title bar with back; remove greeting and sign-out; design-system components; `AuraSkeleton`;
     `AuraEmptyState` with a create action.
  3. Create/edit form shared, prefilled for edit; inline validation; busy state; failure stays in the dialog;
     controllers disposed; starting states limited to active / on hold.
  4. Status: text chip on the card; quick status change from the row menu; explicit sort order.
  5. Row menu labelled with the project name; locale-aware dates.
  6. Remove or implement `projectCategoryFilterProvider`.
  7. Tests: widget (list, empty, error, create success/empty/failure, edit, status change, delete confirm/Undo),
     repository (outbox rows for upsert and delete), sync pull of a project made elsewhere (in-memory fixture),
     text scale 2.0, RTL, contrast and tap-target guidelines.
- **Acceptance:** UXR-05 items 1-12; UXR-06.
- **Test strategy:** as step 7; golden in light/dark × en/ar; captured in WP-UX-01.
- **Blocks production:** Yes (R6 makes Projects release scope).

### WP-UX-08 Tool outcome chips and enabled-tools page (R16)
- **Closes:** UX-033 (P1). **Requirements:** FR-UX-04, FR-UX-05.
- **Depends on:** per-call outcome frame (Tools).
- **Steps:** chip model keyed on executed calls with outcome; text + icon; semantics label; link from "awaiting
  approval" to the card; new You page listing `GET /api/v3/tools` with description and approval flag.
- **Acceptance:** FR-UX-04 items 1-5; FR-UX-05 items 1-3.
- **Test strategy:** widget tests per outcome; contract test on the frame; golden of a message with all four outcomes.
- **Blocks production:** Yes.

### WP-UX-09 Stop all for every user (D-5)
- **Closes:** UX-034 (P1). **Requirement:** FR-UX-06.
- **Depends on:** D-5 backend response with per-kind counts (Agents, AG-101).
- **Steps:** move the confirm + call from `run_history_page.dart:73-94` into a shared action; add to the You hub
  and command palette on every build (desktop included); render per-kind counts.
- **Acceptance:** FR-UX-06 items 1-3.
- **Test strategy:** widget tests for a user with no Engineer history; counts rendering.
- **Blocks production:** Yes.

### WP-UX-10 Agent page: schedules, triggers, pre-approvals, run history, team agents
- **Closes:** UX-035, UX-036, UX-037 (P1). **Requirements:** FR-UX-07, FR-UX-08, FR-UX-09.
- **Depends on:** Agents scheduling/trigger API with R9b guardrails; pre-approval storage; **the R9c-taint ADR
  must exist before the picker is built**; team-owned agents (R13a); D-4 membership rechecks.
- **Steps:**
  1. Agent detail page under `/custom-agents/<id>`.
  2. Schedule editor (hourly minimum), trigger picker (AURA-internal + GitHub only), cap display, pause/resume,
     auto-paused banner with Resume.
  3. Run history list with ran / skipped / failed / waiting (expiry) / expired; 90-day statement.
  4. Pre-approval picker of named tools with the R9c-taint disclosure; run-summary flag.
  5. Team agents: team list, admin-only controls, billing statement, survives author leaving.
  6. Localize everything; R6-style quality bar (states, design system, tests).
- **Acceptance:** FR-UX-07 items 1-7; FR-UX-08 items 1-4; FR-UX-09 items 1-4.
- **Test strategy:** widget tests per state and per role (admin vs member); goldens; [OWNER] staging run of a
  schedule and a GitHub trigger.
- **Blocks production:** Yes (R9 and R13 are in this release by decision).

---

## Before general availability

### WP-UX-11 Contrast, semantics and test gates
- **Closes:** UX-007, UX-008, UX-011, UX-015, UX-016 (P2); UX-017, UX-018, UX-028 (P3).
- **Steps:** compact failure view semantics; theme buttons on `brandFill`; tap-target minimums in chat; Analytics
  on the palette; close-button hover on `onDanger`; light lane colours; ratchets on `lib/desktop` and raw widgets;
  goldens and `meetsGuideline` (text contrast, Android/iOS tap target, labelled tap target) on principal screens;
  text scale 2.0 on five more screens; pump `NotificationCenter`, `LiveVoicePage`, `AnalyticsPage`.
- **Acceptance:** NFR-UX-01 to NFR-UX-05, NFR-UX-13, NFR-UX-14.
- **Blocks production:** No (P2/P3), but required for GA.

### WP-UX-12 Localization and wording
- **Closes:** UX-010 (P2); UX-019, UX-020, UX-021, UX-025, UX-026 (P3).
- **Steps:** plan-limit text and month names to ARB; locale `DateFormat`; zero `letterSpacing` in RTL; sign-in
  headings per mode; own string for the approval-toggle failure; generic fallbacks for hostd/editor errors;
  console reason codes; check `<html lang>` on web with a screen reader.
- **Acceptance:** NFR-UX-06, NFR-UX-07.
- **Test strategy:** `test/l10n` cases rendering each in Arabic; [OWNER] native Arabic review (shared with WP-UX-01).
- **Blocks production:** No.

### WP-UX-13 Bundle brand fonts (R5)
- **Closes:** UX-012 (P2). **Requirement:** NFR-UX-08.
- **Steps:** add Outfit and Inter font files and licences; declare in `pubspec.yaml`; set
  `GoogleFonts.config.allowRuntimeFetching = false`; then remove Google Fonts hosts from the `/app/` CSP and run
  `node scripts/web-app-smoke.js <url>`.
- **Acceptance:** NFR-UX-08 items 1-4; [OWNER] airplane-mode first launch.
- **Blocks production:** No (decided, P2).

### WP-UX-14 Console accessibility and console checks
- **Closes:** UX-014 (P2), UX-029 (P3).
- **Steps:** combobox/listbox roles; skip link; axe in Playwright; `--faint`/hover fix if used; run
  `npm run lint`, typecheck, `npm run build`, `npm run test:e2e` and the pill-contrast spec from an installed
  checkout (they were not run in this audit).
- **Acceptance:** NFR-UX-12.
- **Blocks production:** No.

### WP-UX-15 Export wording and support view (R21, R11)
- **Closes:** UX-039 (P2), UX-038 (P3).
- **Depends on:** Storage (export contents) and Agents (support metadata, consent).
- **Steps:** new explainer text in en/ar listing what erasure removes; remove "end-to-end encrypted" from the
  export builder; console shows timings, error kind, tokens; consent request in the app and indicator in the console.
- **Acceptance:** FR-UX-10, FR-UX-11.
- **Blocks production:** No for UX-038; **UX-039 should land with the Storage export change** because the false
  claim ships inside every export.

### WP-UX-16 Documentation
- **Closes:** UX-013 (P2), UX-006 (P3).
- **Steps:** refresh the three `docs/status/` files; mark the remote-control ADR Accepted with R3's accepted risk;
  renumber one of the two ADR-073 files.
- **Acceptance:** NFR-UX-15, FR-UX-13.
- **Blocks production:** No.

---

## After launch

### WP-UX-17 Performance and polish
- **Closes:** UX-022, UX-027 (P3); Q-6.
- **Steps:** `ListView.builder`/paging in Knowledge and the host file browser; "unknown" state for the approval
  toggle; IDE terminal theme per Q-6.
- **Acceptance:** NFR-UX-11; [OWNER] profile on a mid-range Android phone.
- **Blocks production:** No.

---

## Other owner-only steps (not tied to one package)

- [OWNER] iOS: Firebase configuration (`GoogleService-Info.plist`, APNs key) before any iOS push or VoiceOver
  verification is possible.
- [OWNER] Answer Q-1 to Q-6 in `04-gap-and-risk-register.md`.
- [OWNER] Confirm that Client CI runs on the PRs for these packages (CB-44 history); until it does, every result
  is a local run and must be reported as such.

## Order of work

1. WP-UX-06 (hide surfaces) and WP-UX-03 (delete protection): small, unblock nothing else, remove risk now.
2. WP-UX-02 (push) and WP-UX-07 (Projects), after Q-1 to Q-5.
3. WP-UX-09, WP-UX-08, WP-UX-04, WP-UX-10 as their backend dependencies land.
4. WP-UX-05 (IDE panel) in parallel.
5. WP-UX-11 to WP-UX-16.
6. WP-UX-01 last among blockers, so the capture reflects the finished screens; repeat it if later work changes
   a captured screen.
