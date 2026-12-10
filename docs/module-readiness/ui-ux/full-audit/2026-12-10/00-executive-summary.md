# UI/UX module: production-readiness executive summary (2026-12-10)

**Mode:** DISCOVER (read-only). No application code, test, config or existing document was changed.
**Base:** `main` at `a4db16dd`, worktree `Anas/module-readiness-tools-c2745a`.
**Owner decisions used:** [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md)
(R1, R2, R3, R5, R6, R7, R8, R9, R9a-c, R11, R13, R13a, R16, R21, D-5; cited by ID throughout).
**Nothing was run on a device, emulator, browser, screen reader or live backend.**

Path convention: Flutter paths are relative to `aura_client/` (for example `lib/core/routing/router.dart`);
console paths to `aura_admin/`; backend paths to `aura_backend/`. The 2026-12-06 report
(`docs/module-readiness/client-ui/all-clients/2026-12-06/`) was used as hints only (decision D-1); every
finding below was re-read at `a4db16dd`.

## Files in this set

| File | Contents |
|---|---|
| `00-executive-summary.md` | This page |
| [`01-as-is-system-map.md`](01-as-is-system-map.md) | Screens and routes per client, hidden-on-purpose list, design system, theming, l10n/RTL, Projects as-is |
| [`03-requirements-and-acceptance-criteria.md`](03-requirements-and-acceptance-criteria.md) | UXR-, FR-UX-, NFR-UX- requirements with testable acceptance criteria |
| [`04-gap-and-risk-register.md`](04-gap-and-risk-register.md) | UX-001 to UX-039 and UX-101 to UX-113, accepted risks, open questions |
| [`05-implementation-plan.md`](05-implementation-plan.md) | WP-UX-01 to WP-UX-17 by release stage, owner-only steps, backend dependencies |
| [`06-requirement-traceability-and-test-matrix.md`](06-requirement-traceability-and-test-matrix.md) | Requirement to evidence to status to gap to verification |

No `07-production-readiness-report.md` is written in this pass (by instruction).

## Scope

In scope: every user-facing client surface. The Flutter app on phone, on the web (`/app/`) and as the
Windows/Linux Desktop IDE; the operator console `aura_admin/`; the web shell (`aura_client/web/` served by
`aura_web/`). Dimensions: screens and routes, states, errors, destructive actions, push routing and wording,
accessibility (contrast, semantics, tap targets, text scale, motion), localization and RTL, design-system
use, performance of long lists, and the UI that the owner's decisions of 2026-12-10 require.

**Projects is now in scope** (R6: "add a navigation entry and bring it to release quality"). A short
read-only audit of `lib/features/projects/` is included (UX-101 to UX-113).

Cross-referenced only: backend payloads and routes behind the screens (Agents, Tools and Storage audits of the
same date own them). Where a UI requirement depends on backend work, the dependency is named in
`05-implementation-plan.md`.

## What was run, and the exact results

All runs were local, on Windows, from `aura_client/`, with `TMP=TEMP=E:/aura_audit_tmp/tmp`. They are **not**
CI results.

| Command | Result |
|---|---|
| `flutter --version` | Flutter 3.44.6 stable, rev `ee80f08bbf` (the CI pin) |
| `flutter pub get` | `Got dependencies!`, exit 0. Side effect: rewrote 7 committed plugin-registrant files under `linux/`, `macos/`, `windows/` with LF line endings (content identical). Restored with `git checkout --`; tree clean afterwards |
| `flutter analyze` | `No issues found! (ran in 42.0s)`, exit 0 |
| `flutter test` on 16 targeted files (design-system a11y, contrast and components; state views; text scale; RTL; icon tooltips; Arabic locale; text direction; Remote Control wording; desktop IDE routes; Engineer notifications; legacy colour ratchet; web shell; shell IA; desktop keyboard access) | **`01:10 +230: All tests passed!`**, exit 0 (230 passed, 0 failed, 0 skipped). Full suite not run (by instruction) |
| Projects tests | **None exist.** No file under `aura_client/test/` imports `projects_page.dart`, `projects_view_model.dart`, `project_repository.dart` or `project_providers.dart` (grep). `test/desktop/remote_project_test.dart` covers the unrelated desktop remote-project helper. Nothing was run for Projects; this is itself a finding (UX-102) |
| WCAG contrast arithmetic | Computed from token values with a Node script (not a render). Ratios are quoted in the register |
| ARB key parity | `app_en.arb` and `app_ar.arb`: 2543 keys each, 0 missing in Arabic, 22 identical to English (brand names, git verbs) |

