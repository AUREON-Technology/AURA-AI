# Observability on Railway: Grafana Cloud (Phase R)

How to watch the Railway Control Plane (`api.aureon-ai.tech`) with a free Grafana Cloud stack:
metrics, alerts, traces, dashboards and uptime checks. Plus where backups, the real-model eval and
the load test fit in. The VPS stack has its own Prometheus, Alertmanager and Grafana
(`deploy/monitoring/`). Railway has none of that, which is why this file exists.

Owner decision 2026-11-17 (`docs/plans/runtime_feature_enablement_plan.md`, decision 6):
Grafana Cloud free tier, no self-hosted monitoring on Railway.

Status: **built, not proven.** Nothing here is evidence until the checklist at the end has been
run against production and its results recorded.

## 1. Metrics

The gateway serves Prometheus metrics at `/metrics`. In production it answers **404 unless the
scrape sends `Authorization: Bearer $AURA_METRICS_TOKEN`** (fail closed;
`aura_core/api/security_headers.py`).

1. Railway → the gateway service → Variables: set `AURA_METRICS_TOKEN` to a long random string.
2. Grafana Cloud → Connections → **Metrics Endpoint** → new scrape job:
   - **Scrape job name: `aura-gateway`, exactly.** `AuraGatewayDown` selects it. Grafana Cloud
     puts this name in the `scrape_job` label and generates its own `job` value
     (`integrations/metrics_endpoint/...`); the VPS Prometheus uses `job`.
   - URL: `https://api.aureon-ai.tech/metrics`
   - Authentication: Bearer, with the token from step 1.
   - Interval: 60 s.
3. Check it from a shell first:
   ```bash
   curl -sS -H "Authorization: Bearer $AURA_METRICS_TOKEN" https://api.aureon-ai.tech/metrics | grep -c '^aura_'
   ```
4. **If Grafana's *Test connection* fails** with "did not return a valid response", check the
   gateway log for `metrics scrape refused: ...` (one line per reason per minute, never the
   token). Observed live on 2026-11-22: reason `no Authorization header` with user-agent
   `grafanacloud`, for Bearer and Basic alike, which suggests the test sends no credentials until it is
   challenged and the deliberate 404 ends it (inferred, not yet shown to fix it). Try
   **`AURA_METRICS_CHALLENGE=true`**: a request with
   no `Authorization` header then gets `401` with `WWW-Authenticate: Bearer` (a wrong or malformed
   credential still gets 404, and without a configured token nothing changes). The cost is that
   anyone can tell the path exists; the metrics stay unreadable without the token. Leave it off
   anywhere the test is not needed.

**One scrape covers every worker.** Railway runs the image's `CMD` with `${AURA_WORKERS:-4}`
uvicorn workers. Since Phase R the `CMD` gives them one shared `PROMETHEUS_MULTIPROC_DIR`
(default `/tmp/aura-prometheus`), so a scrape adds up all workers. Before that, each scrape was
answered by one random worker from its own counters, and every `rate()` was meaningless.
`tests/unit/test_backend_image_user.py` pins it.

## 2. Alerts

The rule file is the VPS one, unchanged: `deploy/monitoring/alerts/aura.yml`. One source of truth.
Grafana Cloud's Prometheus (Mimir) accepts Prometheus rule groups. Load them with `mimirtool`.
The address, instance ID and a token with `rules:write` are on the stack's Prometheus details
page.

```bash
mimirtool rules load --address=https://prometheus-prod-<NN>-<region>.grafana.net \
  --id=<prometheus instance id> --key=<token> deploy/monitoring/alerts/aura.yml
```

Run it again whenever that file changes.

Rules that read metrics nothing on Railway exports never fire: there is no series, so there is
no alert. That covers the backup-sidecar rules (`AuraBackup*`, which watch the VPS sidecar;
Railway backups have their own heartbeat, §6) and `AuraDiskFilling` (node exporter). They stay
in the file for the VPS.

**Where notifications are configured.** These rules are loaded into the stack's ruler, so they
are data source-managed, and they notify through the stack's **hosted Alertmanager**. Grafana's
built-in Alertmanager (Alerting → Contact points) handles only Grafana-managed alerts: a contact
point there never receives these. Seen live on 2026-12-03: none of these rules' alerts was
delivered until the hosted Alertmanager had a receiver. The uptime checks' alerts are the
exception, and arrive by another route (§5).

