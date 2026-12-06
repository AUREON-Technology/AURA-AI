# Client UI designs: executive summary

**Mode:** DISCOVER (no application code changed) · **Date:** 2026-12-06 · **Branch/commit:** `anas/modest-galileo-33iwod` at `31f73450` (clean tree).

## Scope

"All client UI", chosen by the user on 2026-12-06: the Flutter app on phone and web (Copilot, You, sign-in, onboarding, Engineer tab), the desktop AURA AI IDE, the shared design system, the operator console (`aura_admin/`) and the web shell and install page (`aura_web/`, `aura_client/web/`). The designs measured against are the 2026-11-17 client design refresh, the 2026-12-04 IDE designs (19 desktop screens in `docs/design/aura-ide/`, 6 phone screens in `docs/design/aura-phone/`) and the specs built on them. Out of scope: backend behaviour except where a screen depends on it; cloud sessions (audited separately in `docs/module-readiness/engineer-agent/cloud-sessions/2026-12-06/`).

## What was run, and what was not

| Check | Result | Run by |
|---|---|---|
| `flutter analyze` (aura_client, Flutter 3.44.6, Dart 3.12.2, Linux headless) | **No issues found** (exit 0) | this session |
| `flutter test` (same) | **2396 passed, 4 skipped, exit 0** | this session |
| `npm ci`, `npm run lint` (`--max-warnings 0`), `npm run build` in `aura_admin` | exit 0 each; 22 page routes | subagent, reported |
| `npm run test:e2e` (Playwright, mock gateway, Chromium, `--trace off`) | **139 passed, 0 failed** | subagent, reported |
| Chromium probe of the web shell with JavaScript off, and of the install page at 320/390/1280 px, dark and light | ran | subagent, reported |
| WCAG contrast ratios | computed from token values, three re-computed by me | scripts, not renders |

**Not run, so not claimed:** any screen on a device or emulator, screens beside the designs, light/dark and Arabic by eye, screen readers (TalkBack, VoiceOver, NVDA), the Flutter web build and `scripts/web-app-smoke.js` (`aura_web/app-build/` is empty in git), anything against a live backend, Windows. No CI result exists for any of this (CB-44, CB-50).

## Decisions taken in this run (user-confirmed)

| ID | Decision |
|---|---|
| D1 | Scope is **all client UI**. |
| D2 | Remote Control: **split.** Keep "no auto-approve" (the daemon confirms every remote command or write; 12-05 A1), so owner decision O5 is recorded as superseded. Restore the `XXXX-XXXX-XXXX` key (O7) and the two IDE switches (O8). The 6-character key and missing switches are therefore **gaps**, not accepted design. |
| D3 | "Require approval for each action" (IDE switch) asks on the computer, in the IDE, before each remote action runs, in addition to the phone's approval; off by default. |

## Result

**NO-SHIP for the IDE designs; CONDITIONALLY READY for the existing phone and web screens only if the accessibility findings are accepted.** The numbers: 3 P0, 9 P1, 15 P2, 8 P3 (file 04).

The designs are mostly implemented as *frames* (theme, title bar, menus, rail, status bar, Engineer home, session page, Remote Control, Notifications) and the code is healthy by the mechanical checks (analyze clean, 2396 tests, console lint/build/e2e green). What is missing is the evidence the repository's own standing rule requires ("built" and "tested" are not "proven"): no screen has been compared with its design, on a device, in light and dark, in Arabic, or with a screen reader. And several designed behaviours are absent.

The three P0 items:
1. **IDE Remote Control does not match its approved contract** (6-character key where O7 says `XXXX-XXXX-XXXX`, the two O8 switches missing, no ADR, the app and not the daemon redeems the key): a weaker lock than the owner decided. (UI-001)
2. **No design-conformance evidence exists for any IDE or Engineer screen**: no screenshots beside the designs, no goldens, no device run, no `docs/reports/` entry. The spec's own section 10 names these as the exit criteria. (UI-002)
3. **A tap on an IDE-session push opens the wrong page** (`core/notifications/push_registrar.dart:84-87` sends a remote session id to `/engineer-session/<id>`, a local-chat route). The alert is the phone's main way back into a session. (UI-003)

The most visible P1 items: Snackbar and destructive-button contrast below AA in the dark theme (2.42 to 2.77:1); `AuraEmptyState` and `AuraBanner` hide their own Retry/action buttons from screen readers; Chat error and Knowledge Center errors have no Retry (Knowledge shows raw exception text); desktop redesign phase 2 (chat panel, Accept/Reject, history, `@` and `/`) is not built; the web shell's no-JavaScript message is hidden under the splash; the console's light-theme warning and danger pills are 4.38 and 4.27:1 at 12 px.

## What is already usable

Design tokens match the spec exactly (grey `#181818`/`#1E1E1E`, accent `#3170DC`, indigo app palette, console CSS mirrors it). All 2291 l10n keys exist in English and Arabic, with real RTL tests. Every icon button has a tooltip (source-scan test). Reduced motion is honoured. The console has landmarks, text-labelled status pills, server-enforced role gating, English and Arabic with 815 keys each, and 139 passing e2e tests. Greyed menu items are non-focusable and announced as disabled.

## Facts that surprised the status docs

- **Today and Life Hub are hidden on purpose** (owner decision 2026-11-17, `docs/plans/mobile-desktop-split_plan.md`; routes redirect at `router.dart:855-858`). The 2026-11-17 refresh spec still polishes Today as a first impression and the status doc still lists those screens as BUILT. Documentation drift, not a defect.
- The phone and web app's typeface is **Outfit** (runtime Google Fonts); the console's "Inter" is not shipped; the desktop IDE uses Inter. The "one brand" refresh never shared a typeface.
- The console now depends on Tailwind 4 and Radix, which the 2026-11-17 spec ruled out.
- Test counts in the docs are stale: 2396 now, against 2111 in the status doc.

## Owner-only steps

Run the app on a Windows or Linux desktop and a phone and capture screens beside the designs (light, dark, English, Arabic); have a native Arabic speaker review (the console's `ar.ts` says drafts await review); a screen-reader pass; approve the ADR for pairing (required before IDE phase 4); iOS Firebase setup (`GoogleService-Info.plist` absent).

## Evidence rule

Per `CLAUDE.md`, nothing here may be called done without the committed report named in `05-implementation-plan.md` (WP-01).

Reports: `01-as-is-system-map.md`, `02-business-interview-and-decisions.md`, `03-requirements-and-acceptance-criteria.md`, `04-gap-and-risk-register.md`, `05-implementation-plan.md`, `06-requirement-traceability-and-test-matrix.md`. No `07` (no release verification).
