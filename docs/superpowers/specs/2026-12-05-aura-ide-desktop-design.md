# AURA AI IDE: desktop design (first slice)

Date 2026-12-05. Branch `anas/aura-ide-desktop`. Inputs: `2026-12-04-aura-ide-designs-findings.md`
(designs, gaps) and `2026-12-05-ide-remote-shared-contract.md` (what the phone session builds
against). Plan: `plans/2026-12-05-aura-ide-desktop.md`.


> **Update after merging `main` (2026-12-05).** `main` landed its own IDE redesign while this branch
> was open: the grey/blue palette, title bar and menus, a Settings view (with a Remote Control
> category and account screens) and greyed-out Connectors / Test & Debug / Search / Remote Explorer /
> Extensions, all with their own tests. Where this spec duplicated that, **main wins** and the
> duplicate was removed: the `AuraIdeTheme` extension (sec. 3), the account menu, and the live
> Connectors and Test & Debug panels (sec. 5.2, 5.3) -- those two stay greyed as main has them.
> What this branch still adds: the Git graph (5.1), the phone pairing dialog, opened from
> Settings > Remote Control (5.4), and the backend routes (5.5). Sections 3, 5.2, 5.3 and the
> account menu in 5.4 describe work that is no longer part of this change.

## 1. Goal and scope

Bring `aura_client/lib/desktop/` closer to the 2026-12-04 designer's IDE, **only the parts the
designer says work**: chat (right); Explorer, Git with a branch/merge/tag graph, Connectors, Test &
Debug (left); Terminal, Problems, Debug Console (bottom); editor (centre). Everything else stays
visible but greyed out. Plus what the design lacks and the findings call out: sign-in/account/
sign-out, Control Center still reachable, and the new **Remote Control** pairing.

Out of scope for this slice (listed so nobody assumes them): workspace search, Remote Explorer,
Extensions, test discovery/run, `@` mentions, `/` commands and a model picker in the agent
composer, breadcrumbs/minimap, the IDE-side approval card (§5.3), custom title bar and menu bar,
format/definition/references/rename (still `UnimplementedError`), the phone Engineer tab.

## 2. Assumptions (the user has not decided these; defaults chosen, change by editing here)

| # | Assumption |
|---|---|
| A1 | No "auto-approve file edits". The daemon requires confirmation of every remote command or write (`aura_hostd` `task_handler.dart`, `_requireRemoteConfirmation`). |
| A2 | Pairing follows the designs (phone shows the key, IDE accepts it). The old `/auth/desktop/pair/*` flow is untouched and still pairs the daemon. |
| A3 | Named "Remote Control" on desktop, "Connected desktops" on phone. |
| A4 | The IDE look (`#181818`/`#1E1E1E`, blue `#3170DC`) applies to the desktop IDE only, via a theme extension. The 2026-11-17 app-wide brand is unchanged. |
| A5 | Greyed-out features are visible but disabled, with a tooltip that says "Coming soon". |
| A6 | ~~Key format is the phone design's `A7K-92X` (6 characters), not the desktop mock's `XXXX-XXXX-XXXX`, which is read as a placeholder.~~ **Reversed 2026-12-06 by decision D2:** the key is `XXXX-XXXX-XXXX` (12 characters). 10 minutes, single use. See ADR-073. |
| A7 | Both ends must be signed in to the same account. |

## 3. Look (`desktop/shell/aura_ide_theme.dart`)

`AuraIdeTheme` (a `ThemeExtension`) carries the four IDE colours. `applyAuraIdeTheme` replaces the
`AuraPalette` extension *inside* `DesktopShell`'s `Theme` with a grey+blue palette, so every IDE
widget (all read `AuraPalette.of`) re-colours without edits. Status colours (success, warning,
danger, info) keep their meaning. Pages outside the shell keep the brand. Test: contrast of every
text pair on the IDE surfaces is WCAG AA, and the app theme is unchanged by the call.

## 4. Layout

