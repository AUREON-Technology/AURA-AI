# Client UI designs: as-is system map

Date 2026-12-06 · `anas/modest-galileo-33iwod` at `31f73450`. Paths are repo-relative. "Run" = executed in this audit; "read" = from code, specs and docs only.

## Detected stack and layer map

| Layer | Path | Stack | Commands used | Evidence |
|---|---|---|---|---|
| Phone, web and desktop app (one codebase) | `aura_client/` | Flutter 3.44.6 / Dart 3.12.2, Riverpod, go_router, Drift | `flutter pub get`, `dart run build_runner build --delete-conflicting-outputs`, `flutter analyze`, `flutter test` | **Run**: analyze clean; 2396 passed, 4 skipped |
| Operator console | `aura_admin/` | Next.js 16.5.0, React 19, Tailwind 4, Radix Dialog | `npm ci`, `npm run lint`, `npm run build`, `npm run test:e2e` | **Run** (by subagent): lint exit 0; build 22 pages; e2e 139 passed |
| Web host and installer page | `aura_web/` | nginx static, CSP in `nginx/security-headers-app.conf` | Chromium probe on the install page and the shell with JS off | **Run** (partial); build not available (`app-build/` empty), smoke script read only |
| Web shell | `aura_client/web/` | `index.html`, `manifest.json`, `splash.css/js`, `firebase-sdk.js` | as above | read, plus no-JS probe |
| Desktop daemon | `aura_hostd/` | Dart | none | read only where the IDE depends on it |
| Backend | `aura_backend/` | FastAPI | none | read only: routes the screens call |

Machine: headless Linux container, no device, no Windows. Git: clean at start; the console build rewrote `aura_admin/next-env.d.ts`, restored by the subagent.

## Design sources and their authority

| Source | Authority |
|---|---|
| `docs/superpowers/specs/2026-11-17-client-design-refresh-design.md` | Approved. One indigo to violet brand for app and console. Amended 2026-12-04: desktop IDE and phone Engineer tab are an exception. |
| `docs/superpowers/specs/2026-12-04-aura-desktop-ide-redesign-design.md` | Owner decisions O1-O13; colours authoritative here, not in the jpgs. |
| `docs/superpowers/specs/2026-12-04-aura-engineer-phone-redesign-design.md` | Phone Engineer tab; decisions P1-P12; amended 2026-12-06 (cloud sessions). |
| `docs/superpowers/specs/2026-12-05-*` (desktop, phone, shared contract) | Later build specs. Their assumptions A1/A5/A6 conflict with O5/O7 (see D2 in 02). |
| `docs/design/aura-ide/` (19 jpgs), `docs/design/aura-phone/` (6 jpgs) | Layout reference only. Colours, key text and names are explicitly not authoritative. |
| `docs/plans/mobile-desktop-split_plan.md` | Header says DRAFT, but its user decisions (2026-11-17, "do not re-ask") are implemented: Life Hub and Today hidden. |

## Surfaces, as built

### Phone and web app (non-Engineer)

- Shell: bottom nav under 768 px, rail from 768, extended rail from 1100 (`core/routing/router.dart:182-183`). Web only: `AuraMasterDetail` splits You and Engineer at 840 px and up.
- Reachable principal screens: sign-in (`features/auth/.../login_page.dart`), onboarding (3 static pages), Copilot chat and its empty state (four suggestion cards), You hub, Settings, Appearance, Knowledge Center, Memory, Approvals, Notification centre, Analytics, Profile, Plan, Team.
- Hidden by decision: Today, Life Hub, Tasks, Calendar, Finance, Health (`router.dart:855-858`); Goals and Projects are deep-link only.
- Design system `core/design_system/`: 14 components, tokens, four palettes (light, dark, engineerLight, engineerDark), Outfit via runtime `google_fonts`, Cairo bundled for Arabic.

### Phone Engineer tab (`features/engineering/`)

Built: Engineer theme on every Engineer route (`router.dart:813-817`); home with grouped sessions; new-session sheet with computer folder, git init, cloud row with six refusal reasons; local session page on the shared chat engine; approval card with risk chip, per-call checkboxes and command/diff preview; joined IDE session page; cloud session page (text only); Remote Control (pair, list, disconnect); Notifications (toggles, quiet hours); Projects (read-only, IDE-published). Not built: dedicated file view, project management, sessions list including cloud and IDE sessions, several 6.3 states (see 04).

### Desktop IDE (`aura_client/lib/desktop/`)

Built and merged (#372): grey/blue theme, custom title bar and eight menus, rail, status bar, bottom panel, greyed-item handling, Settings with Account, Agent tasks in Source Control, git graph, pairing dialog, session publisher and bridge to the phone. Not built: Chat panel redesign (Accept/Reject, history, `@`, `/`), editor chrome, multiple terminals, the O8 switches, ADR for pairing, Connectors and Test & Debug (deferred by O10, greyed as designed). Windows and Linux only (`core/platform/aura_platform.dart:14-18`).

### Operator console (`aura_admin/`)

22 page routes (Overview, Providers, Models, Knowledge, Prompts, Learning, Approvals, Audit, Access, Users, Customers, Settings and 8 sub-tabs, login, step-up). Grouped sidebar, header with palette, tokens mirroring the Flutter palette, English and Arabic (815 keys each), role gating in UI and server.

### Web shell and install page

Splash with 30 s failure message and Reload link; Firebase bounded 6 s wait; CSP without inline script. Install page: single column, no overflow at 320, 390, 1280 px, dark and light; English only.

## Cross-layer contracts the screens depend on

| Contract | Producer | Consumer | Status |
|---|---|---|---|
| Pairing key | `aura_backend/aura_core/domain/remote.py` (6 chars) | IDE dialog, phone page | Matches each other, not O7 |
| Push payload `type`, `session_id`, `link_id` | `push/notifier.py`, `api/remote_control.py:520-531` | `core/notifications/push_registrar.dart:84-87` | Mismatch: `link_id` ignored, wrong route |
| Run file diff | `GET /engineering/runs/{id}/file` (`api/v3.py:3282`) | Activity detail sheet | Diff only; `content` null |
| Cloud file view and undo | `/cloud/sessions/{id}/files`, `files/content`, `files/undo` | none | No client caller |
| Notification settings and quiet hours | `api/notifications.py:142-148` | Engineer Notifications page | Consistent |
| `GET /agents` `execution` block | `api/v3.py:2459-2583` | New-session sheet | Consistent |
| Console proxy `/api/v3/admin/*` | `aura_admin/app/api/v3/[...path]/route.ts` | gateway | allowlist tested in e2e |

## Evidence map

| Area | Evidence inspected | Confidence | Follow-up |
|---|---|---|---|
| Design tokens | `aura_palette.dart` against spec 4.1 and console `globals.css` | High (values read) | none |
| Contrast | Computed from tokens (3 re-computed here) | Medium (not rendered) | Device capture |
| Screen conformance, IDE | 19 jpgs + code + tests | Medium | Beside-design capture |
| Screen conformance, phone | 6 jpgs + code + tests | Medium | Beside-design capture |
| Accessibility | Semantics grep, tests, source reads | Low-Medium | Screen reader pass |
| RTL and Arabic | ARB parity, `rtl_layout_test`, directional greps | Medium | Native review, by eye |
| Tests | Counts run; assertions read per area | High | n/a |
| Console | Ran lint, build, e2e; read pages | High | Light theme, mobile viewport |
| Web shell | Ran JS-off probe; read CSP, smoke | Medium | Real build smoke |
| Operations (CI, deploy) | Status docs only | Low | CB-44, CB-50 unresolved |
