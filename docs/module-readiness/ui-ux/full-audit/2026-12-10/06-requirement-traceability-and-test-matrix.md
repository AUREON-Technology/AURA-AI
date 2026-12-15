# UI/UX module: requirement traceability and test matrix (2026-12-10)

Base `main` at `a4db16dd`. Paths: Flutter relative to `aura_client/`, console to `aura_admin/`, backend to
`aura_backend/`. Requirements: `03-requirements-and-acceptance-criteria.md`. Gaps: `04-gap-and-risk-register.md`.
Work packages: `05-implementation-plan.md`.

**Status values.**
- **MET**: evidence in this audit shows the requirement holds (a test that was run and passed, or code read
  together with a test). Nothing is MET on reading alone.
- **PARTIAL**: some acceptance criteria hold with evidence; others do not or are unproven.
- **NOT MET**: the code shows the requirement does not hold, or the feature is absent.
- **UNVERIFIABLE**: needs a device, screen reader, live backend or an install this audit did not have.

**Test levels.** U = unit; W = widget; G = golden; A = `meetsGuideline` accessibility check; C = contract test
between backend payload and client; E = staging end-to-end; D = owner device/manual step; P = Playwright.

## 1. Traceability

| Req | Priority | Source | Evidence today | Status | Gaps | WP | Verification (level) |
|---|---|---|---|---|---|---|---|
| UXR-01 Design conformance | MUST | UX-001 | 0 of 24 designs captured (`docs/reports/client-ui-conformance-2026-12-06.md`); no goldens (grep) | **NOT MET** | UX-001 | 01, 11 | D capture report; G principal screens |
| UXR-02 Complete states | MUST | findings §B | Chat, Knowledge, Engineer home, Approvals have error + Retry (`chat_page.dart:259-264`, `knowledge_center_page.dart:231-235`, `engineer_home_page.dart:311`, `approvals_page.dart:101-126`); `test/ux/state_views_test.dart` ran, passed. Raw errors remain (Automations, hostd, editor); compact Retry hidden; Projects create failure silent | **PARTIAL** | UX-007, 009, 021, 105 | 06, 07, 11, 12 | W per screen with thrown errors |
| UXR-03 Destructive confirm + Undo | MUST | R1 | Chat has Undo (`chat_sidebar.dart:194-201`); Knowledge, Memory and Projects delete at once | **NOT MET** | UX-003, 023, 103 | 03 | W with call-counting fakes |
| UXR-04 Hidden surfaces unreachable | MUST | R6, R7 | Today/Life hidden (`router.dart:862-878`, `:775-782`); `desktop_ide_route_test` ran, passed. Goals routable; Automations has three entries | **PARTIAL** | UX-030, 031 | 06 | U `isReachableRoute`; W no entries |
| UXR-05 Projects release quality | MUST | R6 | List, create, delete, error view exist (`projects_page.dart`); no edit, no status change, no entry, no tests | **NOT MET** | UX-101 to UX-113 | 03, 07 | W, U, G, A per UXR-05 item 12 |
| UXR-06 One label, one destination | MUST | UX-109 | "Projects" used for two pages (`app_en.arb:5634`, `:9464`) once R6's entry exists | **NOT MET** (latent) | UX-109 | 07 | U over navigation labels |
| UXR-07 Unsaved input guarded | SHOULD | findings §B | Only the second-factor dialog guards (findings) | **NOT MET** | — | 07, 10 | W back-press discard dialog |
| FR-UX-01 Push opens the right page | MUST | UX-002 | Routing by family for chat_reply and session events (`push_registrar.dart:89-104`, `notifier.py:141,159`); `engineer_notifications_test` ran, passed but passes `sessionKind` by hand; approval payload lacks it (`notifier.py:102`) | **PARTIAL** | UX-002 | 02 | C shared payload fixture; D tap on device |
| FR-UX-02 Generic localized push text | MUST | R8 | Generic by default (`settings.py:2166-2173` detail off); English literals only (`notifier.py:101,113-114,138,155`) | **PARTIAL** | UX-032 | 02 | U per push type × language; D lock screen |
| FR-UX-03 Cloud approval on phone | MUST | R2 | Page says approval not available (`cloud_session_page.dart:492-493`); no route (`cloud_sessions.py:81-148`) | **NOT MET** | UX-004 | 04 | W card states; E staging |
| FR-UX-04 Outcome chips | MUST | R16 | Chips from intent frame, no outcome (`tool_call_chip.dart:18-29`) | **NOT MET** | UX-033 | 08 | W per outcome; C frame |
| FR-UX-05 Enabled-tools page | MUST | R16 | No page (grep) | **NOT MET** | UX-033 | 08 | W states |
| FR-UX-06 Stop all reachable | MUST | D-5 | Only on Engineer run history (`run_history_page.dart:73-94`) | **PARTIAL** | UX-034 | 09 | W on You hub for non-Engineer user |
| FR-UX-07 Schedules and triggers | MUST | R9, R9a, R9b, R12 | Absent (`custom_agents_page.dart`, grep) | **NOT MET** | UX-035 | 10 | W states; E staging schedule + GitHub trigger |
| FR-UX-08 Pre-approval picker | MUST | R9c, R9c-taint | Absent | **NOT MET** | UX-036 | 10 | W picker + disclosure; W run-summary flag |
| FR-UX-09 Team agents | MUST | R13, R13a | Absent | **NOT MET** | UX-037 | 10 | W per role |
| FR-UX-10 Console support metadata-only | MUST | R11 | Console shows only metadata fields (`admin_engineer.py:96-104`, read); no timings/error kind/tokens; no consent | **PARTIAL** | UX-038 | 15 | P no content without consent |
| FR-UX-11 Export wording | MUST | R21 | "end-to-end encrypted" in `export.py:288`; explainer lists a subset (`app_en.arb:8275`) | **NOT MET** | UX-039 | 15 | U grep test; W explainer |
| FR-UX-12 IDE panel phase 2 | MUST | UX-005 | `/` and `@` built; Accept/Reject, counts, pickers, banner absent (grep) | **PARTIAL** | UX-005 | 05 | W per control; D capture |
| FR-UX-13 Pairing ADR record | SHOULD | R3 | ADR Proposed; duplicate 073 | **NOT MET** | UX-006 | 16 | Doc review |
| NFR-UX-01 Text contrast AA | MUST | WCAG 1.4.3 | Snackbars 4.69-7.60:1 and `AuraButton` 4.69-6.97:1 (computed; `design_system_contrast_test`, `design_system_a11y_test` ran, passed). Theme buttons 4.47:1; Automations toasts 2.64/2.54:1; console pills pass (computed, spec not run) | **PARTIAL** | UX-008, 009, 016, 029 | 11 | U `aaTextPairs`; A `textContrastGuideline`; P spec + axe |
| NFR-UX-02 Non-text contrast | MUST | WCAG 1.4.11 | Close hover 2.77:1; light lanes 1.34-1.69:1 (computed) | **NOT MET** | UX-017, 018 | 11 | U palette test |
| NFR-UX-03 Screen-reader exposure | MUST | WCAG 4.1.2 | Empty state and banner fixed (test ran, passed); `icon_button_tooltip_test` ran, passed; compact failure view and Projects menus not; no device pass | **PARTIAL** / device **UNVERIFIABLE** | UX-007, 110 | 01, 11 | W semantics; A `labeledTapTargetGuideline`; D TalkBack/NVDA/VoiceOver |
| NFR-UX-04 Tap targets | MUST | — | Compact chat actions and 40×40 header button (read) | **NOT MET** | UX-011 | 11 | A Android/iOS tap-target guidelines |
| NFR-UX-05 Text scale 200% | MUST | WCAG 1.4.4 | `text_scale_test` ran, passed for 3 screens only | **PARTIAL** | UX-015 | 11 | W at 2.0× on 5 more screens + Projects |
| NFR-UX-06 Localization | MUST | — | ARB parity 2543/2543; `arabic_locale_test`, `text_direction_test` ran, passed. English-only plan-limit text, `en_US` time, ISO dates in Projects, `letterSpacing` on Arabic | **PARTIAL** | UX-010, 019, 020, 021, 025, 111 | 12 | U/W in `ar`; D native review |
| NFR-UX-07 RTL | MUST | — | `rtl_layout_test` ran, passed; device RTL by eye not done | **PARTIAL** / device **UNVERIFIABLE** | UX-001 | 01, 12 | W RTL; G ar |
| NFR-UX-08 Fonts bundled | MUST | R5 | Console bundles Cairo locally (`layout.tsx:2`); app fetches Outfit/Inter at runtime (`typography.dart:13-15`) | **PARTIAL** (console only) | UX-012 | 13 | U config flag; D airplane-mode launch |
| NFR-UX-09 Reduced motion | MUST | — | `aura_skeleton.dart:43-45`, `aura_motion_widgets.dart:60-66,166-173`; `design_system_components_test` ran, passed | **MET** for existing components; new widgets pending | — | 08, 10 | W with `disableAnimations` |
| NFR-UX-10 Colour not the only signal | MUST | WCAG 1.4.1 | Projects status colour-only (`projects_page.dart:238-260`) | **NOT MET** | UX-106 | 07, 08 | W finds status text |
| NFR-UX-11 Lazy long lists | SHOULD | — | Knowledge and host browser build every row (read); Projects uses `ListView.builder` (`projects_page.dart:136`) | **PARTIAL** | UX-022 | 17 | W widget-count; D profile |
| NFR-UX-12 Console accessibility | MUST | — | No listbox roles, no skip link (grep); lint/typecheck/build/e2e not run | **NOT MET** / checks **UNVERIFIABLE** here | UX-014, 029 | 14 | P axe; P keyboard skip link |
| NFR-UX-13 Test gates | MUST | — | `flutter analyze` clean (ran); 230 targeted tests passed (ran); no goldens/guidelines; ratchet misses `lib/desktop` | **PARTIAL** | UX-015, 028 | 11 | U ratchets; presence of G and A tests |
| NFR-UX-14 No fixed-dark pages | SHOULD | — | Analytics fixed dark (`analytics_page.dart:27`) | **NOT MET** | UX-016 | 11 | G light theme |
| NFR-UX-15 Status docs accurate | SHOULD | — | Three status files out of date (read) | **NOT MET** | UX-013 | 16 | Doc review |

