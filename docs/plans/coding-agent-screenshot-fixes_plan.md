# Plan: Coding Agent fixes from the "improve the Web design" screenshot

Date: 2026-12-16. Branch `claude/coding-agent-screenshot-fixes` (base `main` @ bdc8e0d).

## Goal

A Coding Agent turn that needs approval should read as one clear piece of work: no step
reference errors, no "planned 5, worked through 2" mismatch, no second reply that looks
unrelated, a readable top bar on a phone, and a notice that says plainly why private content
can't be used.

## User decisions (do not re-ask)

- 2026-12-16: fix issues 2 to 6 in one draft PR; issue 1 (which model may read private
  content) is a Railway setting the owner changes, reported with options, not changed here.
- 2026-12-16: designs approved with "Build as shown":
  1. The reply after approval is labelled "<lead agent> · after your approval". The held reply
     says it was approved and the work continued below, and its incomplete-plan notice is
     hidden. A decline still shows the notice.
  2. Step references (`${sN.output}`) are fixed when the plan is made: ids are made canonical
     (s1..sN) and every reference, nested ones included, is remapped, so execution never sees
     an unknown id such as `s0`.
  3. Phone top bar has two lines: the agent that answered last, then the model in full and the
     repository. Only the repository is cut. Share with team moves into the ⋯ menu, and the
     separate settings button is desktop-only (the second line opens the settings).
  4. When no model on the server may read private content, tools whose output is private are
     left out of the turn (no approval card), and the turn's notice names the cause
     (degraded reason `private_tools_skipped`).
  5. The step fold counts plan steps only (not the route and skill frames). While calls wait
     for approval it reads "Planned N steps · waiting for your OK".
  6. New notice wording in English and Egyptian Arabic; stored rows with the old English
     wording are mapped to the new localized notices.

## Backend (`aura_backend`)

- `planning/engine.py`: `_canonicalise_output_tokens`, recursive `_remap_output_tokens`.
- `kernel/turn_scope.py`: `private_unservable`, `skipped_private_tools`.
- `kernel/kernel.py`: `_without_private_output_tools`, `PRIVATE_TOOLS_SKIPPED_NOTE`.
- Tests: `tests/unit/test_plan_step_references.py`, `TestPrivateOutputTools` in
  `test_unservable_private_context.py`.

## Client (`aura_client`)

- `TurnMeta`: `continues_agent`, `continued_below` (additive, optional in JSON).
- `ChatRepository.confirmPendingCalls` passes the held turn's agent to the resend and marks
  the held row `continued_below`.
- Widgets: persona badge suffix, continued-below hint, step fold count, two-line mobile
  title, subtitle that never cuts the model, Share in the overflow menu, status-row reason.
- l10n: `chatAfterYourApproval`, `chatApprovedContinuedBelow`, `chatStepsPlannedWaiting`,
  `chatTurnPrivateToolsSkipped`, new `engineerUnavailableNotice` and
  `chatPrivateContentUnavailableNotice` texts (EN + AR).

## Contract

No API change. The new degraded reason `private_tools_skipped` is a new string value; older
clients show it as a generic degraded turn.

## Issue 1 (owner's Railway setting)

Recommended: set `AURA_PROVIDER_HOSTED1_MAX_DATA_CLASSIFICATION=sensitive` on AURA-AI and turn
off log retention at the provider. Alternatives: an always-on hosted GPU model (about $584 a
month), widening claude1's workloads, or a per-turn model override.

## Verification

- Backend: plan/execution tests, `test_plan_step_references.py`,
  `test_unservable_private_context.py`, `tests/unit`.
- Client: `flutter analyze`, full `flutter test`.
- Manual: see the PR's checklist.

## Out of scope

Changing which model may read private content; the generic plan quality of the first reply.
