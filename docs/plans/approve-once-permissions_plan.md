# Plan: approve once, then keep working (ADR-085)

Designs (workflow diagram, phone/web/desktop screens, EN and AR): the "AURA approve once: plan and designs" page
shared in the task. Built on `claude/approve-once-permissions` from `main` at `dd60054` (after #601).

## User decisions (do not re-ask) — 2026-12-21, "Build with your picks"

1. Chats may use approve once (amends ADR-077 section 2); the always-asks list stays.
2. New chats start in Ask first (`ask`).
3. The card offers Allow once, Allow for this chat, Always allow, Deny, Deny and explain.
4. After outside content is read, rules cover only workspace and AURA-record actions.
5. Push to the chat's own branch may be allowed by a rule; main is always refused (git_push already refuses it).
6. Auto mode and Always rules are Pro and Team; Free gets Ask, Approve the plan, Accept edits and 10 chat rules a chat.
7. Always rules expire after 90 days.
8. A run pauses after 100 actions or 30 minutes without asking.
9. Background commands: 3 per workspace, stopped after 30 minutes without a read.
10. A change on the person's computer started from a phone or the web asks each time.
11. Scheduled-run pre-approvals stay on their own routes and are listed on the Permissions page.
12. Team admin rules come later.

## Backend
- `domain/permissions.py` (rules, matcher, patterns, read-only commands), `tools/permissions.py` (decider, lock list,
  `remember_rule`), `ports|adapters/*permission_rules.py`, migration `0066` (`aura_permission_rules`,
  `aura_permission_settings`), `api/permissions.py`, `api/engineering_jobs.py`, `tools/background_commands.py`.
- Registry asks the decider before policy; policy takes `permitted`; engine runs approved plan steps with
  filled-in arguments in plan mode; kernel saves `remember` rules at claim, marks locked steps on plan cards,
  streams `tool_output` frames.
- Export and erasure cover both tables.

## Client
- Mode chip and sheet, card answers, plan card, running banner, Settings > Permissions, live command output with
  ANSI colours, Jobs panel in the desktop IDE, EN and AR strings.

## Rollout
Merge (deploy runs migration 0066), then update the apps. Older apps keep the one-call card.

## Manual test
1. Engineer chat, Ask first: ask it to run the tests. The card shows "Allow for this chat · npm test *". Pick it.
   Expected: the run continues, and the next `npm test` runs without a card.
2. Ask it to run a different command: it asks again.
3. Switch the chip to Accept edits: file edits in the workspace run without a card; a command still asks.
4. Approve the plan: the plan card lists steps with Runs/Asks; approve once and the steps run.
5. Ask it to email someone or open a PR: the card shows the lock note and only Allow once / Deny.
6. Settings > Permissions: the rule from step 1 is listed under This chat; revoke it; the next `npm test` asks.
7. Free account: Auto is greyed with "Pro and Team"; Always allow is not offered.
8. Desktop IDE: ask it to start the dev server in the background. The Jobs tab lists it with a live dot;
   View shows the output; Stop ends it.
9. Run a long command: output appears under the step while it runs.
10. Repeat 1, 5 and 6 in Arabic: layout right to left, commands left to right.
