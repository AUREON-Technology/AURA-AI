# Why the same turn takes 3 s or 35 s: an audit of live latency (KAN-140)

Date: 2026-12-24. Target: Railway production, `api.aureon-ai.tech`, revisions `4f763899a124` and
`1a6398a39347`. Read-only apart from the test turns described below. Follows
`latency-baseline-2026-12-23.md`, which found the spread but not the cause.

Labels used throughout: **Observed** (seen in a response, a production log or a metric),
**Inferred** (follows from what was observed plus the code, not seen directly) and **Not known**.

## The answer in short

The spread is not mainly the model. **A turn that never reached a model took up to 31 s**, and the
production logs show where that time goes: the retrieval stage, on a worker process that has just
started.

1. **Cold start on the request path (observed).** Worker processes keep dying and respawning. A
   fresh worker loads two torch models lazily, on its first retrieval: the embedder (`e5-small`) and
   the cross-encoder reranker, with several unauthenticated calls to the Hugging Face Hub each. That
   first request pays for all of it. One logged example: 15 s before the reranker began to load,
   4 s to load it, then 9.6 s waiting for its first scoring to time out.
2. **The reranker times out a lot (observed).** `cross-encoder timed out; falling back to the
   heuristic reranker` was logged **31 times in the test hour and never before it**.
   Each one is 10 s (`timeout_s = 10.0`) of waiting on the request path for a score that is then
   thrown away.
3. **Why the workers die (inferred, not proven).** The service has an 8 GB limit. It sat at about
   4 GB idle and reached **7.95 GB, flat for 16 minutes, during the tests**. Four workers each holding both models
   come to roughly that. The logs say `Child process [N] died` with no reason, so an out-of-memory
   kill is the best fit but is not shown.
4. **A separate failure: ordinary chat has one provider (observed).** `hosted1` returned
   rate-limited, and nothing else can answer an ordinary chat, so chat refused every turn from about
   00:49 UTC and was **still refusing at 01:00**. `/health/ready` reported all providers healthy
   throughout.

No real user was affected in the window: the production logs show **no `chat/stream` request at all
outside the test windows** (see "What the tests did to production").

## Evidence

### E1. Turns that did not reach a model still took up to 31 s (observed)

From 00:49 UTC `hosted1` was benched, so every chat turn ended with `no provider satisfies this
request's requirements` before any provider call. That makes the time before the model visible. Time
to that refusal, by what the turn asked for (`use_knowledge`, `use_memory`, `use_tools`):

| Turn asked for | Turns | Typical | Slow ones |
|---|---|---|---|
| none of the three (`N`) | 7 | 0.3 to 0.8 s | none |
| memory only (`M`) | 5 | 0.6 to 1.2 s | 9.7 s |
| knowledge only (`K`) | 5 (one dropped by the server) | 2.0 to 3.0 s | 16.0 s |
| all three (`KMT`, like the load test) | 13 (one dropped) | 1.9 to 2.9 s (8 turns) | 30.1, 30.4, 30.7, 31.4 s (4 turns) |

The stages that search (knowledge, memory) carry the variance; with none of them the turn is
sub-second. The slow ones are close to multiples of 10 s (9.7, about 30), which is the reranker's
timeout.

### E2. The anatomy of one 30 s turn (observed, production log)

The turn that began 00:53:25 and ended 00:53:54 (30.1 s), from the service's own log:

| Time (UTC) | Log |
|---|---|
| 00:53:25.3 | `POST /api/v3/chat/stream` |
| 00:53:40.6 | first Hugging Face Hub call for `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` (15 s in) |
| 00:53:44.7 | `cross-encoder loaded` (4 s) |
| 00:53:54.3 | `cross-encoder timed out; falling back to the heuristic reranker` (9.6 s after the load) |
| 00:53:54.8 | `turn failed` (no provider) |

What filled the first 15 s was not looked at line by line; the embedder's load, seen elsewhere in the
log, takes about 4 s on its own (00:56:19.7 to 00:56:23.8).

### E3. Workers die and respawn, and each respawn reloads both models (observed)

* `Child process [7] died` (00:53:51), `[1160]` (00:55:17), `[1662]` (00:56:57), each followed by
  `Started server process` for a new pid, and the whole app rebuilt (tools registered again,
  Firebase initialised). `Child process` log lines per 10 minutes from 00:00: 12, 14, 16, 0, 8, 6
  (these include the two deploys, at 00:24 and 00:45). Before that the only burst was 8 lines at 23:20,
  a deploy.
* `Loading SentenceTransformer` was logged **26 times** from 00:00 to 01:00 (5, 7, 8, 0, 3, 3 per
  10 minutes), and **0 times in the hours before my first test** (21:30 to 22:00); the only other
  one was at 22:00, my first look. `cross-encoder loaded` has the same counts. The two match, as
  they should if both load together on a fresh worker's first retrieval.
* Two turns ended with the connection closed before any byte (`IncompleteRead(0 bytes read)`),
  which fits a worker killed mid-request.

### E4. The reranker times out often (observed)

`cross-encoder timed out` per 10 minutes from 00:00: 4, 11, 10, 1, 3, 2 (31 in the hour), and none
before 00:00.
Read from the code (`aura_core/knowledge/reranking.py`):

* The model loads lazily under a lock **with no timeout**, before the 10 s clock starts, so the first
  request after a respawn waits for the whole load.
* Scoring runs as `asyncio.wait_for(asyncio.to_thread(...), timeout=10.0)`. A timeout abandons the
  wait, **not the thread**, which keeps using CPU. A burst of timeouts leaves threads running behind
  the next requests.
* Up to 64 query/document pairs are scored per call, on CPU.

