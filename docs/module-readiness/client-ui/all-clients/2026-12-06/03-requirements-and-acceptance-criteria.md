# Client UI designs: requirements and acceptance criteria

Date 2026-12-06. Source column: **D** = user decision in this run, **S** = existing approved spec or owner decision (named), **R** = recommendation in this report (not yet approved). Priority: B = release blocker for the surface it names, G = required before general availability, I = important after launch.

Scope of "release": the phone/web app, the desktop IDE (Windows, Linux), the console. Cloud sessions are excluded (own report).

## Design fidelity (all surfaces)

| ID | Requirement | Acceptance criteria | Source | Pri |
|---|---|---|---|---|
| UX-001 | Every screen in the 19 desktop and 6 phone designs that the specs say to build MUST be captured from a real build beside its design, in light and dark, English and Arabic, at the breakpoints the shell uses, on Windows and Linux (desktop) and one Android phone. | A report in `docs/reports/` lists each screen with the two images side by side, an explicit deviation list, and the device/OS. | S spec 12-04 s.10, phone spec s.10 | B |
| UX-002 | Colours MUST come from palette roles; a hex literal in `lib/desktop` or `features/` MUST be allowed only for terminal ANSI, editor syntax, the Google brand button and git lane colours, each contrast-tested against both themes. | A ratchet test scans `lib/desktop` and `features/` for `Color(0x`/`Colors.` outside an allowlist; git lane chip text passes 4.5:1 in light and dark. | S spec 11-17 s.3 (extended), R | G |
| UX-003 | Each product MUST ship the typeface its spec names, and the specs MUST say what ships. | Spec and `pubspec.yaml`/CSS agree; no first-run network font fetch for the primary typeface. | R (R1) | I |
| UX-004 | Documentation of what is built MUST match the code. | Status docs, design spec 11-17, `TRANSFORMATION_STATUS.md`, `MOBILE_APP_STATUS.md`, `DESKTOP_APP_STATUS.md`, `WEB_CONSOLE_STATUS.md` re-read at one commit; each stale line corrected. | S `docs/status/README.md` refresh rule | G |

## Accessibility

| ID | Requirement | Acceptance criteria | Source | Pri |
|---|---|---|---|---|
| A11Y-001 | Text and meaningful UI colours MUST meet WCAG 2.2 AA (4.5:1 text, 3:1 non-text indicators) in light and dark for: Snackbar kinds, destructive/primary buttons, banners, status pills (console), git chips. | `aaTextPairs` includes each pair; `design_system_contrast_test` passes; console pills at 12 px pass in light. | S spec 11-17 ("no contrast regressions"), R | B |
| A11Y-002 | Components that contain actions (`AuraEmptyState`, `AuraBanner`) MUST expose those actions to assistive technology. | A widget test with `ensureSemantics` finds the Retry/Review button as a tappable semantics node. | R | B |
| A11Y-003 | Interactive targets MUST be at least 44 x 44 logical px on touch surfaces (24 px floor on desktop). | `androidTapTargetGuideline` and `iOSTapTargetGuideline` pass on the principal screens; compact icon buttons are padded. | R | G |
| A11Y-004 | The principal screens MUST not overflow or clip at text scale 2.0 and 320 px width, in English and Arabic. | A test pumps each principal screen with `TextScaler.linear(2)` at 320 px in both locales and finds no overflow. | R | G |
| A11Y-005 | The desktop IDE MUST be operable by keyboard: editor tabs focusable with labels, next/previous-tab shortcuts, panel resize by keyboard, labelled git graph. | Widget tests drive each with keyboard only. | R | G |
| A11Y-006 | The command palette (console) MUST expose combobox/listbox semantics; the console MUST have a skip link and a `<main>` on login. | Playwright test uses `getByRole('option')` and keyboard; axe run has no serious violations on login and Overview. | R | G |
| A11Y-007 | A screen-reader pass (TalkBack, VoiceOver, NVDA or Narrator) MUST cover sign-in, Copilot send, an approval, Engineer home, IDE open folder and approval. | Written checklist with pass/fail and device, committed under `docs/reports/`. | S `TRANSFORMATION_STATUS.md` Phase 13 | G |

## Functional states

