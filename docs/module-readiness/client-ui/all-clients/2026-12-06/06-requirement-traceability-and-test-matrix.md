# Client UI designs: requirement traceability and test matrix

Date 2026-12-06 · `31f73450`. Status words: PASS, GAP, PARTIAL, UNVERIFIABLE. "Evidence" cites what exists today; a requirement is PASS only with run or code evidence for every acceptance criterion.

| Req | Expected | Current implementation evidence | Status | Gap | Verification today |
|---|---|---|---|---|---|
| UX-001 | Screens captured beside designs, all variants | None committed; 25 design jpgs only | GAP | UI-002 | none |
| UX-002 | Palette roles, allowlisted exceptions, contrast-tested | Palette roles used 144 times in non-Engineer features; ratchet covers `lib/features` legacy colours only; 81 `Colors.*`, git chips fail light | PARTIAL | UI-016 | `legacy_theme_color_ratchet_test` (ran, passes) |
| UX-003 | One shipped typeface per product | Outfit runtime, console system stack, IDE Inter runtime | GAP | UI-024 | read |
| UX-004 | Docs match code | Many stale lines | GAP | UI-027 | read |
| A11Y-001 | AA pairs for snackbar, buttons, banners, pills | Palette text pairs tested; snackbar, destructive, pills fail | GAP | UI-004, 005, 010 | `design_system_contrast_test` (ran, passes; does not cover the failing pairs); ratios computed |
| A11Y-002 | Actions exposed to AT | `excludeSemantics: true` on both components | GAP | UI-006 | `state_views_test` (ran, passes; cannot see it) |
| A11Y-003 | 44 px targets | Theme min 44; some compact buttons about 40 | PARTIAL | UI-018 | no guideline test |
| A11Y-004 | Text scale 2.0 at 320 px | `rtl_layout_test` and overflow tests at 320 to 360 px; no text-scale test | UNVERIFIABLE | UI-017 | none |
| A11Y-005 | Desktop keyboard operability | Menus and rail yes; tabs, resize, graph no | PARTIAL | UI-015 | `ux/desktop_menus_test` (ran) |
| A11Y-006 | Console palette semantics, skip link, `<main>` | none | GAP | UI-020 | none |
| A11Y-007 | Screen-reader pass | None recorded | UNVERIFIABLE | UI-002 | none |
| FR-001 | Four states, no raw errors | Memory, Approvals partly; Copilot, Knowledge, Notification centre lack Retry | PARTIAL | UI-007 | `failure_states_test`, `no_raw_error_text_test` (ran, pass; weak) |
| FR-002 | Spec 6.3 states | offline, locked, held-elsewhere exist; five states absent | PARTIAL | UI-011 | `engineer_session_page_test` (ran) |
| FR-003 | Expiry and offline gating | neither | GAP | UI-011 | none |
| FR-004 | Push routes by session family | single route for all | GAP | UI-003 | `push_registrar` tests assert current mapping |
| FR-005 | Home lists all sessions, computer line | local only | GAP | UI-022 | `engineer_home_page_test` (ran) |
| FR-006 | File view screen | none; Activity sheet only | GAP | UI-012 | `engineer_changes_view` tests |
| FR-007 | IDE chat panel per spec | old panel | GAP | UI-008 | `agent_panel_persona_test` |
| FR-008 | Run menu, Settings rows | greyed; one row | GAP | UI-013 | `ide_settings_view_test` |
| FR-009 | noscript message visible | hidden under splash | GAP | UI-009 | JS-off Chromium probe (ran by subagent) |
| SEC-001 | 12-char key | 6-char | GAP | UI-001 | `engineer_remote_control_test.dart:133` asserts the 6-char form |
| SEC-002 | Daemon redeems | app redeems over HTTP | GAP | UI-001 | none |
| SEC-003 | Two switches | absent | GAP | UI-001 | none (grep empty) |
| SEC-004 | No auto-approve; daemon confirms | `_requireRemoteConfirmation` in `task_handler.dart`; greyed row | PASS (design), UNVERIFIABLE (live) | none | hostd tests (not run here) |
| SEC-005 | ADR | none in `docs/architecture` | GAP | UI-001 | grep |
| SEC-006 | "Remote Control" naming | "Pair mobile" in `app_en.arb:9235` | GAP | UI-001 | grep |
| NFR-001 | Minimum window size | none | GAP | UI-015 | read |
| NFR-002 | No English outside l10n | `aura_failure.dart:162-228` etc. | PARTIAL | UI-019 | `hardcoded_text_ratchet_test` (ran) |
| NFR-003 | Zero Arabic letter-spacing | several uses | GAP | UI-019 | none |
| NFR-004 | UI suites run in CI | none known to run | UNVERIFIABLE | CB-44, CB-50 | status docs |
| NFR-005 | Web smoke on a real build | script exists; no build here | UNVERIFIABLE | UI-009 | script read only |

## Test inventory (what the suites actually assert)

| Area | Run today | Result | Asserts behaviour? | Does not cover |
|---|---|---|---|---|
| `aura_client` whole suite | `flutter test` | 2396 passed, 4 skipped | Mixed. Strong: session send, held-call approve ids, cloud refusals, notification save-merge, persona isolation, RTL no-overflow at 4 widths. Weak: some page tests assert strings or "renders". | Goldens, text scale, tap targets, screen-reader output, state-view action semantics, hidden pages, desktop colour and text ratchets |
| `aura_client` static | `flutter analyze` | No issues | n/a | n/a |
| `aura_admin` | lint, build, e2e | 0 warnings; 22 pages; 139 passed (mock gateway) | Yes (flows, guards, refresh, step-up) | Learning, Audit, accessibility, light theme, mobile viewport, real gateway, non-Chromium |
| `aura_hostd` | not run | n/a | n/a | n/a |
| `aura_backend` | not run | n/a | n/a | pairing, push payloads |
| Web shell | JS-off probe (ran) | noscript hidden | n/a | real build smoke |

Local suites are not CI. No application suite is known to run in CI (status docs, CB-44, CB-50), so none of the PASS and "ran" cells above is a CI result.
