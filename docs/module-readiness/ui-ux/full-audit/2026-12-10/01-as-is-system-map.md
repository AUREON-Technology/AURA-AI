# UI/UX module: as-is system map (2026-12-10)

Base `main` at `a4db16dd`. Paths: Flutter relative to `aura_client/`, console to `aura_admin/`, backend to
`aura_backend/`. "Read" means the cited lines were read in this audit.

## 1. Clients at a glance

| Client | Built from | Served / shipped as | Users |
|---|---|---|---|
| Phone app | `aura_client/` (Flutter 3.44.6) | Android / iOS builds | End users |
| Web app | Same code, `scripts/build-web-app.sh --base-href /app/` | `https://web.aureon-ai.tech/app/` via `aura_web/` | End users in a browser (no mic, live voice, biometrics or local daemon) |
| Desktop IDE | Same code, Windows/Linux build | Installer from `web.aureon-ai.tech/desktop-ide/install` | End users coding on their own machine |
| Operator console | `aura_admin/` (Next `^16.5.0`, React 19, Tailwind 4, Radix dialog) | `https://console.aureon-ai.tech/` | Operators; Super-Admin for some pages |
| Web shell | `aura_client/web/` (`index.html`, `splash.css/js`, `manifest.json`, `firebase-sdk.js`) + CSP `aura_web/nginx/security-headers-app.conf` | Wraps the web app | Everyone who opens `/app/` |

## 2. Flutter app: navigation and routes

Router: `lib/core/routing/router.dart` (1106 lines, `go_router`).

**Shell tabs** (`router.dart:84-117`):

- Phone and web: **Copilot** (`/chat`), **Engineer** (Engineer theme; paths listed at `router.dart:122-140`),
  **You** (`/you`).
- Windows/Linux desktop: **Desktop IDE** (`/ide`, `/ide/workspace`) and **You**.

**Reachability rule** (`isReachableRoute`, `router.dart:775-782`, read): the desktop build reaches only `/ide*`
plus `_desktopScreens` (`router.dart:760-768`: `/you /profile /appearance /server-environment
/engineer-preferences /engineer-daemon /workspaces /plan /sign-in-methods /two-step /invite /team-chats
/approvals`). Phone/web reach everything except `/ide*`, `/today*` and `/life*`.

| Area | Routes | Entry point |
|---|---|---|
| Auth | `/login`, desktop sign-in path, `/onboarding`, `/invite` | Redirect (`resolveAppRedirect`); web deep links only for desktop sign-in and `/invite` |
| Copilot | `/chat`, `/voice` | Tab; `/voice` redirects to `/chat` on web |
| You hub | `/you`, `/profile`, `/appearance`, `/server-environment`, `/desktop-devices`, `/knowledge`, `/knowledge/graph`, `/memory`, `/feedback`, `/automations`, `/custom-agents`, `/models`, `/analytics`, `/usage`, `/github-connect`, workspaces/plan/team screens | `lib/features/settings/presentation/settings_page.dart:135-252` (`_routed(...)`), command palette (`lib/features/command_palette/command_palette.dart:23-38`), wide-screen rail shortcuts (`router.dart:556-576`) |
| Engineer | `/engineer-history`, `-session/:id`, `-cloud-session/:id`, `-cloud-files/:id`, `-file`, `-remote-control`, `-projects[/:link/:project]`, `-remote-session/:id`, `-notifications`, `-activity`, `-workspaces`, `-preferences`, `-tasks[/new\|/describe\|/:id]`, `-runs`, `-subtasks`, `-daemon[/browse]` | Engineer tab home (`lib/features/engineering/presentation/engineer_home_page.dart`); on wide web windows the page opens beside the list (`AuraMasterDetail`) |
| IDE | `/ide`, `/ide/workspace` | Desktop landing: menus, rail, status bar, agent panel, Remote Control dialog, git graph, terminal |
| Projects | `/projects` (`router.dart:1079-1082`) | **No visible entry.** Only from the hidden Life Hub (`lib/features/life_hub/presentation/life_hub_page.dart:110`) |
| Goals | `/goals` (`router.dart:1083-1086`) | **No visible entry.** Only from the hidden Life Hub (`life_hub_page.dart:112`) |

Stop all (`POST /api/v3/agents/stop-all`) has one UI: the Engineer run-history page
(`lib/features/engineering/presentation/run_history_page.dart:73-94`), reached from the Engineer home menu
(`engineer_home_page.dart:240`).

## 3. Hidden on purpose, and what is still visible