**Console checks were NOT run.** `tsc` from the worktree stopped at `TS2307: Cannot find module 'react'`
(exit 2) because `node_modules` is not installed in the worktree. That result is inconclusive and counts as
not run. ESLint, `next build`, the 22 Playwright e2e specs and `tests/unit/pill-contrast.spec.ts` were also
not run. Console findings rest on reading code and on computed contrast only.

## Findings by severity

| Severity | Open | IDs |
|---|---|---|
| P0 | 1 | UX-001 |
| P1 | 14 | UX-002, UX-003, UX-004, UX-005, UX-030, UX-033, UX-034, UX-035, UX-036, UX-037, UX-101, UX-102, UX-103, UX-104 |
| P2 | 18 | UX-007, UX-008, UX-010, UX-011, UX-012, UX-013, UX-014, UX-015, UX-016, UX-031, UX-032, UX-039, UX-105, UX-106, UX-107, UX-108, UX-109, UX-110 |
| P3 | 18 | UX-006, UX-009, UX-017 to UX-023, UX-025 to UX-029, UX-038, UX-111, UX-112, UX-113 |
| **Total open** | **51** | UX-024 is closed as superseded (split into UX-031 for Goals and UX-104 for Projects) |

Of the 51, 13 are Projects findings (UX-101 to UX-113) and 10 are decided-but-unbuilt UI (UX-030 to UX-039).

## Verdict

**NO-SHIP.** One P0 is open:

- **UX-001: no design-conformance evidence for any signed-in screen.** The 2026-12-06 conformance report
  captured 0 of the 24 designed screens; there are no golden tests and no `meetsGuideline` checks in
  `aura_client/test`. Nothing that depends on how a signed-in screen looks (layout, light/dark, Arabic, screen
  reader) can be called done.

The top P1 blockers behind it:

1. **UX-002** Approval push for an IDE or cloud session opens the phone's local-chat page
   (`aura_backend/aura_core/push/notifier.py:102` sends no `session_kind`/`link_id`;
   `lib/core/notifications/push_registrar.dart:97-104` then falls back to `/engineer-session/<id>`).
2. **UX-003** Knowledge and Memory deletes are one tap (`lib/features/knowledge/presentation/knowledge_center_page.dart:281-286`);
   R1 requires a confirmation **and** an Undo.
3. **UX-004** A cloud session paused for approval dead-ends on the phone; R2 requires approving there.
4. **UX-005** The IDE agent panel still lacks Accept all / Reject, change counts and branch pickers.
5. **Decided-but-unbuilt UI:** Automations still visible though R7 hides it (UX-030); tool chips show intent,
   not outcome, and there is no enabled-tools list (R16, UX-033); Stop all is only on the Engineer run-history
   page (D-5, UX-034); no agent-page UI for schedules/triggers, pre-approvals or team agents (R9, R9c, R13;
   UX-035 to UX-037).
6. **Projects is not release quality** (R6): "Edit" does nothing and status cannot be changed (UX-101), no
   tests at all (UX-102), one-tap delete (UX-103), no navigation entry (UX-104).

## Status of the 2026-12-06 findings (summary)

