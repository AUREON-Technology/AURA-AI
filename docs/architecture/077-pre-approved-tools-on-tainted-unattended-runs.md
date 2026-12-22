# ADR-077: pre-approved tools may run on tainted unattended runs (amends ADR-006 section 4)

**Status:** **Accepted by the owner on 2026-12-17** (said in the build session; the owner answered "Accept, keep list"). The
decision itself (R9c-taint) was taken on 2026-12-10, and the owner's acceptance covers this text including the section 5 list
of tools that cannot be pre-approved on a tainted run, which is kept as proposed. SEC-TL-07 is therefore satisfied for the
branch of sections 1 to 4; section "As built so far" says what exists.
**Date:** 2026-12-13 · **Amends:** ADR-006 section 4 · **Related:** ADR-039 to 042 (agent loop, delegation, tool
policy, autonomy profiles), ADR-041, ADR-034 (team scopes), ADR-074 (background execution plane)
**Readiness record:** `docs/module-readiness/tools/full-audit/2026-12-10/` (TL-011, SEC-TL-06, SEC-TL-07, WP-TL-02,
WP-TL-03) and `docs/module-readiness/four-module-audit/2026-12-10/02-business-interview-and-decisions.md` (R9, R9b,
R9c, R9c-taint).
**Numbering:** written as 076, renumbered to 077 on 2026-12-13 because ADR-076 (prompt-to-skill matching) reached main first. 073 and 074 are each already used twice (TL-014); this ADR does not add to that.

## Context

ADR-006 section 4 says a **tainted** turn cannot run a `side_effecting` tool without a person confirming that exact
call (`tools/policy.py`, `side_effect_in_tainted_context`). A turn is tainted when its context held a quarantined
passage, and, since the 2026-12-10 amendment (D-8, TL-004), when it read any passage whose source is not the person's
own (Drive, web and every other third-party source). That rule is the reason a poisoned document cannot silently
write, delete or send.

The owner has put **unattended runs in this release** (R9): recurring schedules and event-triggered runs of a user's
agent, with the guardrails in R9b (hourly minimum interval, a per-plan cap, missed runs skipped, auto-pause after
three consecutive failures, a per-agent trigger rate). An unattended run has no person present to confirm anything.
Two things follow:

* With ADR-006 unchanged, an unattended run that read any third-party content (and D-8 made that common) can take
  **no** side-effecting step. A scheduled agent that reads a Drive folder and then files a task is exactly the
  intended use, and it would pause on every run.
* R9c answered the approval question for unattended runs generally: the owner pre-approves **specific tools per
  agent at setup**; any other step that needs approval pauses, pushes a notification, and expires.
  R9c-taint then answered the hard case: **a pre-approval is honoured even when the run is tainted.** The owner
  recorded this as an explicit exception to ADR-006, an accepted risk, and asked for its own ADR.

Nothing for this exists in `aura_core` today (no pre-approval type, store, policy branch or audit field), and no unattended
run exists yet. This ADR is therefore written first, so the code that follows implements a recorded decision rather
than contradicting ADR-006 without one.

## Decision

### 1. The exception, stated narrowly

On an **unattended run**, a **side-effecting tool that the agent's owner pre-approved by name for that agent** runs
**without a live confirmation, even when the run is tainted**. Nothing else about ADR-006 changes.

It applies only when **all** of these hold at the moment of the call:

1. The run is unattended: started by a schedule or a trigger. This is a fact set by the runner on the tool context
   (never a request field, header or model output), so no client and no document can claim it.
2. A pre-approval record exists for **this agent** and **this exact tool name**, and has not been revoked or expired.
3. It was created by the agent's owner, or for a team-owned agent by a team admin (R13a, SEC-TL-08). Nobody else can
   create or change one.
4. The run's owner (for a team agent, the acting membership) still holds every capability and persona grant the tool
   needs, and the membership is still in force. Pre-approval does not grant a capability; it only replaces a
   confirmation.
5. Every other check in the policy still passes (section 3).

If any condition fails, today's behaviour applies unchanged: the call is **held**.

### 2. What is not changed

* **Interactive turns are untouched.** A tainted side effect on an interactive turn still needs the person's
  confirmation, bound to the exact call (ADR-006 section 4, `execution/confirmations.py`). The branch requires the
  unattended flag, and a test must show a pre-approved tool on a tainted *interactive* turn is still held.
* **Taint is not cleared.** The run stays tainted; later steps that are not pre-approved are still held.
* **Detection and guards are unchanged.** Quarantine, the guard pipeline and the provenance rule keep operating. This
  ADR changes what a tainted run may *do*, not what counts as tainted.
* **One execution path.** Unattended runs reach tools only through `AIKernel` and `ToolRegistry.execute` with
  `ToolPolicy.evaluate`, exactly like interactive turns (FR-TL-04). There is no second path.

