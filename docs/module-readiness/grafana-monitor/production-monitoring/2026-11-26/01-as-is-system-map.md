# Grafana Monitor: as-is system map

Date: 2026-11-26. Mode: DISCOVER. Source: `main` at `6756fbd6` (clean tree), the revision
production reported in `/health/ready`.

## Scope under review

Watching the AURA platform in production with Grafana: collecting metrics, evaluating alert
rules, delivering alerts, showing dashboards, uptime checks and traces, and the console screens
that set this up and report its state. The primary target assumed here is **Railway plus Grafana
Cloud**, because that serves the production domain. The VPS stack is mapped as a second target.
Whether it stays in scope is an open question.

## Layers

| Layer | Path | Stack | Commands |
|---|---|---|---|
| Metrics and traces | `aura_backend/aura_core/observability/` | Python, prometheus_client, OpenTelemetry | `pytest` in `aura_backend` |
| Scrape endpoint | `api/security_headers.py`, `api/v3.py` (`/metrics`, `refresh_scrape_gauges`) | FastAPI | same |
| Monitoring control | `control/monitoring.py`, `adapters/grafana_cloud.py`, `adapters/alert_rules.py`, `api/admin_control.py` | Python | same |
| Console | `aura_admin/app/(console)/settings/monitoring/page.tsx`, `src/components/grafana-frame.tsx` | Next.js 15 | `npm run build`, `npm run lint`, `npm run test:e2e` |
| Rules and dashboards | `deploy/monitoring/alerts/aura.yml` (copied to `control/assets/aura-alerts.yml`), `deploy/monitoring/grafana/dashboards/*.json` | Prometheus, Grafana | none |
| VPS stack | `deploy/monitoring/`, `deploy/docker-compose.prod.yml` | Prometheus, Alertmanager, Grafana, Loki, Promtail, node-exporter | Compose |
| Background processes | `aura_backend/tasks.py`, `celery_app.py` | Celery workers and beat | none |

## Flows

### Metrics (Railway)

1. Gateway workers write to a shared `PROMETHEUS_MULTIPROC_DIR`.
2. `GET /metrics` requires `Authorization: Bearer $AURA_METRICS_TOKEN` and answers 404 otherwise.
   With `AURA_METRICS_CHALLENGE=true` a request with no header gets 401.
3. At scrape time the gateway refreshes billing, GPU and outbox gauges from storage.
4. A Grafana Cloud *Metrics Endpoint* job, created by hand, scrapes it.
5. Celery workers expose no metrics endpoint, so gauges they set are not collected.

### Alerts

1. The console tab's *Apply setup* posts each rule group to the stack's Mimir ruler, namespace
   `aura` (SuperAdmin, step-up, typed confirmation `grafana`, write cap, audit, change journal).
2. Mimir evaluates the rules.
3. Delivery depends on contact points configured by hand. Nothing in the repository or console
   checks them.

### Console status

`GET /api/v3/admin/control/monitoring` (SuperAdmin) returns the stack, which rule groups exist,
`up{job="aura-gateway"}`, `ALERTS{alertstate="firing"}` and the synthetic checks' 15-minute pass
rate, with a list of queries that failed.

### Manual steps that remain

Scrape job, two synthetic checks, contact points and notification policy, dashboard import (three
JSON files), OTLP trace variables.

### VPS

Prometheus scrapes `gateway:8000/metrics`, evaluates the same rule file and sends to
Alertmanager, whose receivers are filled at container start from a webhook or SMTP variables.
Grafana is provisioned from files and served at `/grafana/` behind the console session check.

## Live observations (unauthenticated GET requests, 2026-11-26)

| Request | Result |
|---|---|
| `api.aureon-ai.tech/health/live` | 200 |
| `api.aureon-ai.tech/health/ready` | `healthy: true`, revision `6756fbd6e549`, schema `0040`; `hosted1` and `claude1` healthy; `hfspace` HTTP 503 and `hosted3` HTTP 405, both probed live (no `"probe": "passive"`) |
| `api.aureon-ai.tech/metrics`, no header | 401 with `www-authenticate: Bearer` |
| `api.aureon-ai.tech/api/v3/admin/control/monitoring` | 401 |
| `console.aureon-ai.tech/` and `/settings/monitoring` | 404 |
| `console.aureon-ai.tech/console` | 307 to `/console/login` |
| `console.aureon-ai.tech/console/settings/monitoring` | 307 to `/console/login` |
| `console.aureon-ai.tech/grafana/d/aura-overview` | 404 |

Not observed: anything inside Grafana Cloud, any signed-in console page, any VPS service,
Railway variable values.

## Evidence confidence

| Area | Evidence inspected | Confidence | Follow-up |
|---|---|---|---|
| Console | Monitoring page, Grafana frame, Dockerfile, e2e specs | High for code; deployed build variables unknown | Signed-in check |
| Backend | Engine, adapter, routes, scrape middleware | High | none |
| Workers | Beat schedule, refresh pipeline, gauge definitions, local probe | High that the nightly refresh gauge is not exported by the gateway | Confirm in Grafana |
| Authorization | Route guards, step-up, confirmation | High (code and tests) | none |
| Grafana Cloud | Two documentation pages plus search results | Low | Owner checks in the stack |
| VPS | Compose, Prometheus and Alertmanager config | High for config; nothing run | Decide scope |