The receiver is [Pushover](https://pushover.net) (a phone app, paid after a trial). To set it up:

1. Read `amInstanceUrl` and `amInstanceId` from `https://grafana.com/api/instances/<stack>`
   (signed in to grafana.com, or with an access policy token that has `stacks:read`).
2. Create an access policy token with `alerts:read` and `alerts:write`.
3. In Pushover, copy your user key and create an application for its API token. Install the app
   on the phone under the same account.
4. Run, from the repository root (Windows PowerShell):

   ```powershell
   & .\deploy\monitoring\set-pushover-receiver.ps1 -BaseUrl <amInstanceUrl> -InstanceId <amInstanceId>
   ```

   It asks for the three secrets at hidden prompts and does not print or store them. It replaces
   the **whole** Alertmanager configuration: if one exists, it saves a copy in your user folder
   (which may contain secrets) and continues only when you type `REPLACE`.

| `severity` | Pushover priority |
|---|---|
| `critical` | emergency: repeats each minute until acknowledged, for up to an hour (Pushover stops at 50 repeats) |
| `warning` | normal |
| `info` | quiet |

Alerts are grouped by name and dependency, and one that stays firing is sent again every 4 hours.
The hosted Alertmanager has no email receiver; only the uptime checks (§5) alert by email.

To see what the hosted Alertmanager holds (it asks for the token as the password):

```powershell
curl.exe -u <amInstanceId> <amInstanceUrl>/alertmanager/api/v2/alerts
```

After loading changed rules, alerts that were firing can clear until their `for` time has passed
again. Time from a new failure to the phone has not been measured: measure it with a temporary
always-firing rule and record it. Check delivery again after any change of Grafana plan.

**What the dependency alerts read.** The gateway exports `aura_dependency_up` when it is scraped:

- Postgres, Redis and Qdrant are pinged on every scrape (2 s each). `AuraDatabaseDown` holds
  2 minutes; Redis and Qdrant fall under `AuraDependencyDown` (5 minutes). None of this gates
  `/health/ready`.
- Model providers are probed about once per `AURA_METRICS_PROVIDER_PROBE_INTERVAL_S` (default
  60) across all workers: one health request per provider per interval, about 1,440 a day each.
  `0` turns probing off, and `AuraAllProvidersUnhealthy` then reads only what readiness calls
  last set. A provider set to passive health is not called.
- `hfspace` is probed on purpose: the production Space is always on
  (`inference-plane.md`), so a failing probe is a real outage.

`AuraGatewayDown` also fires when no AURA metrics arrive from the scrape job `aura-gateway` at
all, so a deleted or misnamed job raises it.

**The console tab** shows a rule group as differing from the repository after the file changes,
and lists groups Grafana still has that the file no longer does. It does not delete them.

## 3. Traces

Spans exist since Phase R. Before that, enabling tracing configured an exporter that nothing ever
sent to. A request produces:

| Span | Where | Attributes |
|---|---|---|
| `POST /api/v3/chat` (method + route template) | `api/http_metrics.py`, outermost middleware | `http.request.method`, `http.route`, `http.response.status_code`; error status on 5xx |
| `llm.generate` (one per provider attempt) | `ProviderRouter._observe_timing` | provider, model, pool, outcome, streamed, queue wait, TTFT, token counts |
| `aura.turn` (one per turn) | `AIKernel._record` | route, agent, strategy, outcome, error kind, provider, model, fallbacks, tokens, TTFT, degraded, tainted, retrieval strategy/count, per-stage durations |

**What spans never carry**: message or answer text, user/session/conversation ids, email, URL
or query string, client address, user agent. Spans leave for a third party.
`tests/unit/test_tracing_spans.py` sends a message containing a secret, a user id, a forwarded
client address and a user agent through `/chat`, then checks that none of them appears in any
span. `/health/*` and `/metrics` are not traced.

Railway variables:

```bash
AURA_TRACING_ENABLED=true
AURA_OTLP_ENDPOINT=https://otlp-gateway-prod-<region>.grafana.net/otlp/v1/traces   # full traces URL
OTEL_EXPORTER_OTLP_HEADERS=Authorization=Basic%20<base64 of "<instance id>:<token>">  # mark as secret
```

The OTLP endpoint, instance ID and a token with `traces:write` are on the stack's **OpenTelemetry**
page. The exporter reads `OTEL_EXPORTER_OTLP_HEADERS` itself, so the credential never enters
AURA's settings. Note the `%20`: header values in that variable are URL-encoded.

## 4. Dashboards

Import `deploy/monitoring/grafana/dashboards/{overview,quality,security}.json` (Dashboards → New →
Import). Each asks for its `DS_PROMETHEUS` datasource: pick the stack's Prometheus
(`grafanacloud-<stack>-prom`). Logs stay in Railway.

The console's overview shows a card per dashboard only when it has somewhere to link: set
`NEXT_PUBLIC_GRAFANA_BASE_URL` on the console service to the stack URL
(`https://<stack>.grafana.net`) and rebuild it, since the value is built in. The console is served
today at `https://console.aureon-ai.tech/console/`, until the Railway base path variables are
removed.

## 5. Uptime (Synthetic Monitoring)

Testing & synthetics → Synthetics → add two **HTTP** checks, from at least two probe locations:

| Check | URL | Frequency | Success when |
|---|---|---|---|
| Liveness | `https://api.aureon-ai.tech/health/live` | 1 min | status 200 |
| Readiness | `https://api.aureon-ai.tech/health/ready` | 5 min | status 200 and body matches `"healthy":\s*true` |

Alert on each with "fails from 2 locations for 3 runs". With per-check alerts, which count failed
runs over all locations, that is **3 failures in 15 minutes**. Timeout 10 s.

`/health/ready` stays 200 while a deploy's migration is ahead of the server still answering
(`checks.schema.detail` says "ahead"); a database *behind* the code is still a 503.

These alerts are Grafana-managed, so they go to the built-in Alertmanager's contact point (email
here), **not** to Pushover (§2). On 2026-12-03 the one in place, `ProbeFailedExecutionsTooHigh`,
had been emailing since 2026-11-24 and fired on a **single** failed run, which is noisier than the
setting above.