Activity bar (left, scrollable so a short window cannot overflow): Explorer, Go to File, Source
Control, **Connectors**, **Test & Debug**, Agents (toggle chat), AURA (Control Center), then
disabled Search, Remote Explorer, Extensions; bottom: **Account menu**, Panel toggle. Two new
`PrimarySidebarPanel` values (`connectors`, `testDebug`); stored layouts from older builds still
load (unknown names fall back to the default).

## 5. Features

### 5.1 Git graph
`hostd` `git log` gains `all` (`--all --topo-order`) and returns `parents` and `refs` per commit
(additive; the old four fields and default behaviour are unchanged). `git_graph_layout.dart` is a
pure lane layout (rows of node lane, passing/entering/exiting lanes); `git_graph_view.dart` paints
it and shows HEAD/branch/remote/tag chips. The history list in the Git panel uses it. A history cut
off by the limit shows its last line leaving the bottom. A line that joins an older line takes
that line's lane (stable, if not always the leftmost; accepted).

### 5.2 Connectors
Read-only status of what the Engineer can reach: this computer (`GET /host/folders`) and GitHub
(`GET /integrations/github/status`), with Refresh. Connecting stays in the existing flows.

### 5.3 Test & Debug
Drives the existing DAP session (start on the active file, continue, step, stop) and lists/clears
breakpoints. Test discovery is not built and the panel says so. **IDE approval card (deferred):**
the contract (§4) names an IDE-side confirmation for calls typed in the agent panel; the design
shows none and today's agent already confirms through the chat card, so no new card is built here.

### 5.4 Account menu and Remote Control
Account button: signed-in name, **Remote Control**, **Control Center**, **Sign out**. The dialog
takes the key (upper-cased, hyphen after three, disabled until six valid characters), calls
`POST /api/v3/remote/pair/accept` with this machine's hostname and platform, and lists/unlinks
phones (`GET /remote/phones`, `DELETE /remote/phones/{id}`). Errors: 400 = "wrong, expired or
already used" (the server does not say which), 429 = too many wrong keys. The dialog states what
pairing does *not* grant (A1, and the daemon's own remote-control switch).

### 5.5 Backend (`aura_backend/aura_core/api/remote_control.py`)
Routes in the contract. *(2026-12-06: out of date. The store is `PostgresRemoteControlStore` (migration 0044) whenever the backend runs on Postgres, so links survive a restart and are shared by workers; only the in-memory adapter, used by the default test suite and local runs, drops them.)* Original text: in-process store with an injectable clock; a restart drops pending keys
(the person asks for a new one) and links, and several workers would need a shared store (stated in
the module). Wrong keys: 5 per 10 minutes per user. Keys: 10 per hour per user. A new key cancels
the older pending one. Another account's key answers like an unknown one. The phone-facing routes
have no caller yet and are triaged in `scripts/api_reachability.py`.

## 6. Errors and edge cases
Offline backend: dialog shows "Could not reach AURA". Signed out: Remote Control is disabled in
the menu. No workspace: Test & Debug cannot start (disabled, with the reason). A daemon older than
this change returns commits without `parents`/`refs`: the graph degrades to a single lane.

## 7. Not done / honest limits
Online status in `GET /remote/desktops` is account-level, not per desktop. Linked state is lost on
backend restart. Colours in the designs were sampled from screenshots, so they are close, not
exact. No Windows or macOS run: headless Linux only.

## 8. Tests
Backend `tests/unit/test_remote_control.py` (rules, expiry via clock, single use, account
isolation, throttles); `aura_hostd/test/git_service_test.dart` (`all`, parents, refs, tags);
client `test/desktop/{git_graph_layout,aura_ide_theme,remote_control}_test.dart`; existing suites
unchanged and green (`flutter analyze`, `flutter test`, `pytest tests/architecture`, route-auth).

## 9. Exit criteria ("proven", not just "built")
Built and unit-tested is this slice. It is **not proven** until, on a Windows or Linux desktop
with a real backend: (1) a phone-generated key is accepted in Settings and the phone sees the
link; (2) a wrong key and an expired key are refused; (3) the Git panel graph of a real repo with
a merge and a tag matches `git log --graph`; (4) Connectors and Test & Debug open and show live
state. Report the result in `docs/reports/` before updating `docs/status/`.