| Surface | Decision | Current state at `a4db16dd` |
|---|---|---|
| Today, Life Hub (`/today`, `/life`; `/tasks /calendar /finance /health` redirect into it) | Hidden (`docs/plans/mobile-desktop-split_plan.md`, 2026-11-17) | **Hidden.** `router.dart:862-878` redirects; `isReachableRoute` excludes `/today`, `/life` |
| Goals (`/goals`) | **R6: hide like Today and Life Hub** | Not hidden: reachable by URL on phone/web; `isReachableRoute` does not exclude it (UX-031) |
| Automations (`/automations`) | **R7: hidden, stays hidden**; recurring/triggered runs live on each agent's page | **Visible**: You hub tile `settings_page.dart:177-184`, command palette `command_palette.dart:33`, rail shortcut `router.dart:572-576`, route `router.dart:891` (UX-030) |
| Projects (`/projects`) | **R6: gets a navigation entry and must reach release quality** | Reachable by URL only (UX-104) |
| IDE Connectors, Test & Debug | Greyed (O10) | Greyed |
| IDE Search, Remote Explorer | Greyed (design) | Greyed |
| Live voice on web | Off (no mic/PCM in browser) | `/voice` redirects to `/chat` on web |
| Auto-approve row (Engineer) | Greyed (D2; ADR-073 remote-control decision 2) | Greyed |

## 4. Operator console (`aura_admin/`)

24 `page.tsx` files: 22 console pages plus `/login` and `/step-up/callback`. Pages: Overview, Providers, Models,
Knowledge, Engineer (ENG-A01), Prompts, Learning, Approvals, Audit, Access, Users\*, Customers\*, Settings\*
(with aura, changes, cloudflare, keys, monitoring, railway, service-keys, space, vector). `*` = `superAdminOnly`
in `src/lib/nav.ts:57-59`, filtered by `navGroupsFor` (`nav.ts:67-70`). The server enforces its own gate (for
example `/admin/engineer/activity` calls `require_admin(caller)`, `aura_core/api/admin_engineer.py:53`).

The Engineer page's run list carries metadata only: `id`, `user_id`, `persona`, `tool`, `status`, `created_at`
(`admin_engineer.py:96-104`, read). This matches R11's metadata-only rule for what it shows; timings, error kind
and tokens are not shown, and there is no consent flow for content (UX-038).

i18n: en and ar, 999 keys each (`src/lib/i18n/{en,ar}.ts`). Theme follows `prefers-color-scheme`
(`app/globals.css:52`). Cairo is served from committed files via `next/font/local` (`app/layout.tsx:2,11-13`), so
the console already meets R5. Tests: 22 Playwright e2e specs and 6 unit specs (including
`tests/unit/pill-contrast.spec.ts`); none were run in this audit.

## 5. Web shell

`aura_client/web/index.html` (static `<html lang="en">` at `:2`, no-JS fallback `:61,72`), splash styled in
`splash.css`, theme colour `#0f0c1b` (`index.html:23`, `manifest.json:8-9`). `/app/` has its own CSP with no
inline script (`aura_web/nginx/security-headers-app.conf:26`); it still allows `fonts.googleapis.com` and
`fonts.gstatic.com` because the app fetches its brand fonts at runtime (see section 6).

## 6. Design system and theming (Flutter)

| Part | Where | Notes |
|---|---|---|
| Components | `lib/core/design_system/components/`: `AuraBanner`, `AuraButton`, `AuraCard`, `AuraCommandPalette`, `AuraDialog`, `AuraEmptyState`, `AuraListTile`, `AuraMasterDetail`, `AuraRefreshAction`, `AuraSectionHeader`, `AuraSelectTile`, `AuraSkeleton`, `AuraSnackbar`, `AuraTapTarget`, `AuraTextField` | Exported by `design_system.dart` |
| Failure view | `lib/core/network/aura_failure_view.dart` | Full and compact forms; compact form hides its Retry from screen readers (UX-007) |
| Palettes | `lib/core/design_system/aura_palette.dart`: `dark` (`:96`), `light` (`:135`), `engineerDark` (`:178`), `engineerLight` (`:215`) | Text pairs that must meet AA are listed in `aaTextPairs` (`:353-356`) and tested |
| Material theme | `lib/core/design_system/aura_theme_v2.dart` | `ElevatedButton`/`FAB` themes still paint white on `#6366F1` = 4.47:1 (`:89-91,233-235`; UX-008) |
| Engineer theme | `lib/core/design_system/engineer_theme.dart` | Applied to Engineer routes |
| Typography | `lib/core/design_system/typography.dart:13-15` | `GoogleFonts.outfitTextTheme` / `interTextTheme`, fetched at runtime; only Cairo is bundled (`pubspec.yaml:156-167`) (UX-012) |
| Motion | `lib/core/design_system/motion/aura_motion_widgets.dart` | Honours reduced motion (`:60-66,166-173`); `AuraSkeleton` too (`aura_skeleton.dart:43-45`) |
| IDE density | `lib/core/design_system/aura_ide_density.dart` | Desktop spacing |
| Theme mode | `lib/core/theme/theme_mode_controller.dart` | User choice in Appearance |
| Ratchet | `test/legacy_theme_color_ratchet_test.dart:30` | Scans `lib/features` only, not `lib/desktop` (UX-028) |

