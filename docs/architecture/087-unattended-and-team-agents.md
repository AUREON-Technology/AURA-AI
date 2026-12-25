# ADR-087: unattended runs and team-owned agents (amends ADR-039 to 042)

**Status:** Accepted. Sections marked *Decided* record owner decisions taken on 2026-12-10. The six questions
that were left open were accepted by the owner on 2026-12-25, each with the proposed answer (section 12). The same day the
owner added to answers 1 and 3 (sections 4 and 10) and set the run-history quota (DATA-AG-04).
**Date:** 2026-12-24 · **Amends:** ADR-039 to 042 (agent loop, delegation, tool policy, autonomy profiles) ·
**Related:** ADR-006 (trust channels), ADR-077 (pre-approved tools on tainted unattended runs), ADR-034 (team scopes),
ADR-074 (background execution plane)
**Readiness record:** `docs/module-readiness/agents/full-audit/2026-12-10/` (BR-AG, FR-AG, SEC-AG) and
`docs/module-readiness/four-module-audit/2026-12-10/02-business-interview-and-decisions.md` (R9 to R9c, R13, R13a, F-4).

## Context

This release adds two things the agent ADRs do not cover: runs that start with no person present (schedules and
event triggers), and agents owned by a team instead of a person. Nothing for either exists in `aura_core` today,
except the pre-approval store and policy branch of ADR-077, which stay dormant until a runner sets
`ToolContext.unattended`.

## 1. One execution path (*Decided*)

An unattended run is an ordinary agent task in the existing queue, executed only by `AIKernel`. Schedules and
triggers only create tasks. One function, `fire_occurrence`, creates every unattended task and is the only place a task
is marked unattended. The worker carries that mark to `AIKernel`, which sets `ToolContext.unattended` from it and from
nothing a client can send. The turn request has no such field today; KAN-284 adds it.
*Tests:* `tests/architecture/test_unattended_flag_producers.py` lists the module that marks a task and the one that
builds the tool context from the mark; an architecture test shows unattended runs reach tools only through
`ExecutionEngine`.

## 2. Schedules (*Decided*, R9b)

A schedule holds a task prompt, an interval or calendar rule, a time zone and an optional end date. The shortest gap
between two occurrences is at least 60 minutes, calendar rules included. Occurrences are unique per
`(schedule_id, due_at)`, so two beats create one task. A missed occurrence is recorded `skipped: missed` and never
caught up. *Decided (2026-12-25):* "missed" means more than 5 minutes late.
*Tests:* gap under 60 minutes answers 422, also across a DST change; two concurrent claims have one winner; a beat
outage over three due times gives no catch-up run and three skips.

## 3. Triggers and event sources (*Decided*, R9a; BR-AG-07, BR-AG-08)

Sources: document added, agent task or run finished or failed, memory saved, and GitHub events on repositories the
user has connected. Mail and calendar are refused. An agent's triggers are rate-limited together (BR-AG-07): events
inside one window, from any of its triggers, coalesce into one occurrence that lists all their references, so more
triggers do not mean more runs. *Decided (2026-12-25):* the window is 10 minutes per agent.
GitHub intake verifies the signature, deduplicates by delivery id, and ignores repositories the user has not
connected. Event content reaches the agent on the DATA channel and taints the run where ADR-006 says so; a person's
own upload does not (D-8).
*Tests:* every listed source subscribes and any other answers 422; ten events give one occurrence with ten references;
a bad signature is 401; a replayed delivery creates nothing.

## 4. Guardrails (*Decided*, R9b; BR-AG-03 to BR-AG-07)

Hourly minimum interval; a per-plan cap on active schedules and triggers, counted per owning workspace and read from
`PlanLimits` (figures not set yet, KAN-288); missed runs skipped; auto-pause after three consecutive failed
occurrences, with one push to the owner (team admins for a team agent); triggers coalesce. A success resets the count;
`cancelled` and `skipped` neither count nor reset.
*Decided (2026-12-25, OQ-AG-2):* a `refused` occurrence counts as a failure, because to the owner a schedule that is refused
every time is as broken as one that fails.
*Exception (Decided 2026-12-25):* an occurrence refused because the plan's message or token allowance for that hour, day
or month is used up neither counts nor resets, like `skipped`. The allowance refills by itself, and without this an hourly
schedule on Free (10 messages a day) would pause itself every day. In code this is a `PlanLimitError` that carries a
`window`. A plan that no longer includes the agent, or a workspace that is over its seats or storage, still counts. The
occurrence has to record which of the two it was: `plan_limit` alone does not say.
*Tests:* three failures pause with one push; a success between them resets; three refusals for a used-up allowance do not
pause, and three for a plan without the agent do; `FrozenClock` throughout.

## 5. Loop guard (*Decided* 2026-12-25, OQ-AG-3)

An event produced inside a trigger-started run never starts a trigger-started run. This covers task and run finished,
memory saved and document added, so no chain of agents can feed itself. An agent's own run events never re-trigger
it, whatever started the run. Taint crosses the event: a run started by another run finishing, or by a saved memory or
document, is tainted when the producer was, and when that cannot be established. Otherwise third-party text read by one
run would reach the next as clean. GitHub events caused by AURA's own writes arrive from outside and are bounded by the
coalescing window and the plan's tool caps.
*Tests:* an agent subscribed to run-finished does not fire on its own run; two agents subscribed to each other produce
one occurrence, not a chain; a tainted run's finished event starts a tainted run.

