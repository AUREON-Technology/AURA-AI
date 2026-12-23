# Latency on Railway production, first live numbers: 2026-12-23

Ticket: KAN-140 (follow-up of KAN-14 / KAN-108). Tool: `aura_backend/scripts/latency_baseline.py` (#598).

## Read this first: what these numbers are

**A first live look, not a baseline.** Two turns of each kind, from one throwaway account on the
Free plan, which allows 4 messages an hour and 10 a day. With n = 2 there is no meaningful p95, and
the p50 is just the mean of two. Use the numbers to see the order of magnitude and that planned
turns really plan; do not set a target or alert on them. A real baseline needs a test account whose
plan covers at least 20 messages an hour (see the end).

Per the standing rule: **observed, not proven.**

## Conditions

| | |
|---|---|
| Target | `https://api.aureon-ai.tech` |
| Revision | `ec6aa9819be040ffa1e33ff346b5b4d19b781e43` (`main`), read from `/health/ready` before and after the run; it did not change |
| When | 2026-12-23 22:06 to 22:07 UTC |
| Caller | one throwaway account (made-up address at `example.com`), Free plan, signed in through `/api/v3/auth/consumer/token` |
| Turns | 2 `chat` (no planning) and 2 `agent` (`plan: true`, a search and a calculator), one at a time, 1 s think time |
| Output cap | `max_output_tokens` 256 (the tool's default), 300 s per-turn timeout |
| Setup | the load-test harness ingested its sample documents into the throwaway account first (23.9 s, 0 failures); they are still there |
| Run verdict | VALID: no turn refused or failed, no `plan_limit`, the revision did not move, planned turns ran planning steps |

## Result

| Turn | n | TTFT p50 ms | TTFT max ms | Total p50 ms | Total max ms |
|---|---|---|---|---|---|
| unplanned (`chat`) | 2 | 5,929 | 7,936 | 5,989 | 8,005 |
| planned (`agent`, `plan: true`) | 2 | 6,805 | 7,270 | 7,040 | 7,491 |

Every turn:

| Turn | TTFT ms | Total ms | Step frames | Tokens |
|---|---|---|---|---|
| `chat` 1 | 3,922 | 3,972 | 2 | 102 |
| `chat` 2 | 7,936 | 8,005 | 2 | 86 |
| `agent` 1 | 7,270 | 7,491 | 8 | 804 |
| `agent` 2 | 6,340 | 6,588 | 8 | 678 |

## What it shows, and what it does not

* **Planned turns plan on the live target.** Each ran 8 step frames; the unplanned ones ran 2.
* **Time to the first token and the whole turn are nearly the same** (within 50 to 250 ms in every
  turn: 50, 69, 221 and 248 ms). The text reached the client in one piece at the end, so TTFT here says when the answer
  arrived, not when it began to stream. Why, and whether a person watching sees it appear gradually,
  was not looked into: the cause could be a pass that completes before streaming starts, or the
  provider. It matters for any TTFT target.
* **Planned and unplanned are not told apart by this sample.** The two `chat` turns differ from each
  other (3.9 s and 7.9 s) by more than the `chat` and `agent` medians do.
* No server-side figures (`turn_duration_seconds` by `planned`) were read: the metrics endpoint is
  gated and was not reachable.

## Railway settings that bear on this (names only; values are redacted)

Read from the AURA-AI service's variable list on 2026-12-23. Railway returned names, not values.

| Setting | On the live service | Reading |
|---|---|---|
| `AURA_LLM_MAX_PROMPT_TOKENS` | **set** | Someone set it, but **the value is not known**: it may still be 400, which is also the code's default. KAN-140 asks for the value: read it in the dashboard (the AURA-AI service, Variables). `AURA_PROVIDER_HOSTED2_MAX_PROMPT_TOKENS` is set too, a per-provider cap. |
| `AURA_TOOLS_USER_MAX_PARALLEL` | **not set** | The default applies: 2 tool slots per person in a production-like environment (`PRODUCTION_USER_MAX_PARALLEL`), and `/health/ready` reports `environment: production`. This is the check KAN-139 left to the owner ("must not be set to 0"): it is not. |
| `AURA_REDIS_URL` | **set** | `/health/ready` reports Redis configured and reachable. |
| `AURA_TOOLS_HTTP_ALLOWED_HOSTS` | **set** | Value not known. The audit called this `AURA_HTTP_ALLOWED_HOSTS`; the setting's name in the code is `AURA_TOOLS_HTTP_ALLOWED_HOSTS`, and the old name is not set. |

## Not recorded

* The value of `AURA_LLM_MAX_PROMPT_TOKENS` on the live service (see above).
* Tokens per second from a longer generation, and a split by prompt length.

## To make it a baseline

1. A test account on a plan that allows at least 20 messages an hour (the plan's limits are in
   `aura_core/domain/plans.py`; the console's Plan limits page changes them).
2. From `aura_backend`, with that account's access token in a file:

   ```bash
   python -m scripts.latency_baseline --base-url https://api.aureon-ai.tech \
     --tokens-file <token-file> --turns 10
   ```

   The tool reads the revision before and after and calls the run INVALID if it moved, if a turn was
   refused (a `plan_limit` refusal is a fast 4xx, not a latency) or if planned turns planned nothing.
3. Do not run it while a deploy is rolling out: Railway ships every `main` push.
4. Copy its table into a new dated report here, with the revision.
