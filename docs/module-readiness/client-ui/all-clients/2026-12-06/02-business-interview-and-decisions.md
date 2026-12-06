# Client UI designs: interview, decisions, assumptions

Date 2026-12-06.

## Decision log (user-confirmed)

| ID | Question | Answer | Source | Affects |
|---|---|---|---|---|
| D1 | Which "Clients' UI designs" are in scope? | All client UI: phone/web app, desktop IDE, console, web shell, design system. | USER, this conversation | All reports |
| D2 | Which spec governs the IDE's Remote Control (key, switches, auto-approve)? | **Split.** Keep no auto-approve (the daemon confirms every remote command or write; 12-05 A1), so **O5 is superseded**. Restore the `XXXX-XXXX-XXXX` key (**O7 stands**) and the two switches (**O8 stands**). | USER, this conversation (recommendation accepted) | UI-001, REQ SEC-001..004; spec 12-04 and 12-05 both need amending |

D2 consequence to carry out: spec `2026-12-04-aura-desktop-ide-redesign-design.md` must mark O5 superseded; `2026-12-05-ide-remote-shared-contract.md` A5 and `2026-12-05-aura-ide-desktop-design.md` A6 (6-character key) must be reversed or re-approved; an ADR is still required before IDE phase 4.

## Prior decisions that already answer questions (not re-asked)

| Source | Decision | Effect here |
|---|---|---|
| `docs/plans/mobile-desktop-split_plan.md`, "User decisions (do not re-ask)", 2026-11-17 | Life Hub and Today hidden from navigation and routes | Their absence is intended. Drift is in docs only (UI-027). |
| Spec 12-04, O1/O2/O3 | IDE and phone Engineer use grey and `#3170DC`; Copilot, You and console keep indigo; light and dark both stay; one accent | The two-palette split is approved, not a defect. |
| Spec 12-04, O10 | Connectors and Test & Debug deferred (greyed) | Their absence is not a gap. |
| Phone spec P6, superseded 2026-12-06 | Cloud sessions open to staff and paying customers | Covered by the cloud-sessions audit, excluded here. |

## Assumptions (not verified, not approved)

| ID | Assumption | Basis |
|---|---|---|
| A1 | Subagent contrast figures are right where I did not recompute them (snackbar light theme, console pills, install page). | Computed with the WCAG formula; three dark-theme figures matched my own computation. |
| A2 | `Semantics(excludeSemantics: true)` on a parent hides child buttons from assistive tech (UI-006). | Flutter's documented behaviour; no screen reader was run. |
| A3 | Arabic letter-spacing on login and a few headings can break letter joining (UI-019). | Known Flutter behaviour; not seen on a device. |

## Recommendations awaiting your decision (non-blocking for the report; each blocks its own work package)

| ID | Recommendation | Blocks |
|---|---|---|
| R1 | Declare **one** typeface per product. Either ship Outfit (bundled, not fetched) for the app and use it in the console, or amend the 2026-11-17 spec to say the console uses system fonts and the app uses Outfit. Recommend: bundle Outfit and amend the spec to match what ships. | UI-024, WP-09 |
| R2 | Treat the 2026-11-17 spec's "no Tailwind/Radix" non-goal as superseded by what shipped, and amend it. | UI-027 |
| R3 | Show approval expiry (24 h) on the approval card and disable Approve while the computer is offline, pending a server-behaviour check of what Approve does offline. | UI-011 |
| R4 | Fix the IDE-session push route (`link_id` to `/engineer-remote-session/:id`) before any further phone work. | UI-003 |
| R5 | Make accessibility a gate: add `meetsGuideline` text-contrast and tap-target tests, text-scale tests on the principal screens, and button/snackbar/banner pairs to `aaTextPairs`. | UI-017, WP-04 |
| R6 | Raise Engineer push so the headline is never sent for the Engineer persona (spec 6.7 anti-goal) and every Engineer turn end sends one alert. | UI-025 |

## Open decisions

| ID | Question | Why it matters | Recommendation |
|---|---|---|---|
| OD1 | With phone auto-approve dropped (D2), what does the IDE switch "Require approval for each action" do? O8 defined it as overriding auto-approve, which no longer exists. | Decides SEC-003's behaviour and its test. | Make it mean "also ask on the computer, in the IDE, before each remote action runs", off by default; keep the phone approval either way. Not yet decided by the user. |

## Deferred

| ID | Item | Owner/impact |
|---|---|---|
| X1 | Phone project management (create, edit, attach, builds) has no backend; the spec lists it as phase 4 work. | Owner to schedule backend; blocks UI-023 only |
| X2 | Native Arabic review of both apps and the console drafts. | Owner; blocks any "Arabic done" claim |
| X3 | iOS push and sign-in setup (Firebase plist, Apple sign-in, team id). | Owner-only (CB items) |
