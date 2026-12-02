# Grafana Monitor: gap and risk register

Date: 2026-12-02. Mode: DISCOVER. Code: `origin/main` at `5b9d868e`, the revision production
reports. The system map in `../2026-11-26/01-as-is-system-map.md` still applies; the changes since
`6756fbd6` are listed at the end.

The interview closed on 2026-12-03. Requirements are in `03-requirements-and-acceptance-criteria.md`,
and `06-requirement-traceability-and-test-matrix.md` maps them to these findings. Release blockers
(P1): F-01, F-02, F-03, F-07, F-17 and F-18; some sit under the P2 heading and were raised by a
later decision.

Status: `GAP` means shown by code, config or a live request. `UNVERIFIABLE` means the evidence
available cannot settle it.

## P1

### F-01. Nothing shows that a firing alert reaches a person

- **Status:** UNVERIFIABLE.
- **Evidence:** `docs/deployment/observability.md` section 2 says "Alerting, then Contact points"
  without naming an Alertmanager. The rules are loaded into the Mimir ruler (data source-managed).
  Grafana's documentation says the built-in Alertmanager "can only handle Grafana-managed
  alerts". The Monitoring tab reports rules, scrape, uptime and firing alerts, and nothing about
  contact points or delivery.
- **Impact:** an email added in the default place may never receive anything. A silent monitor
  looks the same as a healthy platform.
- **Fix:** name the Alertmanager in the runbook; show or test delivery from the console.
- **Verify:** fire a test alert and record that it arrived.

### F-02. The knowledge-freshness alerts report the wrong thing

- **Status:** GAP.
- **Evidence:** the nightly refresh runs in a Celery worker (`tasks.knowledge_refresh_task`, queue
  `learning`). Workers expose no metrics endpoint. The gateway registers
  `aura_refresh_last_success_timestamp_seconds` without labels, so a fresh process exports `0.0`
  (reproduced locally on `5b9d868e`, single and multiprocess mode). `AuraKnowledgeStale` is
  `time() - metric > 172800`, with no `> 0` guard.
- **Impact:** once scraping and rules are active the alert fires although nothing is known to be
  stale. A real failed refresh, and `AuraKnowledgeSourcesHeld`, are never seen. Only a manual
  `POST /admin/refresh` sets the values, in the one gateway process that ran it.
- **Fix:** have the worker leave its result in the shared cache and let the gateway read it at
  scrape time, as `v3.py` already does for billing and the model monitor; guard the rule.
- **Verify:** a test that a worker-written result appears in `/metrics`; a rule unit test.

### F-17. No alert watches the database, Redis or Qdrant (added 2026-12-03)

- **Decision:** D-004 requires the three alerts before release.
- **Status:** GAP.
- **Evidence:** `aura_dependency_up` is written in one place, `ProviderRouter.health()`, and only
  for model providers, so `AuraDependencyDown` cannot fire for a datastore. No rule in `aura.yml`
  names Postgres, Redis or Qdrant. Live `/health/ready` lists only the `blueprint` and `schema`
  checks.
- **Impact:** a datastore outage raises at most the 5xx or turn-error warnings, which need traffic
  and are not critical. Whether the synthetic readiness check would catch it is not verified, and
  that check is not known to exist.
- **Fix:** register datastore readiness checks and export them as dependency gauges with an alert.
- **Verify:** a test that a failing datastore check sets the gauge to 0.

### F-18. "All providers down" may not fire in time, or at all (added 2026-12-03)

- **Status:** GAP against D-006; behaviour inferred from code, not reproduced.
- **Evidence:** `AuraAllProvidersUnhealthy` is `sum(aura_provider_healthy) == 0` for 3 minutes.
  That gauge follows each circuit breaker only (`router.py`), so it moves only after real turns
  fail. It reads 1 in the half-open state, and `livemax` reports 1 if any worker's breaker is not
  open. Readiness probes update `aura_dependency_up`, not this gauge.
- **Impact:** with little traffic, a total provider outage may never raise this alert.
- **Fix:** base the alert on probed health shared between workers.
- **Verify:** a test that every provider failing its probe satisfies the rule's expression.

## P2

### F-03. Two critical alerts would fire as soon as monitoring is switched on

- **Severity:** raised to **P1** by D-003 (2026-12-03): every critical alert pushes to the phone.
- **Status:** GAP (live health), alert behaviour inferred from code.
- **Evidence:** `/health/ready` on 2026-11-26 and 2026-12-02 showed `hfspace` HTTP 503 and
  `hosted3` HTTP 405. `ProviderRouter.health()` sets `aura_dependency_up` to 0 for both, and
  `AuraDependencyDown` is `critical` after 5 minutes.
- **`hfspace`:** probing it is intended. `docs/deployment/inference-plane.md` records an always-on
  L4 (2026-11-18) and says not to set the passive probe, so the 503 is a real condition to act on.
- **`hosted3`:** HTTP 405 on the health path suggests the endpoint does not serve `GET /models`
  (`AURA_PROVIDER_<NAME>_HEALTH_PATH` exists for that). Not verified.