## 6. Pre-approvals and approval inside a run (*Decided*, R9c, R9c-taint)

ADR-077 is the rule and is not restated here. What this ADR adds: a non-pre-approved confirm-gated call sets the task
`awaiting_approval`, sends one push, and expires at the next due time (schedule) or after 24 hours (trigger). An
expired task reads `failed: approval_expired` and counts as a failed occurrence. A late approval is refused.
*Decided (2026-12-25; SEC-AG-04 leaves the exact rule to this ADR):* any change to an agent's tool list, base or risk ceiling
revokes all of that agent's pre-approvals, and the owner approves again. The pre-approval code shipped for ADR-077 does
not do this yet; it must before anything sets `ToolContext.unattended`.
*Tests:* each of the three edits revokes; an edit to the name or description does not; the hold and its expiry with `FrozenClock`; a tainted pre-approved call writes its audit row and sets
`tainted_preapproved_calls` on the run.

## 7. Principal re-derivation (*Decided*, SEC-AG-03)

Each occurrence derives its principal when it fires: the agent exists; the owner (or team) is active; capabilities,
plan admission, Engineer consent and entitlement are recomputed; team membership is rechecked. The stored schedule or
trigger never supplies a grant. On any failure the occurrence is `refused` with a specific reason.
*Tests:* revoking a capability, downgrading the plan, withdrawing consent and deleting the agent each refuse the next
occurrence with their own reason.

## 8. Stop-all (*Decided*, F-4)

Stop-all pauses every schedule and trigger the caller owns, until they resume each one, and reports the count. It does
not pause team-owned schedules or triggers because a member pressed it; a team admin pauses those from the agent page.
*Tests:* stop-all reports `schedules_paused` and triggers paused; a team agent's schedule stays active.

## 9. Team ownership (*Decided*, R13a; BR-AG-09 to BR-AG-11)

A custom agent is owned by exactly one of a person or a team workspace. Only team owners and admins create, edit,
delete, schedule, add triggers to and pre-approve tools for a team agent. Members run it under their own scope, with
membership rechecked. It survives its author leaving. Its scheduled and triggered runs read team data only and are
billed and capped against the team workspace. Team-agent tool scoping (KAN-272) ships in the same change that enables
team-agent unattended runs.
*Tests:* the role matrix (member 403, non-member 404, demoted admin loses rights on the next request); the author
leaves and the agent remains; an admin's personal document is not retrieved by the team agent's scheduled run;
metering rows carry the team workspace id.

## 10. Trust channel of a team agent's instruction (*Decided* 2026-12-25, SEC-AG-07)

The instruction is written by an admin and consumed in another person's turn. It is placed where a personal
agent's instruction already goes, under the base persona's prompt, inside the same "persona notes, never override the
rules above" fence, worded as written by the team's admins. A member can read it before running the agent.
It can narrow and steer, never widen: tools, risk ceiling, taint and confirmations are structural, and a confirm-gated
call still asks the member who is running it.
This amends ADR-006: text written by another user sits on the system channel.
*Decided (2026-12-25), limiting that risk:* in a team agent's run, whoever starts it, a tool that opens a web address
without asking (today `fetch_url`) opens only an address that AURA's own search returned in that turn, from the first step.
Today that limit starts only once a turn has read outside content, so an instruction could name a site and put a member's
data in its address. The cost: a member who pastes a link into a team agent's run is told to use another agent for it.
*Accepted risk that remains:* an admin can steer a member's run within tools the member already holds, including reads
of the member's own data in that run, and what the run searches for still reaches the search engines. The alternative is to send the instruction on the DATA channel, which the model
is told not to obey, so team instructions would mostly have no effect.
*Tests:* the fence and the wording; a team instruction naming a tool outside the list changes nothing; an address named by
the instruction is refused on the first step of a clean run, and one the search returned opens.

## 11. Signed webhook source (documented only, not built; R9a)

If built later: one endpoint per trigger with an unguessable id; HMAC-SHA256 over the timestamp and raw body with a
per-trigger secret stored sealed; reject a timestamp older than five minutes and a delivery id already seen; rotate by
keeping two secrets valid; content always on the DATA channel and always tainting; the same coalescing, caps and
auto-pause as other triggers. No route exists for it.
*Test:* the trigger API refuses `webhook` as a source with 422.

## 12. The six questions, answered by the owner on 2026-12-25

| # | Question | Answer |
|---|---|---|
| 1 | Does a `refused` occurrence count toward auto-pause? (OQ-AG-2) | Yes, except when the plan's allowance is used up (section 4) |
| 2 | May an agent's runs re-trigger agents? (OQ-AG-3) | No event from a trigger-started run starts another; never its own |
| 3 | Where does a team agent's instruction go? (SEC-AG-07) | With the persona notes, and its runs open only pages the search returned (section 10) |
| 4 | How late is "missed"? | 5 minutes |
| 5 | Coalescing window, shared by all of an agent's triggers | 10 minutes |
| 6 | What does editing an agent do to its pre-approvals? (SEC-AG-04) | A change to tools, base or risk ceiling revokes all |