Readiness does not call the providers itself. Each gateway worker probes every active provider
in the background, first at startup and then every `AURA_READINESS_PROVIDER_REFRESH_S` (default
300), and `/health/ready` answers from the newest report; it probes on its own only when the report
is older than three intervals. Before this, every readiness call probed each provider live, and
after a deploy the first call per worker also opened each connection: the check took 2.5-3.0 s and
the 3 s synthetic timeout failed about once or twice a day (Dec 2026). The background probe costs
one health request per provider per worker per interval against Groq's and Cloudflare's daily
limits: about 1,150 a day each with 4 workers at 300 s, which is why the default is 300 s and not
60 s (about 5,760). It also calls the vision Space, which is
always on in production (`inference-plane.md`). A Space that is set to sleep needs the passive
health setting described there, or this probe keeps its GPU awake. `0` restores the live probe.

## 6. Backups

Railway Postgres, Redis and Qdrant Cloud are backed up by the Railway cron service described in
`docs/deployment/backups.md` (built 2026-11-17, PR #252). Prometheus cannot see a cron job, so it
reports through a dead man's switch (`BACKUP_HEARTBEAT_URL`, §3 of that file), not through §2
above. Then run the restore drill (§5 of that file) and commit its report. That is what GAP-028
asks for.

## 7. Real-model evaluation

Every quality number in the repo so far came from scripted providers (GAP-021). The real run
uses the agent suite through the real kernel against `hosted1`. The workflow
`.github/workflows/real-model-eval.yml` needs `secrets.AURA_HOSTED1_API_KEY` and working runners
(CB-44). Locally, from `aura_backend/`, with the production slot's settings:

```bash
export AURA_ENVIRONMENT=local AURA_JWT_SECRET=real-model-eval-only \
  AURA_LLM_PROVIDERS=hosted1 AURA_ALLOW_HOSTED_INFERENCE=true \
  AURA_PROVIDER_HOSTED1_KIND=openai_compatible \
  AURA_PROVIDER_HOSTED1_BASE_URL=https://api.groq.com/openai/v1 \
  AURA_PROVIDER_HOSTED1_MODEL=openai/gpt-oss-120b \
  AURA_PROVIDER_HOSTED1_API_KEY_ENV=AURA_PROVIDER_HOSTED1_API_KEY \
  AURA_PROVIDER_HOSTED1_API_KEY=<groq key> \
  AURA_PROVIDER_HOSTED1_MAX_DATA_CLASSIFICATION=sensitive \
  AURA_EMBEDDING_PROVIDER=sentence-transformers AURA_EMBEDDING_MODEL=BAAI/bge-small-en-v1.5 \
  AURA_EMBEDDING_DIMENSION=384
python -m evaluation.runner --suite agent_tasks --output real-model-eval-agent_tasks.json --max-turns 8 --timeout 120
```

Commit the JSON and a short Markdown summary under `docs/reports/`. The same harness then decides
plan items 0.5–0.6: rerun with `AURA_KNOWLEDGE_RETRIEVAL_STRATEGY=adaptive` and with
`AURA_KNOWLEDGE_RERANK_PROVIDER=cross_encoder`, and keep what wins. The vision run comes after
Phase I (`docs/deployment/inference-plane.md` §8).

## 8. Load test

`docs/guides/load-testing.md` is the procedure. On Railway:
- Point it at `https://api.aureon-ai.tech`. There is no nginx; uvicorn is the edge.
- Raise `AURA_RATE_LIMIT_USER_PER_MIN` / `_IP_PER_MIN` for the test window only, and record them
  with `--condition`.
- Run 1 → 10 → 25 users. Groq's free tier (30 requests/min, 8,000 tokens/min) with Cloudflare's
  allowance caps throughput long before 50 users. The report shows that ceiling; GAP-041 stays
  open.

## Checklist (record results in the PR / status file)

1. `curl` with the token returns `aura_` series; without the token it is a 404.
2. Grafana Cloud shows `up{scrape_job="aura-gateway"} == 1`, and `sum(aura_http_requests_total)` stays
   steady across scrapes instead of jumping between per-worker values.
3. `mimirtool rules list` shows the `aura-*` groups. Stopping the scrape for 5 min fires
   `AuraGatewayDown` to the phone (§2).
4. A chat turn produces one trace: `POST /api/v3/chat` with `llm.generate` and `aura.turn`
   beneath it, and nothing personal in any attribute.
5. Both synthetic checks are green. A deliberately wrong URL turns one red and alerts.
6. The backup heartbeat check is green after the first nightly run; the restore drill report is committed.
7. The real-model eval report is committed.
