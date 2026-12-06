# Cloud Sessions: executive summary

**Mode:** DISCOVER (no application code changed) · **Date:** 2026-12-06 · **Branch/commit:** `anas/compassionate-clarke-496tja` at `80478825` (clean tree) · **Nothing was run:** no test suite, no Flutter, no live call. Every finding below is from reading code, migrations, settings, specs and status docs, plus two read-only subagent surveys whose key claims were re-checked by hand (see 01).

## Scope

"Cloud sessions" = phase 5 of `docs/superpowers/specs/2026-12-04-aura-engineer-phone-redesign-design.md`: from the Engineer tab a person starts an Engineer session bound to a GitHub repository; the turn runs in a server-side persistent workspace, keeps going when the phone locks, and its changed files, diffs and undo are read from that workspace. Layers: `aura_client/` (Flutter, phone + web), `aura_backend/` (FastAPI), `aura_sandbox_broker/` (Node service for Railway Sandboxes). Out of scope: desktop IDE sessions, builds, Copilot, the web console.

## Decisions taken in this run (user-confirmed, 2026-12-06)

| ID | Decision |
|---|---|
| D1 | Target is phone spec phase 5 **including its prerequisites** (server-run turns, session records). |
| D2 | Cloud sessions are open to **Pro/Team customers as well as staff**. This **supersedes spec P6** (operator-only); the spec must be amended. It agrees with the earlier approved Railway plan, decision 1. |
| D3 | While an approval waits (up to 24 h), the workspace is **checkpointed and the sandbox released**; on Approve it is restored and the exact approved call runs. |
| D4 | Session records are **encrypted at rest, kept 30 days after last activity**, deleted with the chat and on account erasure. |
| D5, D6 | ADR-072's recommendations approved and its remaining open items decided on the author's recommendation; **ADR-072 Accepted**. The verdict below is unchanged: the design is settled, nothing is built. |

## Result

**NO-SHIP, and it is not close.** The feature does not exist yet. The client shows the choice greyed out with a test pinning that; no server code binds a session to a repository; and the layer it depends on (server-run turns) is unbuilt. Provisional counts: 5 P0, 8 P1, 5 P2 (04).

The five P0 items:
1. **Turns die with their device** (`api/v3.py:158-188`): the premise of the feature (work continues with the phone locked) does not hold.
2. **No cloud session record or repo binding**; "one open session per repository" cannot be enforced.
3. **No safe per-caller gate for customers on the sandbox**: startup refuses `AURA_ENGINEER_FOR_CUSTOMERS` together with the sandbox, and there is no per-request check to replace it with (D2 makes this a tenant-isolation question).
4. **The only runner that can work on Railway is not cleared to switch on**: the plan says not to set `AURA_SANDBOX_PROVIDER=railway` before its "PR 3" (limits, metering, consent, erasure, routing), and none of that is in the code. No deployed broker or live report was found.
5. **No Engineer-capable model slot on live Railway** (status doc, COMP-001): even a perfect build would produce no output.

## What is already usable

Per-repo workspace manager with lifecycle, TTL and quotas; Docker runner (VPS only); a Railway-broker runner and checkpoint store built against a stand-in broker; host-side git with the token kept out of the sandbox; a lazy clone inside the git tools; GitHub connect flow and repo list on the client; the Cloud workspaces admin page; push alerts and quiet hours (phase 6, built on the client).

## Owner-only steps (cannot be done by code)

Railway Pro plan and sandbox project/token; deploy the broker (private network, no public domain); register the GitHub App and set `AURA_GITHUB_OAUTH_*`; approve the consent-notice wording; provide an Engineer model slot on Railway; decide whether production gets a Celery worker/beat (or another reaper). See 05.

## Evidence rule

Per `CLAUDE.md`, "built" is not "proven". Nothing here may be called done without the committed live report named in 05 (WP-12).

Reports: `01-as-is-system-map.md`, `02-business-interview-and-decisions.md`, `03-requirements-and-acceptance-criteria.md`, `04-gap-and-risk-register.md`, `05-implementation-plan.md`, `06-requirement-traceability-and-test-matrix.md`. No `07` (no verification was performed).