- **Also:** the gauge is set only by the worker that served a readiness call and is combined with
  `livemin`, so a recovered dependency can stay at 0 until every worker has been probed.
- **Fix:** restore or retire the Space; correct the `hosted3` health path; refresh the gauge on
  scrape.

### F-04. A missing scrape job silences "gateway down"

- **Status:** GAP for the missing rule; UNVERIFIABLE whether `up` exists.
- **Evidence:** `AuraGatewayDown` is `up{job="aura-gateway"} == 0`; no rule uses `absent()`. The
  Metrics Endpoint documentation says the job name becomes the `job` label and does not mention
  `up`.
- **Impact:** a deleted or misnamed job raises nothing. If the integration writes no `up` series,
  the alert can never fire and the tab always reads "not set up".
- **Fix:** add an `absent` rule; confirm `up` in Grafana Explore.

### F-05. The tab shows "not set up" when it could not read the status

- **Status:** GAP.
- **Evidence:** `control/monitoring.py` returns `scrape.state = "missing"` when the query fails;
  `en.ts` renders it "not set up". `test_a_query_that_cannot_run_is_reported_not_read_as_all_clear`
  asserts `missing`. An error banner is shown, and "firing" correctly reads as unknown.
- **Impact:** an operator may recreate a scrape job that is working.
- **Fix:** add an `unknown` state, and the same for the rule groups.

### F-06. "All loaded" ignores rule content

- **Status:** GAP.
- **Evidence:** `monitoring.py` compares group names only. `apply` never removes a group that left
  the file.
- **Impact:** after `aura.yml` changes, the tab still says all loaded while Grafana runs old rules.
- **Fix:** compare content or a stored hash; delete removed groups.

### F-07. The console's Grafana links lead nowhere on Railway

- **Severity:** raised to **P1** by D-005 (2026-12-03): the whole setup is in the first release.
- **Status:** GAP by default; deployed override UNVERIFIABLE.
- **Evidence:** `grafana-frame.tsx` defaults the base to `/grafana`; both `/grafana/d/aura-overview`
  and `/console/grafana/d/aura-overview` returned 404 on the console host. The Dockerfile allows
  `NEXT_PUBLIC_GRAFANA_BASE_URL`; whether Railway sets it was not checked. Dashboards must also be
  imported by hand, and nothing reports whether they were.
- **Fix:** set the stack URL, or hide the cards when no Grafana is configured.

### F-08. The VPS stack cannot scrape its own gateway

- **Status:** GAP in config; nothing run. Matters only if the VPS stays in scope.
- **Evidence:** `docker-compose.prod.yml` defaults the gateway to `production`, passes no
  `AURA_METRICS_TOKEN` and has no `env_file`; `prometheus.yml` leaves `authorization` as a comment.
  A production gateway without a token answers 404.
- **Also:** with neither a webhook nor SMTP variables set, Alertmanager starts with empty
  receivers and drops alerts silently.

## P3

| ID | Finding | Evidence |
|---|---|---|
| F-09 | `observability.md` sections 2 and 5 still say the Space uses the passive probe, contradicting `inference-plane.md` | both files |
| F-10 | The console is served under `/console` on Railway; its root returns 404. `CLAUDE.md` says root | live requests |
| F-11 | New drift gauges (ADR-052) have no alert rule or dashboard panel. `aura_model_monitor_report_age_seconds` exports `0.0` before any run, although its help text says "absent", so a staleness rule on it would read "fresh" | `metrics.py`, local probe |
| F-12 | `AuraEvalRegression` only sees evaluations run inside a gateway process | gauge writers |
| F-13 | Connecting Grafana checks only `stacks:read`; missing query or rule scopes appear later | `platform_verify.py` |
| F-14 | One overview request looks the stack up several times, each with a 20 s timeout | `grafana_cloud.py` |
| F-15 | The Alertmanager inhibit rule matches on equal `alertname`, which no two severities share | `alertmanager.yml` |
| F-16 | Gap register is stale: GAP-037's buckets now reach 600 s; GAP-036 says nothing is configured although a live Connect was recorded on 2026-11-22 | `metrics.py`, test docstring |

## What is sound

- `/metrics` fails closed; production answered 401 with a bearer challenge, so a token is set.
- Monitoring routes require SuperAdmin; apply also requires step-up, typed confirmation and the
  write cap, and is audited. The token is stored encrypted and not returned.
- Every metric the rules and dashboards query is registered, apart from the backup metrics, which
  the VPS backup script writes (checked on `6756fbd6`; the rules and dashboards are unchanged).
- The packaged rule file was byte-identical to `deploy/monitoring/alerts/aura.yml`.

## Not assessed

Anything inside Grafana Cloud (stack, scrape job, contact points, dashboards, synthetic checks,
traces), signed-in console screens, Railway variable values, any running VPS service.

## Changes since `6756fbd6`

`metrics.py` gained the two model-monitor gauges, `v3.py` reads that report from the shared cache
at scrape time, and the compose file gained push variables. Rules, dashboards, the Monitoring tab
and its engine are unchanged.
