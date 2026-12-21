# Agents: live check on Railway production, 2026-12-21

Ticket: KAN-150 (follow-up of KAN-21 / KAN-68). Read-only. Nothing was changed on Railway.

## Scope, and what this does not prove

Taken **without a login**: `GET https://api.aureon-ai.tech/health/ready` and the Railway project's
service, deployment and domain listings. It shows the service is up on the current `main` and what
it reports about itself. It does **not** show that any agent behaves correctly: every route that runs
an agent needs a signed-in user, and no credential was used. Railway's variable listing was refused in
this session, so the settings in "Not checked" below were not read.

Per the standing rule, this is **observed**, not **proven**.

## Observed

| Check | Result | Source |
|---|---|---|
| Revision serving | `c43d4eb75b59`, `main`, PR #594's merge | `release` in `/health/ready`; Railway deployment `1fe39d48` (SUCCESS, 2026-12-20 23:34 UTC) |
| Same revision on every service | AURA-AI, aura-worker, aura-learning-worker, aura-beat, AURA-Admin, aura-sandbox-broker, searxng: all SUCCESS on `c43d4eb` | Railway `list-deployments` |
| Overall health | `healthy: true` | `/health/ready` |
| Database schema | revision `0064`, healthy | `checks.schema` |
| Registered agents | 9; 106 tools | `agents`, `tools` |
| Task store | enabled, Redis, durable | `task_store` |
| Task queue | 0 running, 0 queued, 0 stale, max 2 concurrent | `task_queue` |
| Redis | configured, reachable, `noeviction` | `redis` |
| Worker and beat | beat alive (last seen about 19 s ago); background jobs expected | `background` |
| Providers | `hosted1`, `hosted2`, `claude1` healthy | `providers` |
| Domain binding (audit F1) | `api.aureon-ai.tech` bound to AURA-AI, port 8080; answers. `aureon-ai.tech` itself answers `404 Application not found` (it is not the API host) | Railway `list-domains`; `curl` |
| Agent route needs auth | `GET /api/v3/agents` without a token answers 401 | `curl` |

## Orphaned agents (audit F4)

`engineering2/`, `proactive/` and `continuous_intelligence/` are absent from `aura_core` on `main`
`964cd44`, and nothing imports them (read-only code search, 2026-12-21). The live revision `c43d4eb`
is later than that commit; it was not re-searched at `c43d4eb` itself.

## Worth a look

`persona_grants` reports `personas_affected: 8` and `unregistered_grants: 57`. Not known whether that
is expected (grants naming tools that this deployment does not register), so it is listed, not judged.
KAN-62 (aligning persona grants with registered tools) is Done; this number suggests checking it live.

## Not checked (needs the owner)

* Railway variables: `AURA_REDIS_URL` and the host-agent relay (audit F3), `AURA_HTTP_ALLOWED_HOSTS`
  (F12), and that `AURA_TOOLS_USER_MAX_PARALLEL` is **not** set to `0` (KAN-139). The variable listing
  was refused here, so these are open.
* A signed-in run of each agent: the resolved persona, a delegation, an Engineer task, and the run on
  the stream transport. This is what would make KAN-150's "audit fixes run live" true.
* A staging evidence run (KAN-290 / WP-AG-13) is a separate ticket and is not covered here.
