# Latency on Railway production, first live numbers: 2026-12-23

Ticket: KAN-140 (follow-up of KAN-14 / KAN-108). Tool: `aura_backend/scripts/latency_baseline.py` (#598).

## Read this first: what these numbers are

**A first live look, not a baseline.** Two turns of each kind, from one throwaway account on the
Free plan, which allows 4 messages an hour and 10 a day. With n = 2 there is no meaningful p95, and
the p50 is just the mean of two. Use the numbers to see the order of magnitude and that planned
turns really plan; do not set a target or alert on them. A real baseline needs a test account whose
plan covers at least 20 messages an hour (see the end).

**Update, 2026-12-24:** three more runs on a Pro account (below) have the sample size this first look
lacked, and none of them is a clean baseline by the tool's own rules. What they show is that latency is
**unstable**: the same kind of turn took 3 s in one run and 35 s in the next. A single median would
mislead, so read "Three more runs" before using any number here.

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

## Three more runs on a Pro account (2026-12-24)

The throwaway account was moved to the **Pro** plan (75 messages an hour, 250 a day), so each run
below is 20 or 16 turns. Same tool, same two kinds of turn, `chat` and `agent` (`plan: true`), run one
after the other. The tool marked **all three INVALID**, for three different reasons, so none is a
baseline; they are recorded because what they show is more useful than a clean number would have been.

| Run | Pause between turns | Revision | Turns | Why the tool refused it |
|---|---|---|---|---|
| 2 | 1 s | `4f763899a124` | 10 + 10 | 3 turns failed with `all_providers_failed` (a 503 error frame, 2.7 to 4.2 s in) |
| 3 | 12 s | `4f763899a124` | 10 + 10 | 4 planned turns were refused with 401: the account's access token expired mid-run (a mistake in how the run was set up, not a finding about the service) |
| 4 | 8 s | `4f763899a124`, then `1a6398a39347` | 8 + 8 | a deploy landed during the run; all 16 turns answered |

Successful turns only, seconds (`total` is the whole turn):

| Run | Turn | n ok | Total p50 | Total p95 | Total max | Turns of 15 s or more |
|---|---|---|---|---|---|---|
| 2 | `chat` | 8 of 10 | 6.2 | 40.2 | 44.2 | 3 of 8 |
| 2 | `agent` | 9 of 10 | 5.5 | 35.2 | 35.6 | 3 of 9 |
| 3 | `chat` | 10 of 10 | 19.0 | 32.0 | 32.6 | 7 of 10 |
| 3 | `agent` | 6 of 10 | 28.9 | 36.5 | 36.8 | 5 of 6 |
| 4 | `chat` | 8 of 8 | 6.4 | 38.4 | 42.6 | 3 of 8 |
| 4 | `agent` | 8 of 8 | 25.6 | 34.6 | 35.0 | 5 of 8 |

Pooling runs 2 and 3, which ran on one revision, successful turns only (failed turns left out, which
flatters the figures; the pauses differed; n is small, so read it as a range, not a target):

| Turn | n | TTFT p50 | TTFT p95 | Total p50 | Total p95 | Total max |
|---|---|---|---|---|---|---|
| `chat` | 18 | 17.9 s | 34.2 s | 18.2 s | 34.5 s | 44.2 s |
| `agent` | 15 | 22.0 s | 35.7 s | 22.2 s | 36.0 s | 36.8 s |

### What these runs show

* **The same kind of turn takes about 3 to 7 s or about 30 to 37 s, and rarely in between.** Across the
  49 successful turns, 26 took 15 s or more, and many of those finished between about 30 and 37 s. The
  slow ones are not longer answers: in run 3, back to back, a `chat` turn of 124 tokens took 3.7 s and
  the next, of 104 tokens, took 31.3 s.
* **So the median moves with luck.** `chat` p50 was 6.2, 19.0 and 6.4 s in the three runs; `agent` p50
  was 5.5, 28.9 and 25.6 s. Setting a target or an alert on a median from one run would be wrong.
* **Time to first token is close to the whole turn**: in every turn whose detail was read (runs 1 to 3)
  the gap was under a second and usually a few hundred ms, as in the first look. The answer arrives in
  one piece, so TTFT says when it arrived, not when it began to stream.
* **A fast burst failed; paced turns did not.** Run 2's three `all_providers_failed` came within 3 s or
  so of a turn being sent (2.7 to 4.2 s), at the end of a stretch of turns sent one second apart. Runs 3 and 4, with 12 s and
  8 s pauses, had none in the 32 turns that reached a provider. That fits a provider's per-minute limit
  being reached, but it is **not shown**: the configured limits are not readable from here.
* Planned turns ran 8 plan step frames (6 in several), unplanned ones 2, in the runs whose detail was
  read (2 and 3; run 4's steps were not read): planning works on the live target.

### Looked into afterwards

The cause was investigated the next day and is written up in
`latency-variability-audit-2026-12-24.md`. In short: the spread is mostly **not the model**. A turn
that never reached a model took up to 31 s, and the production logs put that time in the retrieval
stage on a worker process that had just started (two torch models loaded lazily on the first request,
and a reranker that times out at 10 s: 31 times in the test hour). The workers kept dying, with the
service at its 8 GB limit. The `all_providers_failed` of run 2 were `hosted1` being rate limited, and
chat then refused every turn because nothing else can answer an ordinary chat. The guess that a
provider waits out a timeout before failing over, made in an earlier version of this section, was
wrong: there is nothing to fail over to.

## Railway settings that bear on this (names only; values are redacted)

Read from the AURA-AI service's variable list on 2026-12-23. Railway returned names, not values.

| Setting | On the live service | Reading |
|---|---|---|
| `AURA_LLM_MAX_PROMPT_TOKENS` | **set: 6000** | The value was read in the Railway dashboard by the owner and given to the session on 2026-12-24 (the session itself could only see names). It is not the code's default of 400. `AURA_PROVIDER_HOSTED2_MAX_PROMPT_TOKENS` is set too, a per-provider cap whose value is not known. |
| `AURA_TOOLS_USER_MAX_PARALLEL` | **not set** | The default applies: 2 tool slots per person in a production-like environment (`PRODUCTION_USER_MAX_PARALLEL`), and `/health/ready` reports `environment: production`. This is the check KAN-139 left to the owner ("must not be set to 0"): it is not. |
| `AURA_REDIS_URL` | **set** | `/health/ready` reports Redis configured and reachable. |
| `AURA_TOOLS_HTTP_ALLOWED_HOSTS` | **set** | Value not known. The audit called this `AURA_HTTP_ALLOWED_HOSTS`; the setting's name in the code is `AURA_TOOLS_HTTP_ALLOWED_HOSTS`, and the old name is not set. |

## Not recorded

* The value of `AURA_PROVIDER_HOSTED2_MAX_PROMPT_TOKENS`, and the per-provider timeouts and request limits (`AURA_PROVIDER_*_TIMEOUT_S`, `*_RPM`), which bear on the findings below.
* Tokens per second from a longer generation, and a split by prompt length.

## To make it a baseline

The account is on a plan that allows it now (Pro). What stopped a clean run was the setup, and it is
worth fixing before another:

1. **Choose a quiet window.** Railway ships every `main` push, and a deploy mid-run makes the tool call
   the run INVALID (run 4). Check that nothing is about to merge.
2. **Space the turns** with `--think 8` or more; with the default 1 s a burst can hit a provider's
   per-minute limit and measure that instead (run 2).
3. **Use a fresh access token and keep the run under about 10 minutes.** The tool does not refresh the
   token; one that expires mid-run turns the rest into 401s (run 3). Eight turns of each kind with an
   8 s pause fit.
4. From `aura_backend`, with that account's access token in a file:

   ```bash
   python -m scripts.latency_baseline --base-url https://api.aureon-ai.tech \
     --tokens-file <token-file> --turns 8 --think 8
   ```

   The tool reads the revision before and after and calls the run INVALID if it moved, if a turn was
   refused or failed (a `plan_limit` refusal is a fast 4xx, not a latency) or if planned turns planned
   nothing.
5. Because the spread is so wide (3 s to 37 s), report the distribution (the share of turns over 15 s
   and the p95), not a median alone.