### 3. Checks that still apply to a pre-approved call

A pre-approval replaces the confirmation and nothing before it. Still enforced, in the policy's existing order:

* declarative tool-policy rules (`AURA_TOOL_POLICY_FILE`): a rule that denies still denies; a rule that
  requires confirmation **holds the call even though it is pre-approved**, because it was written by the operator
  for a reason the owner's setup choice must not override;
* the persona grant, the agent's sensitivity ceiling and `required_capability` (including `ops_read` and
  `engineer_agent`);
* the team-scope private-data denial (ADR-034 section 5);
* the autonomy profile: `strict` still denies `network`-tagged tools;
* argument validation, per-turn caps, per-user concurrency and daily caps, the R9b rate limits and auto-pause;
* the stop-all kill switch (D-5, F-4): stopped runs do not run.

### 4. Guardrails (the minimum the owner asked for, plus what makes them checkable)

1. **Named tools per agent only.** A pre-approval is a (agent, tool name) pair. No wildcards, no groups, no "all
   side-effecting tools", no inheritance from a persona or a team. Approving tool X does not admit tool Y, or X on
   another agent.
2. **An audit row for every pre-approved call on a tainted run** (DATA-TL-01): pre-approval id, agent id, run id,
   tool, the taint source(s), the approver, and the arguments digest the registry already records. Rows for untainted
   unattended pre-approved calls use the same fields with `tainted=false`.
3. **A flag in the run summary** (UX-TL-04): the owner is told, per run, which tainted pre-approved calls ran and on
   what taint, so a poisoned run is visible after the fact.
4. **Revocable at any time**, effective for the next call. Revoking is owner-only (team admin for team agents), and a
   revoked pre-approval is kept as a row (revoked-at), not deleted, so the audit trail stays readable.
5. **Anything not pre-approved is held, then paused, pushed and expired** (R9c, FR-TL-03): the run pauses, the owner
   is notified, and the held call expires before the next occurrence of the schedule (24 hours for triggers). An
   expired call never runs, and a late approval of it is refused.
6. **Stored through Alembic, owner-scoped** (DATA-TL-02), surviving restarts and shared by gateway and worker
   processes.

### 5. What stays forbidden

