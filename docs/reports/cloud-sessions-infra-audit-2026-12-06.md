# Cloud sessions: infrastructure audit and owner-step proposals (WP-00)

**Date:** 2026-12-06 · **Scope:** ADR-072 owner steps, Railway and GitHub side · **Mutations made:** one, approved by the owner on 2026-12-06: the broker service was created and deployed (see "Addendum") · **Status:** audit and proposals only. Nothing here proves the feature works.

**Method.** Railway: the `railway` CLI (v5.77.2, installed with `npm i -g @railway/cli`) has no token in this environment, so every Railway fact below comes from **read-only GraphQL queries** to `backboard.railway.com`, which the environment's proxy authenticates. No mutation was sent. Variable **names** were listed; values were not printed or stored. Six non-secret flag and model-slot values were read and are quoted where they matter (flags, role list, model id, slot kind). GitHub: `gh api` (REST) against `aureon-technology/aura-ai`. Public health URLs were fetched with `curl`.

Labels: **FOUND**, **NOT FOUND**, **COULD NOT CHECK** (with why).

## Phase A: inventory

### Railway

| # | Item | Result | Evidence |
|---|---|---|---|
| R1 | Projects | **FOUND** 3 | `intuitive-adaptation` (AURA production), `aura-sandboxes` (created 2026-11-25), `tender-commitment` (services `flame-*`, `Nasa`, Redis; unrelated to AURA by name, not investigated) |
| R2 | Environments | **FOUND** | each project has one, `production`. Sandbox project environment id `ecb2b832-09ee-4a60-b529-ddd73b4db9a0` (an id, not a secret; it is the value of `AURA_SANDBOX_ENVIRONMENT_ID`) |
| R3 | Production services (`intuitive-adaptation`) | **FOUND** 6 | `AURA-AI` (gateway, repo root `aura_backend`, domain `api.aureon-ai.tech`), `AURA-Web` (`web.aureon-ai.tech`), `AURA-Admin` (`console.aureon-ai.tech`; latest deploy `WAITING`), `Postgres`, `Redis` (`redis:8.2`), `aura-backup` (cron `17 3 * * *`) |
| R4 | Sandbox project exists, holds only sandboxes | **FOUND**, empty | project `aura-sandboxes` has **0 services** and **0 project tokens**. Sandboxes are not services, and this API does not list them, so "no sandboxes exist" is **COULD NOT CHECK** (the broker's `GET /v1/sandboxes` is the check; it is not deployed) |
| R5 | Sandbox broker service deployed | **NOT FOUND** | no `aura-sandbox-broker` (or similar) service in any project. Matches `aura_sandbox_broker/README.md` "Deploy (not done yet)" |
| R6 | Broker networking and variable names | **NOT FOUND** | nothing to inspect; there is no public domain to check and no private service |
| R7 | Gateway `AURA_SANDBOX_*` variable names | **NOT FOUND** | none of `AURA_SANDBOX_ENABLED`, `_PROVIDER`, `_BROKER_URL`, `_BROKER_TOKEN`, `_CUSTOMERS_ENABLED` is set on `AURA-AI`. Safe state: the flags are off |
| R8 | Engineer-capable model slot (COMP-001 / G-05) | **FOUND**, contradicts the register | slot `claude1`: `KIND=claude`, `MODEL=claude-opus-5-5`, `WORKLOADS=engineer`, `POOLS=coder`, `SUPPORTS_TOOLS=true`, `MAX_DATA_CLASSIFICATION=sensitive`, `API_KEY` set; `AURA_ALLOW_CLAUDE_INFERENCE=true`; `AURA_LLM_PROVIDERS=hosted1,hfspace,claude1, hosted3,hosted2`. Live `GET /health/ready` (2026-12-06) shows `claude1` `healthy: true` (196 ms). So G-05 ("no Claude slot configured") is out of date; an Engineer turn is no longer blocked by the missing slot. Whether a real Engineer turn runs on it is **not** checked here. One cosmetic point: the provider list has a space (`claude1, hosted3`); the code evidently tolerates it since `claude1` is healthy |
| R9 | Celery worker, beat or other scheduler | **NOT FOUND** | the only scheduled service is `aura-backup` (a backup cron, not AURA's jobs). No worker, no beat. Confirms `docs/deployment/control-plane.md` §2 note (2026-12-03). The reaper task exists in code (`tasks.py:487`, `reap_agent_workspaces_task`, queue `realtime`) but nothing runs it |
| R10 | Pre-deploy command (gateway) | **FOUND** | `["sh /app/scripts/railway-predeploy.sh"]`, health check `/health/live`, root dir `aura_backend`. Matches CLAUDE.md |
| R11 | Plan tier | **FOUND**: **Hobby**, not Pro | workspace "Anas 200's Projects", plan `HOBBY`, subscription `active`, included usage `$0` |
| R12 | Existing project tokens in production project | **FOUND** 3 (names only) | `Claude Control Token` (2026-12-05), `Console Control Token` (2026-11-21), `RAILWAY_WEB_TOKEN` (2026-11-30). None is for the sandbox project |
| R13 | Live release | **FOUND** | `/health/version`: git sha `e68bafd5c678`, schema `0045`, `healthy: true`. Main is at `7dffc53` (docs only); the gateway deploy for it was `WAITING` when queried |
| R14 | `AURA_ENGINEER_FOR_CUSTOMERS` on the gateway | **FOUND** `true` | with no `AURA_SANDBOX_ENABLED`, consistent with the current startup rule (customers allowed, no server sandbox). ADR-072 changes only the sandbox clause of that rule; do not set the sandbox flag until the code does |
| R15 | GitHub connect variable names on the gateway | **NOT FOUND** | no `AURA_GITHUB_*` name at all (so `AURA_GITHUB_OAUTH_ENABLED`, `_CLIENT_ID`, `_CALLBACK_URL`, `_CLIENT_SECRET` are all unset). `AURA_SECRETS_ENCRYPTION_KEY` and `AURA_REDIS_URL` are set (both needed by the connect flow) |

### GitHub (`aureon-technology/aura-ai`)

| # | Item | Result | Evidence |
|---|---|---|---|
| G1 | Branch protection on `main` | **FOUND** | classic protection: required checks `assurance-gate`, `actionlint`, `secret-scan`, `tracked-artifacts` (not strict); force pushes and deletions blocked; `enforce_admins: false`; no required signatures. Ruleset `Main-protection` (active): deletion, non-fast-forward, update, creation, and **pull request required** with 0 approving reviews; bypass for organization admins and repository role 5 (admin) "always". CLAUDE.md still says `main` is unprotected; that is out of date. A merge to `main` still deploys on Railway's own auto-deploy, and an admin can bypass |
| G2 | Latest checks on `main` | **FOUND** | `preflight`, `secret-scan`, `actionlint`, `tracked-artifacts`, `Evaluation regression gate` success; `deploy` skipped; `Agent Evaluation (manual)` skipped |
| G3 | Workflow that deploys the control plane | **FOUND** | `.github/workflows/control-plane-deploy.yml`: runs after `Backend CI` succeeds on `main` (or manual dispatch with an ancestor-of-main SHA), `railway up --service $RAILWAY_SERVICE_GATEWAY`, then polls `/health/version` for the expected SHA for 10 min. It needs `secrets.RAILWAY_TOKEN`, `vars.RAILWAY_SERVICE_GATEWAY`, `vars.RAILWAY_HEALTH_URL`, and fails if `vars.CONTROL_PLANE_DEPLOY_REQUIRED=true` and a name is missing. With `vars.AURA_PROMOTION_ENABLED=true` a push no longer ships here. Whether the vars are set: see G4. Railway's own git auto-deploy also ships `main` regardless |
| G4 | Actions secret and variable names | **COULD NOT CHECK** | `gh api repos/.../actions/secrets`, `.../actions/variables` and `.../environments` return 403 "not permitted through this proxy". Not worked around |
| G5 | GitHub App or OAuth app for AURA's GitHub connect flow | **COULD NOT CHECK** | app registration is not visible to repository-scoped `gh api`. The only indirect evidence is negative: the gateway has none of the `AURA_GITHUB_OAUTH_*` variables (R15), so the flow answers 503 and no app is wired to production |

### Plan rollout steps 1-6 (`docs/plans/railway-sandboxes-plan.md`)

| Step | State | Evidence |
|---|---|---|
| 1. Owner: upgrade to Pro; create sandbox project and project token | **PARTLY DONE** | plan is `HOBBY` (NOT DONE); `aura-sandboxes` project exists (DONE); it has no project token (NOT DONE) |
| 2. Phase 0 spike and report | **PARTLY DONE** | `docs/reports/railway-sandbox-spike-2026-11-25.md`: 87 of 87 checks of the network fence on real sandboxes via the CLI. S6, S7 not measured; official SDK unproven (per plan and broker README) |
| 3. PR 1 broker, PR 2 runner, PR 3 limits/consent/metering/erasure/routing, PR 4 client | **PR 1, PR 2 built; PR 3 NOT DONE; PR 4 UNKNOWN** | `aura_sandbox_broker/` and `railway_sandbox.py` exist; grep finds none of `cloud_consent`, `sandbox_hours_exhausted`, `execution_target` in `aura_core/` or `api/`. PR 4 (client) was not inspected |
| 4. Owner: GitHub App + `AURA_GITHUB_OAUTH_*`; consent wording; deploy broker, no public domain | **NOT DONE** | R5, R15; consent wording is owner-only and was not looked for |
| 5. Staff on; run `verify-railway-sandboxes`, commit report | **NOT DONE** | no such report under `docs/reports/`; no broker |
| 6. Owner turns on `AURA_SANDBOX_CUSTOMERS_ENABLED` | **NOT DONE** | variable absent |

**Register corrections the owner may want to apply:** G-05 (model slot) looks resolved on live Railway (R8); CLAUDE.md's "main is unprotected" is stale (G1). This audit did not edit those files.

## Phase B: proposals (nothing below has been run)

### B1. Ordered Railway changes the plan requires

Cost notes are estimates from public Railway pricing and the plan; none is measured (S7, checkpoint storage price, is undocumented). Verify current prices on Railway's pricing page before approving.

| # | Change | Who / how | Command I would run | Cost | Reversible? |
|---|---|---|---|---|---|
| 1 | **Upgrade the workspace to Railway Pro** | Owner, dashboard (Settings → Billing). I am told not to change billing | none | Pro is a per-seat subscription plus usage; sandbox compute and checkpoints bill as usage on top | Yes (downgrade), but usage already billed stays |
| 2 | **Create a project token for `aura-sandboxes`**, environment `production` | Owner, dashboard (project → Settings → Tokens). The CLI cannot mint one | none | free | Yes (revoke the token) |
| 3 | **Deploy the broker** into the production project, `aura-sandbox-broker`, root directory `aura_sandbox_broker`, **no public domain**, one replica | Dashboard or CLI. CLI shape (flags to be confirmed against `railway add --help` first): `railway link -p a85f9ca9-b8c6-4ccd-a99c-90cb45fadef9 -e production` then `railway add --service aura-sandbox-broker --repo AUREON-Technology/AURA-AI`; set root directory in the dashboard (the CLI may not expose it) | a small always-on Node service (Railway bills by CPU/RAM time; likely a few dollars a month) | Yes (delete the service). Creates no sandbox by itself |
| 4 | **Broker variables**, set on the broker only | CLI: `railway variables --service aura-sandbox-broker --set AURA_SANDBOX_ENVIRONMENT_ID=ecb2b832-09ee-4a60-b529-ddd73b4db9a0` for the id; the two secrets (`AURA_BROKER_TOKEN` of 32+ characters, `AURA_SANDBOX_RAILWAY_TOKEN` = the token from step 2) entered through the dashboard or `request_credential`, never pasted in chat | free | Yes |
| 5 | **Gateway variables** (flags stay off): `AURA_SANDBOX_BROKER_URL=http://<broker-private-name>.railway.internal:8080` and `AURA_SANDBOX_BROKER_TOKEN` (same value as the broker's). Do **not** set `AURA_SANDBOX_PROVIDER`, `AURA_SANDBOX_ENABLED`, `AURA_SANDBOX_CUSTOMERS_ENABLED`. Setting any variable on the gateway redeploys it, so do this together with a planned deploy, not before PR 3 lands | owner or me, after approval | `railway variables --service AURA-AI --set AURA_SANDBOX_BROKER_URL=...` | free, but triggers a gateway redeploy | Yes (unset) |
| 6 | **Never** give the broker's Railway token to the gateway (broker README) | rule, not a step | | | |
| 7 | Reaper, purge and sweeper hosting | see B3 | | | |

Ordering: 1 and 2 first (owner). 3 and 4 can follow immediately and are harmless (private service, no flags). 5 waits for PR 3. The broker's startup check refuses to run if the sandbox environment is the one it runs in; it is not, since the broker lives in `intuitive-adaptation` and the sandboxes in `aura-sandboxes`.

### B2. GitHub App registration checklist (owner, in the browser)

GitHub App creation cannot be done from the CLI. Source of truth: `docs/deployment/github-connect.md` and `aura_backend/api/v2/github_integration.py`.

1. GitHub → the AUREON-Technology organization (or your account) → Settings → Developer settings → **GitHub Apps** → **New GitHub App**. It must be a **GitHub App**, not an OAuth App (the code stores a user-to-server token and revokes with the App's client id and secret).
2. **Name:** e.g. "AURA" (names are unique across GitHub). **Homepage URL:** `https://aureon-ai.tech/`.
3. **Callback URL** (exactly, one line): `https://api.aureon-ai.tech/api/v3/integrations/github/callback`. It must be character-for-character equal to `AURA_GITHUB_OAUTH_CALLBACK_URL`. The apex host is wrong on the Railway target.
4. **Request user authorization (OAuth) during installation:** off. **Expire user authorization tokens:** on (the code handles refresh; `docs/deployment/github-connect.md` §4).
5. **Webhook:** off (nothing consumes one). **Setup URL:** blank.
6. **Repository permissions, minimum for cloud sessions:** Metadata read (implicit), **Contents read & write**, **Pull requests read & write**. Optional: Issues read (`github_get_issue`); Actions read & write only for the `AURA_OPS_*` deploy tools, which are off, so leave Actions off. No account or organization permissions. Re-verify Issues/Actions against GitHub's own permissions page, as the repo doc says.
7. **Where can this App be installed:** your choice (any account is needed for customers).
8. Create the App; note the **Client ID**; **Generate a client secret** (shown once). Do not paste either into chat. Installing the App on repositories is a separate per-user step and a known gap (github-connect.md §7), not part of registration.
9. Then set on the gateway (this is a gateway variable change and redeploys it, so schedule it): `AURA_GITHUB_OAUTH_ENABLED=true`, `AURA_GITHUB_OAUTH_CLIENT_ID`, `AURA_GITHUB_OAUTH_CALLBACK_URL` (the URL in step 3), `AURA_GITHUB_OAUTH_CLIENT_SECRET` (secret). Already present and required: `AURA_SECRETS_ENCRYPTION_KEY`, `AURA_REDIS_URL`; `/connect` also needs the caller to hold the Engineer capability by role or plan. Do not set `AURA_GITHUB_TOKEN` (a shared operator token must never serve a customer).
10. Check after the redeploy: `GET /api/v3/integrations/github/connect` should stop answering 503 for an eligible signed-in user. That check is the owner's run; this audit did not do it.

### B3. Where purge, reaper and sweeper should run

Requirement (ADR-072 §4): unattended, idempotent, alerted when they stop. Production has no scheduler (R9).

| Option | How | For | Against |
|---|---|---|---|
| A. Celery worker + beat service (the control-plane doc's "smallest setup") | one service, `celery -A tasks worker -B -Q realtime -c 1 --schedule=/tmp/celerybeat-schedule`, 1 replica | Uses the existing `reap_agent_workspaces_task`; also fixes the stuck outbox the doc describes | Turning it on also starts everything else on that queue: outbox delivery, insights, briefings, and two **row-deleting** retention purges (audit 365 d, telemetry 90 d). That is a behaviour change for all users, outside this work's scope; the new sandbox jobs would still have to be written as tasks |
| B. Gateway periodic task with a Postgres lease (the plan's PR 3 design) | background loop in each of 4 workers, one holder via a lease row | No new service; closest to the plan | Runs inside the request-serving process (a stuck job competes with traffic); stops silently when the gateway is down or being redeployed; alerting needs new code |
| C. Railway cron services calling one-shot scripts | one `cron` service per job or one service with a short schedule, e.g. `*/10 * * * *` reaper, daily purge and sweeper, using the same image and a script that exits 0/non-zero | Isolated from traffic and from the other Celery jobs; a failed run shows red in Railway; the `aura-backup` service already uses this pattern; no always-on cost | Needs the gateway's DB, broker and encryption variables (so it holds the broker token); Railway cron has a minimum interval of 5 minutes and no built-in paging, so "alerted when it stops" needs a heartbeat row plus a `/health/ready` or Prometheus check the existing alerting can watch |

**Recommendation: C**, with jobs written idempotent and each stamping a heartbeat that readiness or metrics expose. It is the only option that does not change what production already does for other features. Independently of this work, A is worth deciding soon because the outbox backlog (control-plane doc) says production is silently not delivering events; flag that to the owner as a separate decision. If the owner prefers the plan's original design, B is acceptable but needs the alerting added.

## Owner decisions and steps still pending

1. Upgrade Railway to Pro (step 1 of B1). Not done by me by rule.
2. Create the sandbox project token (B1 step 2); enter it as a secret, not in chat.
3. Register the GitHub App (B2) and supply the Client ID and secret.
4. Write and approve the consent notice wording (legal text; not drafted here).
5. Choose the scheduler option (B3).
6. Approve, one by one, which of B1 steps 3-5 I may run (Phase C).
7. Optional register/doc corrections: G-05 (R8) and CLAUDE.md's "main unprotected" (G1).

## Addendum: broker deployed (owner-approved step (a), 2026-12-06)

The audit above describes the state *before* this step. Rows R5, R6 and rollout step 4 (broker part) are superseded.

| Item | State | Evidence |
|---|---|---|
| Broker service | **DONE** | `aura-sandbox-broker` in `intuitive-adaptation` / `production`, id `7935fbe3-16fe-4540-8f2a-1d9e70f8a45e`, source `AUREON-Technology/AURA-AI` on `main`, root directory `aura_sandbox_broker`, 1 replica |
| Networking | **DONE** | no Railway-provided domain and no custom domain (queried after the deploy). Private networking only |
| Variable names on the broker | **DONE** | `AURA_BROKER_TOKEN` (random, generated by the tooling, never printed), `AURA_SANDBOX_ENVIRONMENT_ID` (`aura-sandboxes` environment id), `AURA_SANDBOX_RAILWAY_TOKEN` (project token, entered by the owner in the dashboard; length and quoting checked, value not read) |
| Token isolation | **CHECKED** | `AURA_SANDBOX_RAILWAY_TOKEN` is not on the gateway (`AURA-AI`) |
| Deployment | **SUCCESS, health UNKNOWN** | deployment `f3b2701a-286f-465d-bd2f-ebe8b6efd9e9`: Railway status `SUCCESS` after one `BUILDING` poll. The service has no health check, so this means the container started, not that the broker is serving. Only log line retrieved: "Booting VM". `/health` was not called (private service) |
| Gateway | **UNCHANGED** | no variable set; `AURA_SANDBOX_BROKER_URL` and `AURA_SANDBOX_BROKER_TOKEN` (step b) still wait for PR 3. `AURA_SANDBOX_PROVIDER`, `AURA_SANDBOX_ENABLED`, `AURA_SANDBOX_CUSTOMERS_ENABLED` remain unset |
| Sandboxes created | **NONE by this step** | nothing calls the broker yet |

Still open: confirm in the dashboard that the broker's logs show it listening on port 8080 with no refusal; the plan is still `HOBBY` as of the audit (not re-checked), and the plan expects Pro before sandboxes run. This is a deployment, not proof: the live `verify-railway-sandboxes` report is still required.

## What was changed

- **Live infrastructure, during the audit: nothing.** No Railway mutation was sent. **Afterwards, with the owner's approval:** the broker service was created, given its variables and connected to the repo (Addendum). The gateway and every existing service were not touched. No GitHub setting was touched.
- Local only: `@railway/cli` installed globally in this disposable container; a scratch script in the session scratchpad for the read-only queries.
- Repository: this report only (docs), on a branch with a draft PR.

## What could not be checked

G4 (Actions secret/variable names; proxy refuses), G5 (GitHub App registration), whether any sandbox exists in the sandbox project (not exposed by the API used), the client (PR 4) and consent wording, and whether a real Engineer turn runs on the `claude1` slot.
