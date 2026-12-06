# Client UI designs: implementation plan

Date 2026-12-06. Planning only; no code was changed. Files named are estimates until verified during implementation. Toolchain commands per layer are in `01-as-is-system-map.md`. Every item that touches `aura_client/` ends with `flutter analyze` (clean) and `flutter test` (quote counts), per `CLAUDE.md`.

## Release blockers (P0/P1)

| WP | Scope | Links | Layers and likely files | Depends on | Acceptance and test strategy |
|---|---|---|---|---|---|
| WP-01 | **Evidence run.** On Windows and Linux desktop and one Android phone: capture each built screen beside its design (light, dark, English, Arabic; compact, standard, wide); run a screen-reader pass; write `docs/reports/client-ui-conformance-<date>.md`. No code. | UI-002, UX-001, A11Y-007 | owner's devices | none | Report exists, one row per design screen with a deviation list. Nothing in the specs' "built" language is upgraded without it. |
| WP-02 | **Remote Control to contract (D2).** 12-character key; daemon redeems; the two IDE switches; hostd refuses terminal commands when the switch is off; keep per-call confirmation and the greyed "Auto-approve"; rename "Pair mobile"; amend specs 12-04 and 12-05; write and get the ADR approved. | UI-001, SEC-001..006 | `aura_backend/aura_core/domain/remote.py`, `api/remote_control.py` (persist links), `aura_hostd/lib/src/`, `aura_client/lib/desktop/remote/`, `features/engineering/.../engineer_remote_control_page.dart`, `docs/architecture/` | none (OD1 decided as D3) | Backend unit tests (length, expiry, single use, attempt cap, restart persistence); hostd tests; client widget tests; `dart test` and `pytest` green; live phone-and-computer report in `docs/reports/` before "proven". |
| WP-03 | **Push routing.** Use `link_id` and a `kind` field to route IDE session pushes to `/engineer-remote-session/:id`; cloud and local to their own pages; unknown to Engineer home. | UI-003, FR-004 | `core/notifications/push_registrar.dart`, backend payload if `link_id` missing | none | Table test over every push type and id family; one new test per kind. Small, do first. |
| WP-04 | **Accessibility and state gate.** Fix Snackbar text colours, destructive and primary button pairs, banner/empty-state semantics (remove `excludeSemantics` from the action area or hand-build the merged node), Retry on Copilot, Knowledge, Notification centre, Approvals empty; replace raw error strings; console pills; add the tests that would have caught each (`ensureSemantics` finds actions, `meetsGuideline`, text scale 2.0 at 320 px in en and ar, widened `aaTextPairs`, `lib/desktop` colour and text ratchets, tests for Onboarding, Memory, Knowledge Center, Notification centre). | UI-004..007, 010, 017, 021, 026; A11Y-001..004, FR-001 | `core/design_system/components/*`, `aura_theme_v2.dart`, `features/knowledge`, `features/chat`, `features/notifications`; `aura_admin/src/components/ui/status-pill.tsx`, `app/globals.css`; tests | none | New tests fail before the fix and pass after; analyze clean; test count stated; console lint, build and e2e green; Learning and Audit get a spec. |
| WP-05 | **Desktop redesign phase 2.** Chat panel to spec: header, new, history grouped and searchable, `@` and `/`, model and project/branch pickers, line counts, Accept all and Reject, task-branch commit with hooks off, "phone is in this chat" banner; Run menu to Debug Console; Settings rows; status-bar Remote and Branch popovers; editor chrome; terminal toolbar; keyboard access (tabs, resize, graph). | UI-008, 013, 014, 015; FR-007, FR-008, A11Y-005, NFR-001 | `lib/desktop/agent/`, `shell/`, `editor/`, `terminal/`, `settings/`, `aura_hostd` git service | WP-02 for the remote banner | Widget test per control; smoke at 4 widths en and ar; a minimum window size; live check on Windows (owner). Split into reviewable PRs by region (spec s.9). |
| WP-06 | **Engineer phone completion.** FR-002 states; approval card expiry and offline gating (after a server check of what Approve does offline); home sessions list with cloud and IDE sessions, computer line and pairing; dedicated file view with copy, counts, undo where the backend has it. | UI-011, 012, 022; FR-002, 003, 005, 006 | `features/engineering/presentation/*`, `features/chat/.../engineer_confirmation_card.dart`, `data/` repositories | WP-03; cloud half coordinated with the cloud-sessions plan (WP-09 there) | One widget test per state; screens captured in WP-01 re-run. |
| WP-07 | **Web shell failure states.** Make the noscript message visible; light-theme and manifest colour alignment; run `scripts/web-app-smoke.js` on a real build. | UI-009, 028; FR-009, NFR-005 | `aura_client/web/index.html`, `splash.css`, `manifest.json`, `pubspec.yaml` | a Flutter web build | JS-off probe shows the message; smoke output committed. |

## Required before general availability (P2)

| WP | Scope | Links |
|---|---|---|
| WP-08 | Tap targets, untranslated strings and Arabic letter-spacing, console a11y (palette semantics, skip link, `<main>`, table labels, Google-unavailable message), locale-aware money and dates. | UI-018..020; A11Y-003, A11Y-006, NFR-002, NFR-003 |
| WP-09 | One typeface per product (R1): bundle Outfit for the app; align console and spec. | UI-024, UX-003 |
| WP-10 | Hard-coded colour cleanup: git chips contrast, Analytics page to palette, semantic `Colors.*` to roles, Courier to `AuraTypography.code`, ratchets. | UI-016, 029; UX-002 |
| WP-11 | Push content rules and finished/failed alerts for every Engineer turn; iOS Firebase (owner). | UI-025, R6 |
| WP-12 | Documentation refresh at one commit, plus amend specs 11-17 (R2), 12-04 and 12-05. | UI-027; UX-004 |

## Important after launch (P3) and deferred

Raw widget migration and density (UI-030, 035), Google logo asset (UI-031), border contrast policy (UI-032), console token drift (UI-033), install-page RTL (UI-034), phone project management (UI-023, needs backend, deferred X1).

## Sequencing

WP-03 first (small, independent). WP-04 and WP-07 can run in parallel with it. WP-02 needs an ADR (Proposed, owner accepts) alongside the code. WP-01 runs on the owner's devices whenever builds exist, and again after WP-05/06. WP-05 and WP-06 are the largest; split by region. Backend before client where a route is needed (WP-02, WP-11). CI: none of the client, console or hostd workflows is known to run (CB-44, CB-50), so each package's verification is local until that is resolved; say so in every PR.

## Verification still required

The commands in each package; plus the live checks in WP-01, WP-02 and WP-05 that no automated test can replace: font fallback per platform, screen-reader output, RTL by eye, real pairing with a real daemon, real push on a device.