### E5. Memory sits at the limit (observed), and that is probably what kills the workers (inferred)

Railway `memory.limit` for the service is 8,000,000,000 bytes. `memory.usage` (summed over replicas)
was about 4.0 GB from 23:30 to 00:00, then 5.4 to 8.0 GB under the tests, and **7.95 GB, flat, from
00:26 to 00:42** (a plateau just under the limit is what a limit looks like). It was 6.8 to 7.8 GB
after 00:46. The 9.4, 10.1 and 11.4 GB points fall at deploys (00:00, 00:24 and 00:45), when an old
and a new container exist together.

**Inferred:** idle, each worker holds the app (about 1 GB). Each worker adds the two models the first
time it serves a retrieval, so four workers reach the limit, and any extra (a thread left running
after a reranker timeout, a deploy) tips one over. **Not shown:** the log does not say why a worker
died. Railway's service events or the container's exit reason would.

### E6. `hosted1` rate limited, and it is the only provider for ordinary chat (observed and documented)

* First failure: `all 1 provider attempt(s) failed before streaming began (hosted1:rate_limited)`,
  after 43.8 s. Every later turn: `no provider satisfies this request's requirements`.
* Still refusing at 01:00, 11 minutes later. The router's own default cooldown is 30 s, so the
  provider must have named a longer reset (inferred; the header was not seen).
* `docs/deployment/control-plane.md` and `docs/plans/ergo-hosted-slot_plan.md` fence the other two
  providers to the Engineer (`POOLS=coder`, `WORKLOADS=engineer`: `hosted2` "not a general
  fallback", `claude1` the same). The live values were not read.
* The router benches a rate-limited provider until its reset and does not wait for it; with no other
  eligible provider the turn is refused (`quota.py`, `router.py`).
* `/health/ready` says healthy because it asks only for the model list.
* **Not known:** which of `hosted1`'s limits was hit (requests or tokens, a minute or a day), the
  provider's own figures, and when it resets. The owner can read them in the provider's dashboard.

### E7. Time to the first frame is not the problem (observed)

The first stream frame arrived within 0.3 to 0.7 s in every turn captured, so the gateway answers at once and
the stream then waits. This is why a slow turn looks like a hang to the person and not like an error.

## What this explains in the earlier runs (inferred)

* The fast turns (3 to 7 s) are a warm worker with a reranker that finished: retrieval 2 to 3 s plus
  a model answer of 1 to 4 s.
* Turns of about 10 to 20 s carry one reranker timeout, or a model load.
* Turns of about 30 to 37 s carry a cold start plus a timeout, or two or three timeouts (knowledge,
  memory and the evidence check each rerank).
* The `all_providers_failed` in run 2 were the same `hosted1` rate limit, brought on by sending turns
  one second apart.

## What the tests did to production

Disclosed because it matters to reading the above. From one throwaway account, over almost three
hours (22:06 to 01:00 UTC) I sent about 90 chat turns, including planned ones that run several model
calls each, and the harness ingested sample documents into the account.

* **Production logs show no `chat/stream` request from anyone else** in the window: the count per
  10 minutes is zero outside the test windows, and inside them it matches the turns I sent (4 at
  22:00; 13, 21 and 22 from 00:00 to 00:30, which is 56, the 20, 20 and 16 turns of the three runs;
  then 6 and 24), so no other user was served badly by it.
* The tests very likely **caused** the `hosted1` rate limit and the worker churn: one person at
  about 100 requests an hour reached the memory limit and a provider limit. That is itself a
  finding about headroom, and it also means the numbers in the earlier runs are partly the tests'
  own load, not the service at rest.
* **As of 01:00 ordinary chat still refuses.** Nothing here can lift that; the provider resets it.

## Not known, and what would close it

| Question | What would answer it |
|---|---|
| Why do workers die: out of memory, or something else? | Railway's service events and deployment crash reasons; the container's exit code |
| Which `hosted1` limit was hit, and when does it reset? | The provider's dashboard; `AURA_PROVIDER_HOSTED1_RPM/RPD/TPM/TPD` (values not readable from here) |
| What fills the first 15 s of a cold worker? | Stage timings per turn (`StageTiming`: `retrieval`, `memory`, `context`...), which are recorded but reachable only through the gated `/metrics` or an operator view |
| Is the cross-encoder simply too slow on this CPU? | Its scoring time per call on the production machine; the model is `cross-encoder/mmarco-mMiniLMv2-L12-H384-v1` |
| Qdrant: any part in this? | Nothing in the logs points at it (no Qdrant timeout was logged); its 30 s client timeout was a suspect I could not confirm |

## Options, for the owner to decide (nothing here was changed)

1. **Make a fresh worker warm before it serves.** Load the embedder and the reranker at startup, not
   on the first retrieval, so no user request pays for it; bake both models into the image and set
   `HF_HUB_OFFLINE=1` so a start makes no Hub calls (the logs show the unauthenticated warning on
   every load).
2. **Put a deadline on retrieval and move the reranker off the critical path.** A stage that is
   allowed to degrade (`empty_retrieval` exists as a reason) should not be allowed 10 s per call,
   three calls per turn. A shorter timeout, or reranking only when it is cheap, or a smaller model.
3. **Fix the memory.** Fewer workers, or one shared model service, or a bigger limit; the plateau at
   the limit suggests the current layout has no headroom.
4. **Give ordinary chat a second provider**, or make the router wait a short while for a reset
   instead of refusing, and make `/health/ready` report a benched provider.
5. **Measure it where it happens.** The Grafana account connected to this session holds no `aura_`
   metric, so AURA is not wired to it (`docs/deployment/observability.md` is "built, not proven").
6. **Keep load tests off the live provider's quota**, or run them against a stack of their own.
