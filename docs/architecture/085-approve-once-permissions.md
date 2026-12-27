# ADR-085: Approve once: permission modes and saved rules (amends ADR-006 and ADR-077)

Status: Accepted by the owner on 2026-12-21 ("Build with your picks", all 12 picks below).
Plan and designs: `docs/plans/approve-once-permissions_plan.md`.

## Context

Every call policy held asked once and was spent once (ADR-006: approval ids bound to the exact call). A
multi-step Engineer run asked again for each held call, and ADR-077 section 2 kept chats out of standing
approvals entirely. The owner asked for Claude Code style permissions: approve once, keep working.

## Decision

1. **Modes per chat** (`permission_mode` on `/chat`): `ask` (default, today), `plan` (the plan is held once in
   review mode; its steps run, including steps whose arguments are filled in from earlier output), `edits`
   (file edits run), `auto` (Pro and Team; everything but the always-asks list).
2. **Saved rules** (`aura_permission_rules`, migration 0066): allow, ask or deny for a kind (`command`, `edit`,
   `clone`, `push`) or one tool, with a pattern over the command, path, repository or branch. Scopes: once
   (today's approval id), chat (24 hours), always (per agent, 90 days, Pro and Team). Free: chat rules only,
   ten per chat. Order: deny, always-asks list, ask, read-only command, allow rule or approved plan step or
   mode, then today's rules unchanged.
   A command the server cannot read exactly as the shell would (variables, groups, substitutions, loops) always
   asks, in every mode; a deny rule is still checked against it first (2026-12-24).
3. **Rules come only from the person**: the `remember` field of an approval (server re-derives the call from
   the stored turn; the pattern must cover that call and pass `pattern_refusal`) or `/permissions/rules`.
   Nothing a tool returns or the model writes can create one.
4. **Always asks** (`tools/permissions.lock_reason`): private content leaving AURA, money, deletes outside
   the scratch workspace, sending outside AURA (email, messages, GitHub writes, PRs), deploys, a change on the
   person's computer started from a phone or the web, secrets (.env, keys). Operator rules that say confirm
   and a tool's own `confirm_when` still apply after a rule.
5. **Outside content narrows rules**: on a tainted run, rules and modes cover only workspace-local work and
   AURA's own records.
6. **Run limit**: 100 actions or 30 minutes permitted without asking, then the next call asks.
7. Unattended runs are untouched: ADR-077 pre-approvals keep that path; `/permissions` lists them.

## Consequences

ADR-077 section 2 ("interactive turns are untouched") no longer holds for chats. Hard refusals (deny lists,
grants, capabilities, sensitivity ceilings, the daemon's own denylist and folder checks) are unchanged.