## 2. Gap → requirement → work package (reverse index)

| Gap | Severity | Requirement(s) | WP |
|---|---|---|---|
| UX-001 | P0 | UXR-01, NFR-UX-03/07 | 01 |
| UX-002 | P1 | FR-UX-01 | 02 |
| UX-003 | P1 | UXR-03 | 03 |
| UX-004 | P1 | FR-UX-03 | 04 |
| UX-005 | P1 | FR-UX-12 | 05 |
| UX-006 | P3 | FR-UX-13 | 16 |
| UX-007 | P2 | UXR-02, NFR-UX-03 | 11 |
| UX-008 | P2 | NFR-UX-01 | 11 |
| UX-009 | P3 | UXR-02, UXR-04 | 06 |
| UX-010 | P2 | NFR-UX-06 | 12 |
| UX-011 | P2 | NFR-UX-04 | 11 |
| UX-012 | P2 | NFR-UX-08 | 13 |
| UX-013 | P2 | NFR-UX-15 | 16 |
| UX-014 | P2 | NFR-UX-12 | 14 |
| UX-015 | P2 | NFR-UX-05, NFR-UX-13 | 11 |
| UX-016 | P2 | NFR-UX-14 | 11 |
| UX-017, UX-018 | P3 | NFR-UX-02 | 11 |
| UX-019, 020, 021, 025, 026 | P3 | NFR-UX-06 | 12 |
| UX-022 | P3 | NFR-UX-11 | 17 |
| UX-023 | P3 | UXR-03 | 03 |
| UX-027 | P3 | — (correctness of a displayed state) | 17 |
| UX-028 | P3 | NFR-UX-13 | 11 |
| UX-029 | P3 | NFR-UX-01 | 14 |
| UX-030 | P1 | UXR-04 | 06 |
| UX-031 | P2 | UXR-04 | 06 |
| UX-032 | P2 | FR-UX-02 | 02 |
| UX-033 | P1 | FR-UX-04, FR-UX-05 | 08 |
| UX-034 | P1 | FR-UX-06 | 09 |
| UX-035 | P1 | FR-UX-07 | 10 |
| UX-036 | P1 | FR-UX-08 | 10 |
| UX-037 | P1 | FR-UX-09 | 10 |
| UX-038 | P3 | FR-UX-10 | 15 |
| UX-039 | P2 | FR-UX-11 | 15 |
| UX-101 | P1 | UXR-05 items 2-3 | 07 |
| UX-102 | P1 | UXR-05 item 12 | 07 |
| UX-103 | P1 | UXR-03 item 5 | 03 |
| UX-104 | P1 | UXR-05 item 1 | 07 |
| UX-105 | P2 | UXR-02, UXR-05 item 4 | 07 |
| UX-106 | P2 | NFR-UX-10, UXR-05 item 3 | 07 |
| UX-107 | P2 | UXR-05 item 7 | 07 |
| UX-108 | P2 | UXR-05 item 8 | 07 |
| UX-109 | P2 | UXR-06 | 07 |
| UX-110 | P2 | NFR-UX-03 | 07 |
| UX-111 | P3 | NFR-UX-06 | 07 |
| UX-112, UX-113 | P3 | UXR-05 | 07 |

