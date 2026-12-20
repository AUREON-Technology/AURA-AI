# ADR-061 — A per-user share of the shared tool pool

> **Numbering:** two ADRs are numbered 061. This one is the per-user tool concurrency ADR; the other is
> `061-project-tasks-analyst-handoff.md`. Say which when you cite "ADR-061". Renumbering is the owner's
> call (links in other documents use both), so neither file has been renamed.

**Status:** Accepted (mechanism and production value, R15 2026-12-10) · **Date:** 2026-11-30 ·
**Related:** ADR-058, audit problem 8 of the Execution Lifecycle ticket (KAN-11)

## Context

`ToolRegistry` runs sandboxed tool calls under one `asyncio.Semaphore` per process, sized by
`AURA_TOOLS_MAX_PARALLEL` (default 4). The slots are shared by every user. One user with a burst of
slow calls (a planned turn with `max_parallel` ready steps, several open chats, a background task)
could hold every slot, and each other user's calls waited behind them.

What existed before, and what it does not cover:

| Existing control | Scope | Does it stop this? |
|---|---|---|
| `AURA_TOOLS_MAX_CALLS_PER_TURN` (6) and a persona's `tool_budget` | one turn | No: it counts calls, not concurrency, and says nothing about a user's other turns |
| `AURA_RATE_LIMIT_USER_PER_MINUTE` (60) | HTTP requests per user | No: one request can fan out to many tool calls |
| `AURA_AGENT_TASKS_MAX_CONCURRENT_PER_USER` (1) | background task runs | Only the task queue, not the tools a task's turn runs |
| `AURA_LLM_USER_MAX_CONCURRENT_GENERATIONS` (0 = off) | model generations | Different resource; same design, used here as the precedent |

## Decision

Add `AURA_TOOLS_USER_MAX_PARALLEL` (`ToolSettings.user_max_parallel`). When above `0`, no user may
have more than that many tool calls running at once in a process. Further calls of that user **wait**
(they do not fail), and wait *before* taking a pool slot, so they hold nothing while queued. It must
be `<= AURA_TOOLS_MAX_PARALLEL`; a larger value is a configuration error.

**Default `0` = off.** This ADR does not choose a number. The right share depends on the pool size,
the number of workers and how many users are active together, which is a capacity decision. A
sensible starting point, if the operator wants one, is `max_parallel / 2`; with the default pool
of 4 that is `2`, so one user can use half the pool and two users together can fill it.

### Why it holds on every path

Every tool call, from every entry point, goes through `ToolRegistry.execute`, which is where the
pool slot is taken, so that is where the share is taken, keyed on `ToolContext.user_id`:

| Path | Why it is covered |
|---|---|
| `/chat` and `/chat/stream` | `kernel.run` and `kernel.stream` both execute plans through the registry (tested for both together) |
| Delegation (`delegate_to_agent`) | a sub-turn runs the kernel again with the parent's `user_id`; its tool calls take the same user's share (tested). The delegating tool itself holds no share while it waits (it is tagged `NESTED_DISPATCH_TAG`, as it already holds no pool slot): if it held one, a user whose share is 1 could never run its own child |
| Background tasks | they run the kernel with the task owner's `user_id` |
| Another persona (Orchestrator, a specialist) | the key is the user, not the persona; asking as another persona opens no second allowance (tested) |
| Concurrent requests | the count is kept in the process, and entries are created and counted before the first `await`, so there is no check-then-act window (tested with 6-10 simultaneous calls) |

Nothing is read from the client: the key is `context.user_id`, which the gateway sets from the
authenticated principal.

