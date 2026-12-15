# ADR-075 — One gateway replica until its per-process state is shared

**Status:** Proposed 2026-12-10. Detection is **built and TESTED locally** (not CI-run, not deployed). · **Amends:** nothing · **Reads with:** ADR-040 (background sub-tasks), ADR-043 (agent task queue), ADR-061 (per-user tool concurrency), ADR-074 (background plane) · **Source:** `docs/reports/AURA_ARCHITECTURE_EVALUATION_2026-12-10.md` §4.2, R4 and R6.

## Problem

The gateway (`AURA-AI` on Railway) keeps state that lives in one process and is not shared with
other replicas:

| Per process | Where | What a second replica does to it |
| --- | --- | --- |
| Agent task execution (ADR-043; records are shared, execution is not; fleet queue limits only with `AURA_AGENT_TASKS_SHARED_LIMITS`, KAN-195) | `tasks/queue.py` | A running task dies with its replica; without KAN-195's flag the queue limits double |
| Background sub-task execution (ADR-040; the global cap is fleet-wide by default, KAN-193) | `agents/tasks.py` | Lost when the replica that ran them restarts |
| LLM admission. Each group's cap is divided by `AURA_LLM_ADMISSION_PROCESSES`, the worker count (FSA-025), not the replica count | `llm/admission.py`; `llm/registry.py` | The cap on the model server doubles |
| Per-user tool share, extraction daily cap, sandbox test slots, dev-server ports, sandbox boot lock | ADR-061; `tools/extract.py`; `tools/open_exec.py`; `adapters/railway_sandbox.py` | Each cap doubles |
| BM25 lexical index, built at boot | `knowledge/engine.py` | Replicas can rank differently until both rebuild |
| Ingest dedup locks | `knowledge/engine.py` | Two replicas can ingest the same document at once |
| Legacy auth throttles (no Redis path) | `api/v2/auth.py`, `api/me.py` | Login and password limits double |

Inside one replica, the caps that are neither divided nor shared are multiplied by the uvicorn
worker count (4). The LLM cap is divided across workers and the sub-task cap is shared, but
neither counts replicas. A replica count is a number in a dashboard, and nothing would notice if
it changed.

## Decision

1. **The gateway runs as exactly one replica** until the exit criteria below are met. Scale it
   vertically (more workers or a larger instance), not horizontally.
2. **A second replica is detected, not refused.**
   - Each replica holds a lease in the shared cache, `gateway:replica:lease`, under its own id. The
     id is `AURA_REPLICA_ID`, falling back to `RAILWAY_REPLICA_ID`, `FLY_MACHINE_ID`, `HOSTNAME`,
     then the host name.
   - The lease has a 180 s TTL and is refreshed by every scrape and readiness call
     (`aura_core/observability/replicas.py`).
   - A replica that finds another's live lease reports `replicas.single: false` in `/health/ready`
     and sets `aura_gateway_replica_conflict` to 1. The ids stay out of the public payload.
   - It keeps serving. Refusing would make every rolling deploy, which overlaps two replicas
     briefly, an outage.
3. **`AuraGatewayMultipleReplicas`** fires when the conflict persists for 15 minutes:
   `max(max_over_time(...[5m])) == 1` for 15m, because a scrape lands on either replica and only
   the newer one sees the other. A deploy overlap is far shorter than that.

## Options considered

| | A: Detect and alert (chosen) | B: Refuse to start | C: Document only |
| --- | --- | --- | --- |
| Complexity | Low: one lease, one gauge, one rule | Low | None |
| Risk | Needs scraping to refresh the lease; where nothing scrapes, nothing is detected | Every rolling deploy fails or waits out the TTL | The constraint is forgotten at the next scale-out |
| Effect | The operator learns within about 20 minutes | Hard stop, including during deploys | None |

B is the stronger guarantee, but it fails the ordinary case (a deploy) to prevent a rare one. C is
what existed before.

## Consequences

**What becomes easier:**
- A scale-out is visible, together with the reason it is unsafe.

**What becomes harder:**
- Nothing at runtime.
- The constraint caps throughput at one instance's size until it is lifted.

**What to revisit:**
- Whether Railway's deploy overlap stays well under 15 minutes.
- Whether the lease should also be refreshed from a background task, so a replica that nothing
  scrapes is still seen.

## Exit criteria (lift the constraint)

All of the following, each with a test that runs two processes against one Redis:

1. LLM admission slots shared through the cache across processes and replicas, not divided
   statically (`llm/admission.py`). **Built (R6), off by default:** with `AURA_LLM_ADMISSION_SHARED=true`
   and a Redis cache, each group's declared cap becomes fleet-wide slot leases (60 s TTL, a
   per-process pump, fail-open to the divided share). Tests: `tests/unit/test_llm_admission_shared.py`.
   Not yet proven: it has not run against a real Redis with several processes.
2. Agent tasks executed from a durable queue (a Postgres table with `SKIP LOCKED` and leases, the
   outbox's pattern), so a task survives its replica.
3. The per-user and per-feature caps listed above moved onto the cache port.
4. The legacy auth throttles moved onto the cache port.
5. The BM25 index rebuilt on an index-version bump rather than per process.

Then supersede this ADR and remove the lease, gauge and alert.

## Action items

1. [x] Lease, readiness block, gauge and alert. *(Built: `observability/replicas.py`,
       `api/v3.replica_readiness`, `ReleaseSettings.replica_id`, `AuraGatewayMultipleReplicas` in
       both rule files. Tests: `tests/unit/test_single_replica.py`.)*
2. [ ] Owner: confirm the `AURA-AI` service is at one replica, and that Grafana Cloud scrapes it
       every 60 s (otherwise the lease lapses between scrapes).
3. [ ] Exit criteria 1–5: evaluation R6. Criterion 1 is built, behind a flag.
4. [ ] Owner: set `AURA_LLM_ADMISSION_SHARED=true` on `AURA-AI`, keeping `AURA_LLM_ADMISSION_PROCESSES`
       as the fallback share, and watch `aura_llm_admission_total{outcome="shared_unavailable"}`.
