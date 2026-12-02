# Grafana Monitoring Code Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development
> (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use
> checkbox (`- [ ]`) syntax for tracking. **Not approved for implementation yet.**

**Goal:** Make AURA's alerts and console monitoring screens tell the truth on Railway with Grafana
Cloud.

**Architecture:** The gateway is the only process Grafana scrapes, so every fact an alert needs is
read or probed by the gateway at scrape time, using the shared cache for anything a worker or
another gateway process knows (the pattern `v3.py` already uses for billing and the model
monitor). Console changes are read-only status improvements.

**Tech Stack:** Python 3.11, FastAPI, prometheus_client, pytest; Next.js 15, Playwright.

**Spec:** `03-requirements-and-acceptance-criteria.md` (this folder), with
`04-gap-and-risk-register.md` and `02-business-interview-and-decisions.md`.

Covers F-02, F-04, F-05, F-06, F-07, F-09, F-17, F-18 and the stale-gauge part of F-03. Does not
cover Grafana or Railway setup (WP-4), provider repair (WP-5) or the production proof (WP-6) in
`05-implementation-plan.md`. F-11 and F-12 stay after launch.

## Global Constraints

- Branch from `origin/main` (`5b9d868e` when written). Local `main` was 158 commits behind it.
- Commit the report folder first; it is untracked, so a new worktree would not have it.
- `deploy/monitoring/alerts/aura.yml` and `aura_backend/aura_core/control/assets/aura-alerts.yml`
  stay byte-identical. Edit the first, copy it over the second.
- Existing `severity` values do not change (D-003). New critical rules push to the phone.
- Total outage within 5 minutes (D-006): interval plus rule hold must fit.
- Keep six rule groups; alert names stay unique.
- No new gauge or check may gate `/health/ready`.
- A scrape must answer within 10 s even with every dependency hanging (NFR-002).
- Metric labels carry no identifiers; `dependency` is `provider:<slot>`, `postgres`, `redis` or
  `qdrant`.
- Engines import `domain` and `ports` only. Console strings exist in `en.ts` and `ar.ts`.
- Backend commands run in `aura_backend` with `PYTHONUTF8=1` and `TMP`/`TEMP` on `E:`.

## Decisions to confirm when approving this plan

1. **Provider probing costs calls.** The gateway probes each provider every 60 s (about 1,440
   health requests per provider per day), set by `AURA_METRICS_PROVIDER_PROBE_INTERVAL_S`; `0`
   turns it off. Without it, "all providers down" cannot meet 5 minutes.
2. **Two rules change meaning:** `AuraAllProvidersUnhealthy` reads probed health, not circuit
   breakers; `AuraGatewayDown` also fires when the metrics are absent.
3. **Rule groups removed from the repository are listed, not deleted** from Grafana.

## Review Focus

1. Redis is down: the scrape still answers and providers are not probed on every scrape (Task 3).
2. Every dependency hangs at once: the scrape answers within 10 s (Task 3).
3. Fresh deploy, nothing has run yet: no knowledge or datastore alert fires from a zero (Tasks 1,
   2).
4. Grafana returns `for: 36h` as `1d12h`: the group reads current, not outdated (Task 5).
5. A datastore this deployment does not use is never reported down (Task 2).

---

### Task 1: The nightly refresh result reaches the gateway (F-02)

**Files:**
- Create: `aura_backend/aura_core/learning/refresh_state.py`
- Modify: `aura_core/learning/knowledge_refresh.py` (`__init__`, `run`), `aura_core/container.py`
  (pipeline construction), `aura_core/observability/metrics.py`, `aura_core/api/v3.py`
  (`refresh_scrape_gauges`), both rule files
- Test: `aura_backend/tests/unit/test_monitoring_signals.py` (new)

**Interfaces — produces:**
- `REFRESH_STATE_KEY = "aura:refresh:state:v1"`, TTL 30 days
- `async record_attempt(cache, *, at: float) -> None`
- `async record_result(cache, *, at: float, succeeded: bool, held: int) -> None`
- `async last_state(cache) -> dict | None` with `last_attempt`, `last_success`, `held`
- `KnowledgeRefreshPipeline(..., state_cache=None)`
- `Metrics.set_refresh_state(*, last_attempt: float, last_success: float, held: int)`
- Gauge `aura_refresh_last_attempt_timestamp_seconds`

- [ ] **Step 1: Write the failing tests**

```python
async def test_a_workers_refresh_result_is_exported_by_the_gateway(container):
    await record_attempt(container.cache_backend, at=1000.0)
    await record_result(container.cache_backend, at=2000.0, succeeded=True, held=2)
    await refresh_scrape_gauges(container)
    value = container.metrics.registry.get_sample_value
    assert value("aura_refresh_last_attempt_timestamp_seconds") == 1000.0
    assert value("aura_refresh_last_success_timestamp_seconds") == 2000.0
    assert value("aura_refresh_sources_held") == 2

async def test_a_failed_run_keeps_the_earlier_success(container):
    await record_result(container.cache_backend, at=10.0, succeeded=True, held=0)
    await record_result(container.cache_backend, at=20.0, succeeded=False, held=0)
    assert (await last_state(container.cache_backend))["last_success"] == 10.0

async def test_a_real_run_is_recorded_and_a_dry_run_is_not(container):
    await container.refresh_pipeline.run(dry_run=True)
    assert await last_state(container.cache_backend) is None
    await container.refresh_pipeline.run()
    state = await last_state(container.cache_backend)
    assert state["last_success"] >= state["last_attempt"] > 0

def test_the_stale_rule_is_silent_until_a_refresh_was_attempted():
    assert _rule("AuraKnowledgeStale")["expr"].strip() == (
        "(aura_refresh_last_attempt_timestamp_seconds > 0) "
        "and (time() - aura_refresh_last_success_timestamp_seconds > 172800)")
```

`_rule(name)` is a helper in this file that loads `deploy/monitoring/alerts/aura.yml` and returns
the rule with that `alert`. Each test needs an empty cache; use a fresh `container`.

- [ ] **Step 2: Run** `pytest tests/unit/test_monitoring_signals.py -v`. Expected: FAIL, module
  `refresh_state` not found.
- [ ] **Step 3: Implement.** `refresh_state` follows `learning/model_monitor.last_report` (JSON
  bytes; unreadable reads as `None`). `run` records the attempt before any work and the result on
  both return paths, including "no sources"; dry runs record nothing; a cache error is logged and
  never fails the run. The scrape reads the state with `SCRAPE_REFRESH_TIMEOUT_S`.
- [ ] **Step 4:** Set `multiprocess_mode="livemostrecent"` on `refresh_last_success_timestamp`,
  `refresh_last_attempt_timestamp`, `refresh_sources_held` and `knowledge_index_mismatch`.
- [ ] **Step 5:** Change the rule, copy the file, run
  `pytest tests/unit/test_monitoring_signals.py tests/unit/test_control_monitoring.py tests/unit/test_gpu_pools_and_monitoring.py tests/integration/test_learning_pipeline.py`.
  Expected: PASS. `_observe` keeps its current metric calls, which
  `test_learning_pipeline.py` asserts; the cache write is separate and skipped when
  `state_cache` is `None`.
- [ ] **Step 6: Commit** `fix(monitoring): export the worker's knowledge refresh result`

### Task 2: Datastores are watched (F-17, D-004)

**Files:**
- Create: `aura_backend/aura_core/api/scrape_health.py`
- Modify: `api/v3.py` (`refresh_scrape_gauges`), `metrics.py` (`dependency_up` mode), both rule
  files
- Test: `tests/unit/test_monitoring_signals.py`

**Interfaces — produces:**
- `DATASTORE_TIMEOUT_S = 2.0`
- `datastore_pings(container) -> Mapping[str, Callable[[], Awaitable[bool]]]`: `postgres` when
  `container._pg_pool` exists, `redis` when `infrastructure.cache_backend == "redis"`, `qdrant`
  when `vector_backend == "qdrant"`; each uses the adapter's existing `ping()`
- `async refresh_datastore_gauges(container) -> None`, pings run concurrently

- [ ] **Step 1: Write the failing tests**

```python
async def test_an_unreachable_datastore_reads_zero(container, monkeypatch):
    async def down(): return False
    async def boom(): raise RuntimeError("unreachable")
    async def up(): return True
    monkeypatch.setattr(scrape_health, "datastore_pings",
                        lambda c: {"postgres": down, "redis": boom, "qdrant": up})
    await scrape_health.refresh_datastore_gauges(container)
    assert [_dependency(container, d) for d in ("postgres", "redis", "qdrant")] == [0, 0, 1]

async def test_a_hanging_datastore_reads_zero_quickly(container, monkeypatch):
    async def hang(): await asyncio.sleep(60); return True
    monkeypatch.setattr(scrape_health, "datastore_pings", lambda c: {"postgres": hang, "redis": hang})
    monkeypatch.setattr(scrape_health, "DATASTORE_TIMEOUT_S", 0.05)
    await asyncio.wait_for(scrape_health.refresh_datastore_gauges(container), timeout=1.0)
    assert _dependency(container, "postgres") == 0

def test_an_unused_datastore_is_not_checked(container):
    assert dict(scrape_health.datastore_pings(container)) == {}

def test_the_datastore_rules():
    database = _rule("AuraDatabaseDown")
    assert database["expr"].strip() == 'aura_dependency_up{dependency="postgres"} == 0'
    assert (database["for"], database["labels"]["severity"]) == ("2m", "critical")
    assert _rule("AuraDependencyDown")["expr"].strip() == 'aura_dependency_up{dependency!="postgres"} == 0'
```

`_dependency(container, name)` returns
`container.metrics.registry.get_sample_value("aura_dependency_up", {"dependency": name})`.

- [ ] **Step 2: Run** the file. Expected: FAIL, `scrape_health` not found.
- [ ] **Step 3: Implement** the module and call it from `refresh_scrape_gauges`. Set
  `dependency_up` to `livemostrecent`.
- [ ] **Step 4:** Add `AuraDatabaseDown` to group `aura-infrastructure` with `summary` and
  `description` annotations, narrow `AuraDependencyDown`, copy the file.
- [ ] **Step 5: Run** the three test files from Task 1 step 5 and `tests/architecture`. Expected:
  PASS.
- [ ] **Step 6: Commit** `feat(monitoring): alert when Postgres, Redis or Qdrant is unreachable`

### Task 3: Provider health is probed and shared (F-18, F-03)

**Files:**
- Modify: `api/scrape_health.py`, `config/settings.py` (`ObservabilitySettings`), `api/v3.py`,
  both rule files, `deploy/.env.example`
- Test: `tests/unit/test_monitoring_signals.py`

**Interfaces:**
- Consumes: `scrape_health` from Task 2, `ProviderRouter.health()`
- Produces: `ObservabilitySettings.metrics_provider_probe_interval_s: float = 60.0`
  (`AURA_METRICS_PROVIDER_PROBE_INTERVAL_S`); `PROVIDER_HEALTH_KEY =
  "aura:metrics:provider-health:v1"`; `PROBE_WAIT_S = 5.0`;
  `async refresh_provider_gauges(container) -> None`

- [ ] **Step 1: Write the failing tests**

```python
async def test_providers_are_probed_once_per_interval(container, monkeypatch):
    calls = _stub_router_health(container, monkeypatch, {"a": False, "b": False})
    await scrape_health.refresh_provider_gauges(container)
    await scrape_health.refresh_provider_gauges(container)
    assert len(calls) == 1
    assert [_dependency(container, f"provider:{n}") for n in "ab"] == [0, 0]

async def test_an_interval_of_zero_never_probes(container, monkeypatch):
    calls = _stub_router_health(container, monkeypatch, {"a": True})
    monkeypatch.setattr(scrape_health, "_interval", lambda c: 0.0)
    await scrape_health.refresh_provider_gauges(container)
    assert calls == []

async def test_a_dead_cache_does_not_probe_on_every_scrape(container, monkeypatch):
    calls = _stub_router_health(container, monkeypatch, {"a": True})
    _break_cache(container, monkeypatch)   # get and set raise
    await scrape_health.refresh_provider_gauges(container)
    await scrape_health.refresh_provider_gauges(container)
    assert len(calls) == 1

async def test_a_scrape_answers_when_everything_hangs(container, monkeypatch):
    _hang_everything(container, monkeypatch)  # cache get/set, datastore pings, router.health, outbox stats
    await asyncio.wait_for(refresh_scrape_gauges(container), timeout=10.0)

def test_the_all_providers_rule_reads_probed_health():
    rule = _rule("AuraAllProvidersUnhealthy")
    assert rule["expr"].strip() == 'sum(aura_dependency_up{dependency=~"provider:.+"}) == 0'
    assert rule["for"] == "2m"
```

`_stub_router_health(container, monkeypatch, healthy)` replaces `container.router.health` with a
coroutine returning `{name: {"healthy": flag}}` and returns the list it appends to on each call.
`_interval(container)` reads the setting. Use a fresh container per test so the in-process guard
does not carry over.

- [ ] **Step 2: Run.** Expected: FAIL, `refresh_provider_gauges` not defined.
- [ ] **Step 3: Implement.** Use the shared state if younger than the interval; else this
  process's own last probe if younger; else probe. Wait up to `PROBE_WAIT_S` with the task
  shielded so a slow probe still finishes and publishes. Gauges are set from whatever state is
  current; with no state, set nothing. `router.health()` already skips calls for passive providers.
- [ ] **Step 4:** Make `refresh_scrape_gauges` run its independent reads concurrently
  (`asyncio.gather`), each keeping its own timeout and error handling, so the worst case is the
  longest read rather than their sum.
- [ ] **Step 5:** Change the rule (keep name and severity), copy the file, document the variable
  in `.env.example`.
- [ ] **Step 6: Run** `pytest tests/unit tests/architecture -k "monitor or metrics or control or settings or gpu or billing"`.
  Expected: PASS.
- [ ] **Step 7: Commit** `fix(monitoring): base provider alerts on probed, shared health`

### Task 4: Losing the metrics alerts (F-04, FR-002)

**Files:** Modify both rule files. Test: `tests/unit/test_monitoring_signals.py`

- [ ] **Step 1: Write the tests**

```python
def test_losing_the_metrics_alerts_even_without_an_up_series():
    rule = _rule("AuraGatewayDown")
    assert rule["expr"].strip() == (
        'up{job="aura-gateway"} == 0 or absent(aura_billing_enabled{job="aura-gateway"})')
    assert rule["for"] == "2m"

def test_the_presence_metric_is_always_exported():
    text = Metrics().render()
    text = text.decode() if isinstance(text, bytes) else text
    assert any(line.startswith("aura_billing_enabled ") for line in text.splitlines())
```

- [ ] **Step 2: Run.** Expected: the first fails on the expression, the second passes.
- [ ] **Step 3:** Change the rule, add to its description that it also covers a missing scrape
  job, copy the file.
- [ ] **Step 4: Run** the three test files. Expected: PASS.
- [ ] **Step 5: Commit** `fix(monitoring): alert when gateway metrics are missing`

### Task 5: The gateway reports unknown and outdated honestly (F-05, F-06)

**Files:**
- Modify: `ports/control_plane.py` (`ObservabilityStack.rule_groups`),
  `adapters/grafana_cloud.py` (both implementations), `control/monitoring.py`
- Test: `tests/unit/test_control_monitoring.py`

**Interfaces — produces:**
- `async rule_groups(namespace) -> Mapping[str, Mapping[str, Any]]` (name to group)
- Overview JSON: `rules.groups[] = {name, rules, loaded, state}` with `state` one of `current`,
  `outdated`, `missing`, `unknown`; `loaded` is true for `current` and `outdated`;
  `rules.all_loaded` true only when all are `current`; `rules.extra: string[]`;
  `scrape.state` gains `unknown`
- `same_rules(local, remote) -> bool` in `control/monitoring.py`

- [ ] **Step 1: Write the failing tests** (the first in `TestMonitoring`)

```python
async def test_a_changed_rule_reads_as_outdated(self):
    container = _container()
    await _connect(container, Platform.GRAFANA, "https://aurastack.grafana.net")
    await container.monitoring.apply(actor=ROOT, confirm="grafana")
    container.grafana_api.groups["aura"]["aura-availability"] = {
        "name": "aura-availability", "rules": [{"alert": "X", "expr": "vector(1)"}]}
    container.grafana_api.groups["aura"]["aura-old"] = {"name": "aura-old", "rules": []}
    rules = (await container.monitoring.overview(public_url="https://gw"))["rules"]
    assert {g["name"]: g["state"] for g in rules["groups"]}["aura-availability"] == "outdated"
    assert rules["all_loaded"] is False and rules["extra"] == ["aura-old"]

def test_the_same_duration_written_differently_is_current(self):
    local = {"name": "g", "rules": [{"alert": "A", "expr": "up ==  0", "for": "36h",
                                     "labels": {"severity": "warning"}}]}
    remote = {"name": "g", "rules": [{"alert": "A", "expr": "up == 0\n", "for": "1d12h",
                                      "labels": {"severity": "warning"}}]}
    assert same_rules(local, remote) is True
```

Also change `test_a_query_that_cannot_run_is_reported_not_read_as_all_clear` to expect
`scrape["state"] == "unknown"`, and add a case where `rule_groups` raises and every group's
`state` is `unknown`.

- [ ] **Step 2: Run** `pytest tests/unit/test_control_monitoring.py -v`. Expected: FAIL on
  `state` and `same_rules`.
- [ ] **Step 3: Implement.** `same_rules` compares, in order, `alert`, whitespace-collapsed
  `expr`, `for` in seconds (units `d h m s`) and `labels`.
- [ ] **Step 4: Run** the file and `tests/unit/test_control_center.py`. Expected: PASS.
- [ ] **Step 5: Commit** `fix(control): show unknown and outdated monitoring state`

### Task 6: The console shows those states and only working links (F-05, F-06, F-07)

**Files:**
- Create: `aura_admin/src/lib/grafana.ts`, `aura_admin/tests/e2e/grafana-links.spec.ts`
- Modify: `src/components/grafana-frame.tsx`, `app/(console)/settings/monitoring/page.tsx`,
  `src/lib/control.ts` (`MonitoringOverview`), `src/lib/i18n/en.ts`, `ar.ts`,
  `tests/e2e/mock-gateway.mjs`, `tests/e2e/control-center.spec.ts`

**Interfaces:**
- Consumes: the JSON shape from Task 5
- Produces: `grafanaHref(uid: string, env: { embed?: string; base?: string }): string | null`

- [ ] **Step 1: Write the failing test** (`grafana-links.spec.ts`)

```ts
test("a Grafana link exists only when Grafana is reachable from here", () => {
  expect(grafanaHref("aura-overview", {})).toBeNull();
  expect(grafanaHref("aura-overview", { embed: "1" })).toBe("/grafana/d/aura-overview?orgId=1&kiosk");
  expect(grafanaHref("aura-overview", { base: "https://s.grafana.net/" }))
    .toBe("https://s.grafana.net/d/aura-overview?orgId=1&kiosk");
});
```

Add to `control-center.spec.ts`: an unreadable scrape shows `scrape-state` with text `unknown`; an
outdated group's row contains `differs from the repository`.

- [ ] **Step 2: Run** `npx playwright test grafana-links.spec.ts control-center.spec.ts -g "Grafana|Monitoring"`.
  Expected: FAIL.
- [ ] **Step 3: Implement.** `GrafanaFrame` returns `null` when `grafanaHref` does, passing
  `process.env.NEXT_PUBLIC_GRAFANA_EMBED` and `process.env.NEXT_PUBLIC_GRAFANA_BASE_URL`
  literally so Next inlines them.
- [ ] **Step 4:** Add the strings:

| Key | en | ar |
|---|---|---|
| `settings.monitoring.scrape.unknown` | unknown | غير معروف |
| `settings.monitoring.rule.outdated` | differs from the repository | مختلف عن نسخة المستودع |
| `settings.monitoring.rule.unknown` | unknown | غير معروف |
| `settings.monitoring.extra` | Groups in Grafana that the repository no longer has: {names} | مجموعات في Grafana مابقتش موجودة في المستودع: {names} |

- [ ] **Step 5: Run** `npm run lint`, `npm run build`, `npm run test:e2e`. Expected: all pass.
- [ ] **Step 6: Commit** `fix(console): honest monitoring states and Grafana links`

### Task 7: The runbook matches the code (F-09, OPS-001)

**Files:** Modify `docs/deployment/observability.md`

- [ ] **Step 1:** Remove the passive-probe claims in sections 2 and 5 (point to
  `inference-plane.md`); remove the section 4 sentence about Loki trace links (the three dashboard
  files contain no Loki reference).
- [ ] **Step 2:** Document the probe variable and its call cost, the datastore rules, the
  missing-metrics behaviour, `NEXT_PUBLIC_GRAFANA_BASE_URL` (needs a console rebuild) and where
  the console is served today (`https://console.aureon-ai.tech/console/`, until the Railway path
  variables are removed; F-10).
- [ ] **Step 3:** Under Alerts, say that these rules are ruler-managed and that the Alertmanager
  for their contact points is confirmed by S-1; do not name one before that.
- [ ] **Step 4: Run** `grep -n -i "passive\|loki" docs/deployment/observability.md`. Expected: no
  line claims the Space is passive or that dashboards link to Loki.
- [ ] **Step 5: Commit** `docs: correct the Railway observability runbook`

---

## Before merge

- Full `pytest` and the legacy `unittest` suite, compared with a baseline on `origin/main` by
  failure names (this host has known Windows failures).
- State that CI may not run (CB-44) if it does not, and note that a merge to `main` deploys.
- After deploy and before applying rules, check `/health/ready` and that `/metrics` returns
  `aura_dependency_up` series. Applying rules is WP-4 and needs the owner's go-ahead.

## Not verifiable by these tests

Whether Grafana's ruler accepts the new expressions and returns rules in the compared shape,
whether the scrape job labels series `job="aura-gateway"`, and the real detection times. WP-6
settles them.
