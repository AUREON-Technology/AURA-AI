# ADR-061 — A per-user share of the shared tool pool

**Status:** Accepted (mechanism); the production value is an open decision · **Date:** 2026-11-30 ·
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

## Open decisions for the owner

1. The production value of `AURA_TOOLS_USER_MAX_PARALLEL` (and whether the VPS and Railway targets
   differ). Until it is set, behaviour is unchanged.
2. Whether a per-user call-count quota (per hour or per day) is wanted at all. If yes: the unit,
   the window and what happens at the limit (refuse, or wait).