| Prior | Now | Detail |
|---|---|---|
| UI-001 Remote Control key and switches (P0) | Mostly fixed | 12-character key, "Allow terminal commands from phone" and "Require approval for each action" are built. R3 keeps redemption in the IDE app as an accepted risk; residual is documentation only (UX-006, P3) |
| UI-002 No design-conformance evidence (P0) | **Still open** | Now UX-001 |
| UI-003 IDE-session push opens wrong route (P0) | Fixed for finished/failed/chat_reply; **open for approval_needed** | Now UX-002 |
| UI-004 Snackbar contrast (P1) | Fixed | Computed 4.69 to 7.60:1 across the four palettes; test passed |
| UI-005 Button contrast (P1) | Fixed for `AuraButton`; theme-level buttons residual | UX-008, UX-017 |
| UI-006 Empty state / banner hide actions from screen readers (P1) | Fixed; same defect in compact `AuraFailureView` | UX-007 |
| UI-007 Missing Retry / raw errors (P1) | Fixed on the named screens; residual in Automations | UX-009 (now hidden by R7) |
| UI-008 Desktop chat phase 2 (P1) | Partly built | UX-005 |
| UI-009 No-JS message hidden (P1) | Fixed | `web/index.html:61`; `web_shell_test` passed |
| UI-010 Console light pills under 4.5:1 (P1) | Fixed (computed) | 5.73 to 6.70:1 light; spec not run |
| UI-011 Approval card states (P1) | Fixed | expiry, streaming, block reasons |
| UI-012 Phone file view / cloud client (P1) | Mostly fixed | residual cloud approval is UX-004 |

P2/P3 carry-overs: UI-017, UI-018, UI-019, UI-020, UI-024, UI-027 still open (now UX-015, UX-011, UX-010,
UX-014, UX-012, UX-013); UI-026, UI-028, UI-035 fixed; UI-016 changed. Full table in
`04-gap-and-risk-register.md`.

## Decisions applied

| Decision | Effect on this report |
|---|---|
| R1 | Knowledge and Memory deletes: confirm **and** Undo (UX-003, UXR-03). Projects delete gets the same pattern by analogy; owner to confirm (UX-103) |
| R2 | Cloud approval on the phone is required (UX-004, FR-UX-03) |
| R3 | IDE keeps redeeming the pairing key; accepted risk, owner: product owner. UX-006 drops to P3 (ADR status and renumbering only) |
| R5 | Bundle the brand fonts (UX-012, NFR-UX-08) |
| R6 | Goals hidden (UX-031). Projects gets a navigation entry and must reach release quality (UX-101 to UX-113, UXR-06) |
| R7 | Automations hidden and stays hidden (UX-030). UX-009 no longer blocks: it becomes P3, relevant only if Automations returns |
| R8 | Engineer push text generic and localized (UX-032, FR-UX-02) |
| R9, R9a, R9b, R9c, R9c-taint, R13, R13a | Agent-page UI for schedules, triggers, guardrails, pre-approvals and team agents (UX-035 to UX-037) |
| R11 | Console support view metadata-only; the current console already shows metadata only (UX-038, P3) |
| R16 | Outcome chips and an enabled-tools list (UX-033) |
| R21 | Export wording mirrors erasure; remove the "end-to-end encrypted" claim (UX-039) |
| D-5 | Stop all reachable for every user (UX-034; cross-reference AG-113 in the Agents audit) |

## What cannot be verified headlessly

- Any signed-in screen beside its design, in light and dark, English and Arabic (UX-001).
- Screen-reader output: TalkBack, VoiceOver, NVDA/Narrator, and the browser screen reader on the Flutter web
  semantics tree; focus order on device.
- Font fallback per platform and Arabic letter joining under `letterSpacing` (UX-010, UX-012).
- Push delivery and tap routing on a real phone (UX-002 is reasoned from code).
- Runtime performance (jank, memory) of long lists, the terminal and the git graph (UX-022).
- Console lint, typecheck, build, e2e and the pill-contrast spec (not installed in the worktree).
- The web shell without JavaScript in a real browser; the CSP smoke script `scripts/web-app-smoke.js`.
- Backend behaviour behind the screens beyond the files cited.

The owner-only steps that close these are listed in `05-implementation-plan.md` (device runs, screen-reader
pass, native Arabic review, iOS Firebase configuration).

## Update after this report was written (2026-12-10)

The owner answered Q-1..Q-6 the same day (F-5..F-10 in [the decision log](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md)): Projects delete gets confirm + Undo (F-5); the Engineer page becomes "Repositories" (F-6); personal Projects appears on **all clients including the desktop IDE** (F-7); **Projects contain tasks and Tasks is unhidden** this release (F-8); push text is localized server-side (F-9); the IDE terminal follows the theme (F-10). F-7 and F-8 enlarge scope; Tasks was audited afterwards in [04b-tasks-supplement.md](04b-tasks-supplement.md). Verdict unchanged: NO-SHIP.