## 3. Test matrix: what exists, what ran, what is needed

| Area | Existing test (ran in this audit?) | Result | Needed |
|---|---|---|---|
| Design-system a11y | `test/design_system_a11y_test.dart` (ran) | passed | Compact `AuraFailureView` Retry; theme button fills |
| Contrast pairs | `test/design_system_contrast_test.dart` (ran) | passed | Theme `primary`/FAB pairs; close hover; light lanes |
| Components | `test/design_system_components_test.dart` (ran) | passed | Outcome chip; agent page components |
| States | `test/ux/state_views_test.dart` (ran) | passed | Projects; enabled-tools page; agent page |
| Text scale | `test/ux/text_scale_test.dart` (ran) | passed (3 screens) | Engineer home/session, approval card, Knowledge, Projects |
| RTL | `test/ux/rtl_layout_test.dart` (ran) | passed | Projects, agent page, tools page |
| Icon tooltips | `test/ux/icon_button_tooltip_test.dart` (ran) | passed | Popup menus with row names |
| Arabic | `test/l10n/arabic_locale_test.dart`, `text_direction_test.dart`, `remote_control_wording_test.dart` (ran) | passed | Plan-limit failure in `ar`; push text in `ar` |
| Routing | `test/core/routing/desktop_ide_route_test.dart`, `test/shell_ia_test.dart` (ran) | passed | `/goals`, `/automations` unreachable; Projects entry; label uniqueness |
| Push routing | `test/features/engineering/engineer_notifications_test.dart` (ran) | passed (hand-built payloads) | Contract test with backend-built payloads |
| Colour ratchet | `test/legacy_theme_color_ratchet_test.dart` (ran) | passed (`lib/features` only) | Extend to `lib/desktop`; raw-widget ratchets |
| Web shell | `test/web/web_shell_test.dart` (ran) | passed | Browser no-JS check; CSP smoke after font change |
| Desktop keyboard | `test/desktop/keyboard_access_test.dart` (ran) | passed | IDE panel phase 2 controls |
| Projects | **none exist** | not run | Full set per UXR-05 item 12 |
| Goldens / `meetsGuideline` | **none exist** (grep) | — | Principal screens × light/dark × en/ar |
| Console | 22 Playwright e2e, 6 unit incl. `pill-contrast.spec.ts` | **not run** (no `node_modules` in worktree) | Run all; add axe |
| Backend push payloads | not run in this audit | — | Payload tests for every push type |
| Device / screen reader | none | **UNVERIFIABLE** headlessly | [OWNER] WP-UX-01 |

Totals for this audit: `flutter analyze` clean; **230 of 230** targeted Flutter tests passed; 0 Projects tests
(none exist); console checks not run.
