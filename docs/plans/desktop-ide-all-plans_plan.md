# Plan: the desktop IDE for every user and every plan

## Goal
Every AURA customer, on any plan, can sign in to the desktop IDE, pair `aura_hostd` and use the
Engineer there. Until now only Pro and Team could; Free was refused with "The desktop Engineer
needs a Pro or Team plan".

## User decisions (do not re-ask)
- 2026-12-15: "Allow the desktop IDE for all users, and all plans" (owner, aureon channel).

## What limited the desktop IDE
1. **The plan's `engineer` flag.** `PlanService.engineer_entitled` (any of the person's
   workspaces whose plan has `engineer` and is not over its limits) gates desktop sign-in
   (`api/v2/auth.py` `_desktop_gate`), pairing approval, `/refresh` of a desktop session, the
   daemon socket (`aura_core/api/host_agent.py` `_host_check`), GitHub connect
   (`require_engineer`) and Engineer turns (`aura_core/api/v3.py` `admit_turn`,
   `engineer_granted`). The built-in Free plan had `engineer: false`.
2. **`AURA_ENGINEER_FOR_CUSTOMERS`** (Railway env, default off). Without it no customer of any
   plan reaches the desktop IDE; only operators do.
3. **Workspace over its seats or storage** (read-only, D-BILL-5/6): no pairing.
4. **Role rules for operators** (`may_host`, `AURA_ENGINEER_AGENT_ROLES`, console role on
   desktop sessions).

## Change
- `aura_core/domain/plans.py`: the built-in Free plan now has `engineer: true`. Pro and Team
  already had it. No code compares a plan's name, so every gate above follows.
- Kept on purpose (safety, not plan upsell): the `AURA_ENGINEER_FOR_CUSTOMERS` switch and its
  startup refusals (MCP, shared GitHub token, operator telemetry, exec tools...), the consumer
  desktop session cap at `User`, the read-only rule for an over-limit workspace, sign-in and
  pairing rate limits, the 10-desktop cap, Engineer consent, and the separate customer cloud
  sandbox gate (`AURA_SANDBOX_CUSTOMERS_ENABLED`).
- The plan-required refusal code stays: it still applies to any plan that
  `AURA_PLAN_CATALOGUE` sets to `"engineer": false`.
- Tests that used Free as "a plan without the Engineer" now install such a plan explicitly
  (`tests/conftest.py` `no_engineer_free`).
- No migration, no billing change. Free keeps its 50 messages and 200,000 tokens a month, so a
  Free user's Engineer turns (which go to Claude) are bounded by those.

## Rollout
- Merge (owner) -> Railway deploys AURA-AI.
- `AURA_ENGINEER_FOR_CUSTOMERS=true` must be set on AURA-AI (see
  `docs/deployment/desktop-engineer-customers.md`, "Before turning it on").
- If `AURA_PLAN_CATALOGUE` is set on AURA-AI, set `"engineer": true` on every plan in it.
- The website's plans page and the app's plan page read the catalogue from the API, so they show
  "Engineer agent included" for Free without a client release.

## Verification
- `pytest` on the plan, desktop sign-in, pairing, refresh and cloud-gate suites.
- Manual: a new Free account signs in to the desktop IDE, pairs `aura_hostd`, and runs an
  Engineer turn on a granted folder.