| ID | Requirement | Acceptance criteria | Source | Pri |
|---|---|---|---|---|
| FR-001 | Every principal screen MUST have loading, empty, error-with-retry, and offline states. A load error MUST NOT show raw exception text. | Per-screen widget tests: failure view has a Retry that re-queries; Knowledge Center, Copilot, Approvals, Notification centre pass. `no_raw_error_text_test` extended to view-model strings. | S `TRANSFORMATION_STATUS.md` Phase 11 | B |
| FR-002 | The phone Engineer tab MUST implement the spec 6.3 states: terminal not allowed, waiting at the computer, not paired / "Pair to control", approval expired, remote session ended with reconnect. | One widget test per state. | S phone spec 6.3 | G |
| FR-003 | The approval card MUST show when the approval expires and MUST NOT allow Approve while the target computer is offline, unless the server's behaviour for that case is verified and documented. | Test: offline computer disables Approve and says why; expiry text present. | R (R3), S spec 6.3 | G |
| FR-004 | Tapping a push alert for an IDE session MUST open that joined session; a cloud or local session MUST open its own page; an unknown id MUST open Engineer home. | `routeForPush` test per kind and id family; link_id is used. | R (R4) | B |
| FR-005 | Engineer home MUST list local, cloud and IDE sessions, show the computer name and online count, and offer pairing when none is paired. | Widget tests against fake repositories. | S phone spec 6.1 | G |
| FR-006 | The file view (changes tab with diff, copy, counts; full file; undo where the backend allows) MUST exist as a screen. | Screen test; cloud undo wired to the existing route. | S phone spec 6.4 | G |
| FR-007 | The IDE chat panel MUST provide the spec phase 2 behaviour: "Chat" header with new/history, `@` mentions, `/` actions, model picker, line counts, Accept all / Reject, history grouped by day with search. | Widget tests per control; hostd task-branch commit evidence. | S spec 12-04 s.6, s.9 phase 2 | G |
| FR-008 | The IDE Run menu debug items MUST drive the existing Debug Console; Settings Commonly Used MUST show at least the rows the design draws (greyed where not built). | Menu test; settings test. | S spec 12-04 s.12 | I |
| FR-009 | The web shell MUST show a readable message when JavaScript is off. | Chromium with JS disabled shows the noscript text above the splash. | R | G |

## Remote Control (decision D2)

| ID | Requirement | Acceptance criteria | Source | Pri |
|---|---|---|---|---|
| SEC-001 | The pairing key MUST be `XXXX-XXXX-XXXX` (12 characters from the no-lookalike alphabet), shown on the phone, typed into the IDE, single use, valid 10 minutes, with a wrong-attempt cap. | Backend unit tests for length, expiry, single use, cap; phone and IDE tests accept any case and hyphen placement. | D D2, S spec 12-04 O7 | B |
| SEC-002 | The local daemon MUST redeem the key, not the app over HTTP. | Daemon test redeems against a stand-in gateway; the IDE dialog no longer holds the credential. | S spec 12-04 s.4.3 | B |
| SEC-003 | The IDE MUST offer "Require approval for each action" (off by default; when on, the IDE asks on the computer before each remote action runs, in addition to the phone's approval, per D3) and "Allow terminal commands from phone" (off by default). | Settings tests; hostd test that a command from a paired phone is refused when the terminal switch is off. | D D2, S spec 12-04 O8 | B |
| SEC-004 | There MUST be no auto-approve of file edits from the phone; the daemon MUST keep confirming every remote command or write. | Existing `_requireRemoteConfirmation` test retained; the greyed "Auto-approve" row stays greyed. | D D2 | B |
| SEC-005 | An ADR MUST record pairing and the approval rules before IDE phase 4 is called built. | ADR file in `docs/architecture/` marked Accepted by the owner. | S spec 12-04 s.8 | B |
| SEC-006 | "Pair mobile" wording MUST NOT appear; the feature is "Remote Control" on both sides. | l10n grep test. | S spec 12-04 O4 | I |

## Non-functional

| ID | Requirement | Acceptance criteria | Source | Pri |
|---|---|---|---|---|
| NFR-001 | The window MUST have a minimum size at which the shell does not break. | Windows and Linux runners set a minimum; smoke test at that size. | R | G |
| NFR-002 | No user-visible English MUST remain outside l10n: `aura_failure.dart` plan-limit messages, `profile_page.dart` attestation lines, console dialog Close label and outage page, install page if localised. Locale-aware currency and dates. | Ratchet test widened beyond `Text('literal')` to string arguments; Arabic locale test passes. | S spec 11-17, R | G |
| NFR-003 | `letterSpacing` MUST be zero for Arabic text. | Theme or widget guard test in Arabic. | R | I |
| NFR-004 | Every UI test layer the repository already runs MUST run in CI before UI work is called "tested". | Client CI, Host Daemon CI and Admin CI show a run for the merge commit. | S `CLAUDE.md` evidence rule | B |
| NFR-005 | The Flutter web build MUST pass `scripts/web-app-smoke.js` (splash gone, no CSP violation, no failed request) at 1280 and 390 px. | Smoke output committed to `docs/reports/`. | S `docs/deployment/web-app.md` | G |

## State machine note

Pairing (SEC-001..003): `unpaired` → (phone shows key) `key_issued` → (IDE or daemon submits right key within 10 min) `paired` → (idle timeout, Disconnect, or phone revoke) `unpaired`. A wrong key increments a counter; the cap invalidates the key. Remote commands in `paired` need the daemon's remote-control switch, the terminal switch for terminal commands, and per-call confirmation (D2: no auto-approve). **Decided (D3, see 02):** "Require approval for each action" adds an in-IDE confirmation on the computer on top of the phone's approval; it never replaces it.