**Decided 2026-12-17: the proposed list below is kept** (the owner's answer to the question this section raised).

**Decided by the owner's wording (R9c-taint):** only what is listed in sections 1 to 4 is allowed; a pre-approval
never creates a capability, never overrides a declarative rule, and never applies to a tool the agent's persona does
not hold.

**Proposed, not yet decided by the owner (narrows R9c-taint; needs a yes or no):** some tools should not be
pre-approvable on a **tainted** run at all, because a pre-approval bounds *which* tool runs, not *what it is asked to
do* (see Consequences). The recommendation is that setup refuses to offer a pre-approval, and the policy refuses to
honour a stored one, for:

* record **deletes** (`delete_*` tools) and other irreversible removals;
* any tool whose declared sensitivity is `CONFIDENTIAL` or above and is side-effecting (the repository's own
  "always confirm" idiom in `ToolSpec`);
* tools that act on the person's own computer through a paired desktop (`host_routed`), which keep their per-call,
  on-device approval (D-10b, D-10c);
* the Engineer's repository and deploy tools (`git_push`, `github_*` writes, `deploy_release`, `rollback_release`).

If the owner declines, the code still implements sections 1 to 4, and these tools become pre-approvable on tainted
runs on the owner's own accepted risk. **Nobody should treat the list above as decided until this section is edited
to say so.**

### 6. Obligations on the code that implements this (WP-TL-03)

* The policy branch sits before the tainted-side-effect rule and is written so the default for every missing field is
  *held*. A negative test is required for each of the five conditions in section 1, plus: revoked, expired, another
  agent, another tool, interactive-but-tainted, lost capability, ended membership, a rule that says confirm.
* An architecture test shows unattended runs reach tools only through `ExecutionEngine`.
* A real-Postgres test of the pre-approval store; the migration round trip must pass (CLAUDE.md).
* The code cites this ADR by number where it honours a pre-approval, and the ADR-006 file links here.

## Alternatives rejected

| Alternative | Why rejected |
|---|---|
| Pre-approve nothing; hold every tainted side effect | Makes unattended runs useless whenever they read third-party content, which D-8 made the normal case. It contradicts R9 (unattended runs ship) |
| Take unattended runs out of this release | Possible, and an owner decision, but it reverses R9. It would downgrade TL-011; it was not chosen |
| The `autonomous` review profile (ADR-041) | It deliberately never skips a taint, and per-user rather than per-agent and per-tool; it cannot express "this agent may file tasks" |
| A blanket "this agent is trusted" switch | Pre-approves tools nobody named. Defeats the point of naming them |
| Ignore taint for unattended runs entirely | Removes the one control that stops a poisoned document steering a write, for the runs where nobody is watching |
| Re-ask a person for each tainted call, pausing every time | This is R9c's fallback for everything *not* pre-approved. As the only path it is the first alternative again |

## Consequences

**Accepted risk (owner: product owner).** A third-party document that carries instructions the guards do not catch can
now steer a pre-approved tool on an unattended, tainted run without anyone confirming it. A pre-approval bounds the
tool, **not its arguments or its target**: a pre-approved `create_task` can be told what to write. The controls above
shrink this (named tools, declarative rules, caps, the audit row, the run-summary flag, revocation, auto-pause) and do
not remove it. The practical advice at setup is to pre-approve only tools whose worst misuse is cheap to undo.

**Positive.** Scheduled and triggered agents can act on what they read, which is the point of R9, and every such act
on a tainted run is visible to the owner afterwards.

**Negative.** A new table, a new policy branch in the code path the taint rule protects (the highest-risk change in
WP-TL-03), setup and run-summary UI work, and a held-call expiry flow. A bug in the branch could admit an unlisted tool
or apply to interactive turns; the negative tests above are the mitigation.

**Review trigger.** Revisit this ADR if the guards' measured miss rate rises, if an incident involves a pre-approved
call on a tainted run, or if the owner wants a tool added to the section 5 list.

## As built so far (2026-12-17)

Accepted the same day; ownership: WP-TL-03 owns pre-approvals (WP-AG-09 is folded in).

**Built and tested** (`test_tool_preapprovals_policy.py`, `_scope.py`, `_routes.py`, `_domain.py`, the store cases on a real Postgres, and an
end-to-end audit test on a real Postgres):

- the record and the section 5 rule as code (`preapproval_refusal`), the store (migration 0060), owner-only routes, erasure and export;
- `ToolContext.unattended`, a constructor argument only a runner can pass (a request has no such field; a truthy string is not `True`;
  a delegated child starts held), and `ToolContext.taint_sources`, recorded where a tool or a guard taints the run;
- the branch: `ToolRegistry` asks the store **live** (so a revoke is effective on the next call) only for a call that is
  unattended, tainted and side-effecting; the rule is re-checked at call time (a stored delete is never honoured); a team run, a run
  with no agent, a missing store and a failed lookup all hold. `ToolPolicy` then lifts **only** the tainted-side-effect hold, and
  re-checks `unattended` itself. Capabilities, persona grants, declarative rules, the `strict` profile, a tool's own confirmation and the
  confidential rule all still apply (each has a test);
- the extra audit row `tool.<name>.preapproved` (pre-approval id, agent, run id, `tainted`, taint source, approver; never the arguments).

**Dormant in production, on purpose.** Nothing passes `unattended=True` yet, because the runner that would (WP-AG-07/08) does not exist. Until it does,
no real call is ever honoured, and the interactive-turn guarantee is pinned by test.

**Not built:** the runner and its pause/push/expire flow for what is not pre-approved (FR-TL-03), the run-summary flag (UX-TL-04), the
architecture test that unattended runs reach tools only through `ExecutionEngine` (FR-TL-04; vacuous without a runner), team-admin
approvals and team-scoped runs (R13a, WP-TL-09), and the agent-setup screen. A child run delegated from an unattended run is held
(it does not inherit the flag), which is the safe default and may need revisiting when the runner delegates.

Section 5 is enforced as written: no deletes, nothing declared to always ask, no Engineer tools. To widen it, edit
`preapproval_refusal` and the pinned set in `tests/unit/test_tool_preapprovals_domain.py`.

**Update 2026-12-22 (WP-TL-03, FR-TL-04).** `tests/architecture/test_unattended_flag_producers.py` pins who may pass
`unattended=`: a list of modules, empty today, that the runner for schedules and triggers must add itself to in the
same change. A new producer anywhere else fails it. What exists on `main` and what does not: the task queue
(`tasks/runner.py`) runs one-off background tasks and can hold a call as `AWAITING_APPROVAL` with a push, but it is
not a recurring schedule or trigger run (condition 1 of section 1), so it deliberately does not pass the flag, and
`TurnRequest` has no such field (pinned by `test_tool_preapprovals_scope.py`). Still not built, and blocked on the
schedule/trigger runner (KAN-284): the flag's real producer, expiry of held calls (before the next occurrence, 24 h
for triggers; a late approval refused), and the run-summary flag (UX-TL-04).

**Owner decision, 2026-12-22:** the one-off task queue is not an unattended run and does not get the flag. It waits for the real
runner for schedules and triggers (KAN-284). Until then the pre-approval branch stays dormant in production.

