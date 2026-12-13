# Phone and web app: navy redesign plan

Status: approved by the owner on 2026-12-12 ("Yes, build it"); in progress
Design: the AURA phone design artifact named in `docs/design/aura-phone/README.md`, plus the 8 screenshots the owner sent on 2026-12-12 (Home, side menu, Chats, Projects, Code list, Code session, File diff, Settings).
Supersedes, for the phone and web app only: decision P1 and the non-goals of `docs/superpowers/specs/2026-12-04-aura-engineer-phone-redesign-design.md` (Home, side drawer, Chats, general Settings, Appearance, navy palette).

## User decisions (do not re-ask)

2026-12-12, from the owner:

1. Scope: all of it. Close the gaps in the six Engineer screens already built, add the five screens left out (Home, side menu, Chats, Settings, Appearance), switch to the design's navy colours, and split the work into several draft PRs.
2. Navigation: on phones the side menu replaces the bottom bar. Copilot becomes Chats, Engineer becomes Code, You becomes Settings. Everything that lives in You today moves into Settings, so nothing is lost.
3. Colours: navy applies across the whole phone and web app. The operator console (`aura_admin`) keeps its current colours.
4. Modes: dark mode becomes navy. Light mode keeps today's light colours plus the new blue accent.
5. Home: the design's layout (AURA logo, greeting, three suggestion cards, pill composer, disclaimer) with Copilot's own wording and suggestions.

Settled in this plan (the owner can still overrule them at approval):

6. Projects on the phone stay read-only (later-phases spec 2.4), so the design's "New project" button is left out.
7. Appearance has no screenshot: the existing Appearance page is restyled in navy. No accent picker, no five accents.
8. Tool rows show the green +A and red −R counts, as the design and spec 6.3 show.
9. Titles stay left-aligned app-wide. Only the session page and file view centre their title with a subtitle, as the design shows.
10. The desktop IDE keeps its grey Engineer palette; its own approved spec (2026-12-04 desktop IDE redesign, section 4) governs it.
11. Wide web layouts keep a rail, restyled in navy and renamed (Chats, Code, Settings). The side menu is for phones (width under 768).
12. The "Ask Copilot" shortcut button is hidden on pages that have their own floating button (Memory, Custom agents, Life hub), so it no longer covers Memory's Add.
13. Where the design leaves out empty, loading and error states, today's states stay, restyled with the navy tokens.

## Colours

New `color.navy` palette in `design/tokens/aura.tokens.json`, read by the client only. `color.aura` stays as it is, so the console's generated CSS does not change (`node design/tokens/build.mjs --check` proves it).

| Role | Dark (navy) | Light |
| --- | --- | --- |
| background | #0B1320 | today's light |
| panel (side menu) | #0E1525 | today's light |
| surface (cards) | #121A2D | today's light |
| surfaceVariant (selected) | #1E2D4A | today's light |
| border | #2A3A5C | today's light |
| brand (accent) | #6FA8FF | #2563EB (a darker step of the same blue, so white text passes AA) |
| onBrand | #0B1320 | #FFFFFF |
| textPrimary | #E8EDF7 | today's light |
| textSecondary | #9FADC6 | today's light |
| textDisabled | #8796B2 | today's light |
| user message | #1E2D4A with #E8EDF7 text | #2563EB with white text |

Values are sampled from the screenshots and checked by `test/design_system_contrast_test.dart`, which now also gates Material's main buttons (`onBrand` on `brand`): white on the old #6366F1 measured 4.47:1, dark ink on #6FA8FF measures 7.7:1 and white on #2563EB 5.2:1. A new `onUserBubble` role lets the dark user message be navy with light text while `onBrand` stays a dark ink.

## Pull requests

Each is a draft from its own branch. PR 1 goes first; 2, 3 and 4 are built on it.

1. **Navy colours** (`claude/client-navy-theme`): the token palette, generated Dart, `AuraPalette.navyDark/navyLight`, theme wiring for the phone and web app (main and Engineer screens), contrast test cases, this plan file.
2. **Code screens** (`claude/client-navy-code-screens`): the gaps listed in the working notes for Code sessions, session chat, file view, Remote Control, notifications and projects. New `EngineerToolRow`, one Engineer composer, the approval card, command block, diff gutter, inline pairing card, grouped notifications, project tiles. `Courier` becomes `AuraTypography.code`.
3. **Home and Chats** (`claude/client-navy-home-chats`): Copilot's empty state in the Home layout, and the Chats list grouped Today, Yesterday and Earlier, with search and a New chat button.
4. **Side menu and Settings** (`claude/client-navy-side-menu`): the phone side menu (New chat, Chats, Projects, Code, Recents, profile row opening Settings), Settings with everything from You in grouped sections, `/you` redirecting to `/settings`, the rail renames, the Appearance restyle, the shortcut button fix.

Every new string goes into `app_en.arb` and `app_ar.arb`, with l10n regenerated. Every new screen gets a widget test in English and Arabic (RTL). API changes: none.

## Overlap with open drafts

- #534 changes `server_approvals_banner.dart` and `engineer_session_page_test`: PR 2 rebases after it.
- #536 changes `engineer_remote_session_page.dart`: PR 2 rebases after it.
- #537 changes the chat empty-state suggestions: PR 3 keeps its suggestion list and rebases after it.
- All four touch the ARB files, so each later PR regenerates l10n after rebasing.

Suggested merge order: #534, #536, #537, then 1, 4, 3, 2.

## Checks

`flutter analyze`, `flutter test`, `dart run build_runner build --delete-conflicting-outputs`, `node design/tokens/build.mjs --check`, and widget screenshots rendered in tests for each PR description. Nothing is merged or deployed by Claude: merging to main deploys to Railway.
