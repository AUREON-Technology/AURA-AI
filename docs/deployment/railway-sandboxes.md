# Railway cloud sandboxes: limits, consent, the janitor (ADR-072 WP-05)

**Status 2026-12-06: BUILT, TESTED locally against a stand-in broker, not CI-run, not deployed, no live
broker proof.** Everything is off: `AURA_SANDBOX_ENABLED=false`, `AURA_SANDBOX_PROVIDER=docker`.
**Do not set `AURA_SANDBOX_PROVIDER=railway` on any service that deploys** until the owner steps below
are done. Design: [ADR-072](../architecture/072-cloud-sessions.md) decision 6 and the
[Railway sandbox plan](../plans/railway-sandboxes-plan.md) ("As built: PR 3").

## Settings (all optional; the adopted defaults)

| Variable | Default | Meaning |
|---|---|---|
| `AURA_SANDBOX_MONTHLY_HOURS_PER_SEAT` | `20` | Sandbox hours per seat per month, boot to destroy. A Team pools its seats' hours. Staff have no allowance of their own. |
| `AURA_SANDBOX_PLATFORM_MONTHLY_HOURS` | `200` | All people together, staff included. |
| `AURA_SANDBOX_PLATFORM_MAX_RUNNING` | `20` | Sandboxes running at once, platform-wide. Past it a new workspace is refused (`sandbox_capacity`); nobody's workspace is saved or removed to make room. |
| `AURA_SANDBOX_MAX_WORKSPACES_PER_USER` | `2` | Saved workspaces per person. The oldest of *their own* is removed past it, and the reply says which. |
| `AURA_SANDBOX_MAX_RUNNING_PER_USER` | `1` | Running at once per person; their own least-recent one is saved to make room. |

The Docker runner keeps `AURA_SANDBOX_MAX_RUNNING` / `_MAX_WORKSPACES` and its global policy, unchanged.
Only a plan with cloud sessions has hours: Pro and Team (`PlanLimits.cloud_sessions`; in an `AURA_PLAN_CATALOGUE`,
`"cloud_sessions": true`, and a plan that does not say has none). Free has the Engineer on the person's own computer and is
refused here with `cloud_not_in_plan`. A downgrade stops access at once; saved
workspaces expire after 72 hours unused (`AURA_SANDBOX_WORKSPACE_TTL_HOURS`).

## What is enforced, and where

* **Consent**: `GET/POST/DELETE /api/v3/engineering/cloud-consent`. A cloud workspace opens only for a
  person with a current record; otherwise `cloud_consent_required`.
* **Hours**: a span opens when a sandbox is attached and closes when it is destroyed or lost
  (`MeteredCloudSandboxStore`). Admission is checked each time a tool call opens a workspace, so a
  command that is running finishes and the *next* one is refused with `sandbox_hours_exhausted`.
  `GET /engineering/workspaces` gains a `usage` block on a cloud deployment.
* **Admission is a check, not a reservation.** Two workers can both see room and both boot one; a cap can
  be overshot by the opens racing in one window (bounded by the per-person running limit).
* **Staff** are known only where the request is authenticated. The check fails closed: a person is a
  customer unless the gate called `CloudAllowance.vouch(user, staff=True)` (or passed `staff=`). **WP-04's
  gate must do that**; until it does, staff with no Engineer plan are refused hours.
* **Save on turn end**: `TurnCompleted`/`TurnFailed` start a background save of the workspaces the turn
  used. A failed save leaves the sandbox running (it is never destroyed) and the janitor retries.

## The janitor: where it must run (owner step)

Production has **no Celery worker or beat**, and this change adds no infrastructure. The callable is
`CloudSandboxJanitor.run_once()` (`aura_core/tools/cloud_janitor.py`); the command is

    python scripts/cloud_sandbox_janitor.py        # JSON counts; exit 1 if a step failed

The same command then deletes the cloud sessions unused for 30 days, when `AURA_CLOUD_RETENTION_ENABLED=true` and
`AURA_CLOUD_RETENTION_DRY_RUN=false` ([retention](cloud-session-retention.md)); its counts are under `retention`.

Schedule it **every 5 minutes** as a Railway cron service with the gateway's variables (the pattern of
`scripts/run_billing_cycle.py`). It is idempotent and safe to overlap. Each pass: saves workspaces whose
turn ended without a save; removes workspaces unused for 72 h; reconciles the hours meter; removes
single-task sandboxes older than 6 h; destroys vendor sandboxes and checkpoints no record names (only
`ws-<32 hex>` checkpoints, and only objects older than 30 minutes, since a sandbox exists before it is
recorded). **Alert** when the cron stops reporting for more than 15 minutes, or exits 1 twice in a row.

## Account erasure

`erase_account` gains `cloud_sandboxes` (destroys the person's sandboxes and deletes their checkpoints at
the vendor), `cloud_consent` and `sandbox_usage` steps. A vendor refusal fails the step, so the account
row stays and the same call can be retried. The orphan sweep covers a record lost between a vendor call
and its write.

## Owner steps still required before any customer is enabled

1. **Approve the cloud notice.** Its text is in the app (`engineerCloudConsentPoint*`, English and Arabic) under version
   `2026-12-28`; merging it is the approval. To change it later, change both languages with `kCloudConsentNoticeVersion` and
   `CLOUD_CONSENT_NOTICE_VERSION` in one commit: everyone is asked again. It promises 72 hours for an unused workspace and
   30 days for a session's record, so step 2 with the two retention settings must be on before anyone is asked to agree.
2. Schedule the janitor and its alert (above).
3. Railway Pro, the sandbox project and token, the private broker, and `verify-railway-sandboxes` with a
   committed live report (the plan's rollout steps 1–5). Nothing here has met a real broker.
4. Apply migration `0047` (`alembic upgrade head`); renumber it if `0046` has merged first.
5. `AURA_SANDBOX_CUSTOMERS_ENABLED` is WP-04's flag and stays off until staff verification passes. Until then
   `AURA_SANDBOX_TEST_ACCOUNTS` (account ids, comma-separated) lets named accounts try it on the website, with every other
   check still applied: [`cloud-sessions-launch_plan.md`](../plans/cloud-sessions-launch_plan.md), "Test accounts".