Design-system bypass counts in `lib/` (grep, approximate): `TextField(` 78 vs `AuraTextField(` 45;
`CircularProgressIndicator(` 103 vs `AuraSkeleton` 19; `AlertDialog(` 26 vs `AuraDialog` 35; raw `SnackBar(` 52
vs `AuraSnackbar.show` 118; `fontFamily: 'Courier'` 42; `Color(0x` 49 in `lib/desktop`.

## 7. Localization and RTL

- Locales: English and Egyptian Arabic (`lib/main.dart:138-148`); Arabic formats with Western digits by design
  (`main.dart:140`).
- ARB parity: 2543 keys in each of `lib/l10n/app_en.arb` and `app_ar.arb`; 0 missing; 22 identical to English.
- English-only strings remain in code: plan-limit titles and month names (`lib/core/network/aura_failure.dart:162-228`),
  an `en_US` time format (`chat_connection_error.dart:96`) (UX-010).
- `letterSpacing` on Arabic-bearing text: `login_page.dart:275,285`, `settings_page.dart:300`,
  `chat_sidebar.dart:217`, `router.dart:516,545,603` (UX-010).
- Push text is produced on the server in English only (`aura_core/push/notifier.py:100-101,113-114,138,155`)
  (UX-032).
- Tests run and passed: `test/l10n/arabic_locale_test.dart`, `text_direction_test.dart`,
  `remote_control_wording_test.dart`, `test/ux/rtl_layout_test.dart`.

## 8. Push notifications (client side)

`lib/core/notifications/push_registrar.dart:89-104` routes by `session_kind` and `link_id`. The backend sends
those for `chat_reply` and session finished/failed (`notifier.py:141,159`) but not for `approval_needed`
(`notifier.py:102`), so that alert falls back to `/engineer-session/<id>` (`push_registrar.dart:103`; UX-002).
The approval body includes the held action's headline only when `PUSH_INCLUDE_DETAIL` is on
(`aura_core/config/settings.py:2166-2173`, default off; `notifier.py:100`).

## 9. Tool chips

`lib/features/chat/presentation/widgets/tool_call_chip.dart:18-29` (read): one chip per call in the
`tool_calls` SSE frame, which is the model's call intent. The chip pulses while the message streams and settles
when the turn ends; there is no per-call outcome. `GET /api/v3/tools` is used only to decorate chips
(`message_bubble.dart:395`, `engineer_confirmation_card.dart:617`); no page lists the user's enabled tools
(UX-033).

## 10. Projects (as-is)

| Part | File | What it does |
|---|---|---|
| Route | `router.dart:1079-1082` | `GoRoute('/projects')` inside the main shell (tabs stay visible) |
| Page | `lib/features/projects/presentation/projects_page.dart` (299 lines) | Header with avatar, "Welcome back," name and a sign-out button (`:46-85`); title, subtitle and "New project" (`:87-117`); list (`ListView.builder`, `:136-142`); empty state (`:122-134`); loading spinner (`:144`); error via `AuraFailureView` with Retry (`:145-152`); create dialog (`:163-229`); card with status-coloured icon, description, due date and a menu with Edit and Delete (`:232-284`) |
| View model | `projects_view_model.dart` (41 lines) | `addProject` catches into `AsyncValue.error`; `updateProjectStatus` and `deleteProject` pass through |
| Repository | `lib/features/projects/data/project_repository.dart` (85 lines) | Drift CRUD; every write enqueues an outbox row for `/api/v3/sync`; delete is a hard local delete plus an outbox `delete` (`:87-90`) |
| Providers | `project_providers.dart` | `projectsStreamProvider` (Drift watch); `projectCategoryFilterProvider` (unused) |
| Local table | `lib/core/database/database.dart:175-187` | `title` and `description` encrypted at rest (`EncryptedTextConverter`); `status` one of active, completed, archived, on_hold |
| Sync payload | `lib/core/sync/sync_payloads.dart:74-79` | `title_enc`, `description_enc`, `status`, `target_date` |
| Server model | `aura_backend/infrastructure/db/models.py:195-211`, registered in `SYNCABLE_MODELS` (`:364`) | Synced like other personal tables |
| l10n | 19 `projects*` keys in each ARB | Status labels localized (`projects_page.dart:286-299`) |
| Tests | none | No test imports any Projects file (UX-102) |

What a user can do today: create a project (title, description, status, target date) and delete it. **They
cannot edit it, change its status, or open it**: the "Edit" menu item has no handler (`projects_page.dart:272-274`,
`// TODO: add edit, duplicate, etc.`), `updateProjectStatus` and `updateProject` have no UI caller (grep), and
the row has no `onTap`.

Naming: the Engineer menu already has a page titled "Projects" (`engineerProjectsTitle` = "Projects",
`app_en.arb:9464`; `engineer_home_page.dart:235` to `/engineer-projects`, the repositories linked from a
desktop), and the command palette's "New build" opens Engineer tasks (`command_palette.dart:25`). A You-hub
entry for personal Projects would add a second page called "Projects" (UX-109).