Host-routed calls (the user's own desktop) take neither a pool slot nor a share, as before: the
work is on the user's machine, and most of the wait is a human approving.

### What a cancelled or failed call does

The call is counted when it starts waiting and un-counted in a `finally`, whether it ran, failed,
timed out or was cancelled while queued (tested). An entry with no holders or waiters is removed, so
the table does not grow with the number of users ever seen (tested).

## Limits, stated plainly

- **Per process.** `AURA_WORKERS` gateway workers and each Celery worker build their own registry,
  so a user's real ceiling is `share x processes`. The LLM admission controller has the same limit.
  A cross-process (Redis) version is not built.
- **This is concurrency, not a quota.** It does not cap how many tool calls a user makes per day or
  per hour. That would be a product limit with a number nobody has chosen; it is an open decision
  (below), not something to hardcode.
- The pool itself is still first come first served among users who are under their share.

## Effective limit with several workers

The share and the pool are **per process**; nothing is shared between processes (no Redis counter).
The gateway runs `AURA_WORKERS` uvicorn processes (default 4 in `docker-compose.prod.yml`, the image
`CMD` and therefore Railway; 2 in `docker-compose.dev.yml`; the bootstrap script suggests 2 on a
16 GB host and 4 from 24 GB). Background delegation (`delegate_to_agent background=true`) runs as an
asyncio task *inside the gateway process* that started it, so it uses that process's share. The Celery
workers (`worker-realtime -c 4`, `worker-ingestion -c 2`) build their own registries, and what they run
is scheduled jobs (insights, briefings, ingestion, consolidation), not a user's chat turns; whether any
of those calls user-facing tools was not traced and is not counted below.

With pool `P = AURA_TOOLS_MAX_PARALLEL` (4), share `S = AURA_TOOLS_USER_MAX_PARALLEL` and `W` gateway
workers, in the worst case, when one user's requests land on different workers:

| | per process | across the gateway |
|---|---|---|
| Pool (all users) | `P` | `P x W` |
| One user, share off (`S = 0`) | up to `P` | up to `P x W` |
| One user, share on | up to `S` | up to `S x W` |

Examples: `W = 4, P = 4` gives a pool of 16 for everyone; `S = 2` lets one user take at most 8 of them
(half), `S = 1` at most 4 (a quarter). Requests of one user are not pinned to a worker, so the
aggregate is the figure to plan with; it is the *per-process* figure only if `W = 1`. The LLM
admission controller deals with the same arithmetic by dividing the declared cap by
`AURA_LLM_ADMISSION_PROCESSES`; that is not possible here, because a share cannot go below 1.

### Starting values (not measured, not applied)

Nothing in the repository sets `AURA_TOOLS_MAX_PARALLEL` or `AURA_TOOLS_USER_MAX_PARALLEL` for any
target, so both run on code defaults (4 and 0). These are starting points to load-test, not decisions:

| Target | Workers (from the repo) | `AURA_TOOLS_MAX_PARALLEL` | `AURA_TOOLS_USER_MAX_PARALLEL` | Aggregate for one user |
|---|---|---|---|---|
| VPS (`docker-compose.prod.yml`) | `AURA_WORKERS`, default 4 (2 on a 16 GB host) | keep 4 | 2 | 8 of 16 (4 of 8 with 2 workers) |
| Railway gateway | image default `AURA_WORKERS` 4; **the actual value is set in the dashboard and is not in the repo** | keep 4 | 2, once the real worker count is known | `2 x W` |

Why 2 and not 1: a planned turn may have up to `max_parallel` independent ready steps, and a share of
1 would run them one after another, which costs latency on legitimate multi-step turns. Why not 3-4:
the point is that no single user can take the whole pool of a worker. Missing information that would
change this: the Railway service's `AURA_WORKERS`, instance CPU and memory, the number of concurrently
active users in production, and the measured duration of the slowest tools (the share matters only
when calls are slow enough to overlap). A load test with `tests/load` against a real stack would
settle it; it was not run.

## Open decisions for the owner

1. ~~The production value of `AURA_TOOLS_USER_MAX_PARALLEL`.~~ **Decided 2026-12-10 (owner decision
   R15, finding TL-009): 2 of the 4 slots per user.** Unset, staging and production now use 2
   (`config.settings.PRODUCTION_USER_MAX_PARALLEL`); local and development keep 0 (one shared pool);
   an explicit value on any target still wins. Both deploy targets get the same default. R15 also
   decided per-plan daily caps on `web_search` and `fetch_url` shared with unattended runs; those are
   not built yet (WP-TL-08).
2. Whether a per-user call-count quota (per hour or per day) is wanted at all. If yes: the unit,
   the window and what happens at the limit (refuse, or wait).

## Related: the daily cap (2026-12-13, FR-TL-02 / TL-012)

Concurrency limits how many calls one person runs *at once*; `AURA_TOOLS_DAILY_CAPS` limits how many a person
may make *per UTC day* of the costly tools (`web_search`, `fetch_url`), because those spend the operator's
search quota and outbound bandwidth. It lives in the same place, `ToolRegistry.execute`, so every caller path
(a turn, delegation, `research_topic`'s own nested calls, a future unattended run) draws on one allowance.
Counted in Postgres (`aura_tool_usage`, migration 0056) when the deployment has one, because a cache entry can be
evicted and hand back a spent allowance; in memory otherwise. Deciding and counting are one atomic statement. A
refused call returns the error kind `daily_cap_reached` with the reset time, is never counted, never retried,
and shows as "refused" on the chip. **Counter outage: fail open, with a warning** for interactive turns; an unattended run (`ToolContext.unattended`) fails closed since 2026-12-17 (the recommendation was to fail
closed only for unattended runs, which do not exist yet and which the tool context cannot yet identify).
**Per-plan caps (2026-12-17, WP-TL-08):** a plan may set `tool_daily_calls` in `AURA_PLAN_CATALOGUE`; it overrides the operator-wide figure for that tool. **Not decided and not set: the figures.** Off until an operator sets `AURA_TOOLS_DAILY_CAPS` or a plan names one. **Changeable at runtime (2026-12-20):** a Super Admin sets the figure per plan and tool in the console (`PUT /admin/plans/{plan}/tool-caps/{tool}`, table `aura_plan_tool_caps`, migration 0061, audited `plan.tool_cap`). Order: console figure, else the catalogue's, else the operator-wide default; `0` in the console means no cap on that plan and lifts the operator-wide one; deleting the row returns to the catalogue. Only `web_search` and `fetch_url` can be capped this way (a fixed set, so every worker asks the plan about the same tools). A worker keeps the figures it read for 15 s, so a change reaches the other workers within that; the worker that took the change sees it at once. The counter is still per person; keying by team workspace for team-agent runs waits on WP-AG-10.
