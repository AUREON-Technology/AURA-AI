# Grafana Alert Delivery Implementation Plan

**Status (2026-12-03):** Route B done; the owner confirmed alerts on the phone. Route A was not
needed. Still open: Task B2 closes with this change; the 5 minute limit is unmeasured. Stack
identifiers are left out because this repository is public.

> **For agentic workers:** execute task by task (executing-plans). This repository has no `bd`
> tracker, so the checkboxes are the record.

**Goal:** a critical AURA alert reaches the owner within 5 minutes.

**Architecture:** two routes. Route B keeps the rules where they are and configures the stack's
hosted (Mimir) Alertmanager. Route A turns the rules into Grafana-managed rules, which the
existing email contact point already handles. Gate 0 chooses between them.

**Tech stack:** Grafana Cloud stack `<stack>`, FastAPI gateway (`aura_core/control`),
Next.js console.

## Global Constraints

- "Apply setup" was blocked until PR #348 was merged and deployed. **Met 2026-12-03:** the live
  `/health/ready` reports release `b151d3d63aec`, the merge of #348.
- No token or secret in the repository, in chat, or in a log. The owner types every credential.
- `domain`/`ports` stay stdlib only; vendor SDKs are imported inside functions.
- Alert rules have one source: `deploy/monitoring/alerts/aura.yml`, packaged as
  `aura_core/control/assets/aura-alerts.yml`.

## Where things stood before this work (2026-12-03)

- No alert from the AURA rules is delivered: they are data source-managed, and the only contact
  point is in Grafana's built-in Alertmanager. (Corrected later that day: the uptime checks' own
  alerts are Grafana-managed and had been reaching that email contact point all along.)
- **The console's `glc_` token cannot call Grafana's own API.** Grafana: access policies "do not
  authorize access to the Grafana instance HTTP API". Route A therefore needs a second, `glsa_`,
  credential. This was not known when moving the rules was first recommended.
- Grafana Cloud documents a second Alertmanager beside the built-in one. Whether this stack's
  rules already feed it is **not verified**.
- Imported rules default to staying quiet when a query errors, and add a 1 minute query offset.

## Route comparison

| | Route B: hosted Alertmanager | Route A: Grafana-managed rules |
|---|---|---|
| Code | none | adapter, credential, console card, firing list |
| New credential | an access policy with `alerts:read`/`alerts:write` (not verified to suffice) | service account token with rule write rights, stored by the gateway |
| Phone push | Telegram or Pushover receiver (support on the hosted Alertmanager not confirmed; `mimirtool alertmanager load` will refuse what it cannot take) | new contact point in Grafana |
| Email | probably needs your own SMTP server (docs do not settle it) | works with the existing contact point |
| Risk | route may be unavailable on this stack | more moving parts; quiet-on-error default must be overridden |

**Recommendation: Route B if Gate 0 passes, otherwise Route A.**

## Gate 0: read-only check (owner signs in, nothing is changed)

- [x] Sign in to `https://<stack>.grafana.net`.
- [x] In data source `grafanacloud-usage`, read the Alertmanager counters.
- [x] Read the stack's Alertmanager fields from grafana.com.
- [x] Pass when the stack has a hosted Alertmanager and it holds the alerts that are firing.
      **PASSED:** the owner ran the test below and reports that it lists the AURA alerts
      (owner-reported; the output was not seen here). **Route B applies; Route A is not needed.**

**Result (2026-12-03, read-only):**

| Item | Observed |
|---|---|
| Hosted Alertmanager | `amInstanceStatus` active, name `<stack>-alerts` |
| URL and instance ID | `<amInstanceUrl>`, `<amInstanceId>` |
| Usage metrics for `<amInstanceId>` | an info series only; no alert or notification counters |
| Counters under `<grafanaInstanceId>` (the stack's Grafana ID) | 1 active alert; only a `webhook` integration appears. Read as the built-in Alertmanager (inference) |
| Does the ruler feed `<amInstanceId>`? | yes, by the owner's test (the usage metrics alone did not show it) |
| Active series | 773 (free plan limit 10k) |

**Owner's test.** Create an access policy token with `alerts:read`, then run this and paste the
token at the password prompt:

```powershell
curl.exe -s -w " HTTP %{http_code}" -u <amInstanceId> <amInstanceUrl>/alertmanager/api/v2/alerts
```

- Lists `AuraDependencyDown`: pass, take Route B.
- Says the Alertmanager is not configured: it exists but has nothing to send with; try Task B1,
  then rerun.
- Empty list `[]`: fail, take Route A.
- 401, 403 or 404: neither; check the token's scope or the path first.

## Route B

### Task B1: load a receiver (owner runs it; no repository change)

**Acceptance:** a firing critical alert arrives on the owner's phone.

**Channel (owner, 2026-12-03): Pushover.** No `mimirtool` needed.

- [x] Setup script `deploy/monitoring/set-pushover-receiver.ps1`. Hidden prompts; saves an
      existing configuration and replaces it only on `REPLACE`. 6 tests passed against a local
      stand-in. **Not run against the real Alertmanager.**
- [x] **Loaded 2026-12-03** by the owner: the script printed "Loaded" after reading the
      configuration back. **Delivery confirmed 2026-12-03:** the owner reports the alerts arrived
      on the phone.
- [x] Owner installs Pushover (free 30 days, then
      [$4.99 once per platform](https://pushover.net/pricing)), copies the user key, and creates an
      application at `https://pushover.net/apps/build` for its token.
- [x] Owner adds `alerts:write` to the access policy (it needs `alerts:read` too).
- [x] Owner runs:

```powershell
& .\deploy\monitoring\set-pushover-receiver.ps1 -BaseUrl <amInstanceUrl> -InstanceId <amInstanceId>
```

- [x] The alerts for `hfspace` and `hosted3` were already firing; the owner confirms alerts
      arrived. The time to arrive was not recorded.
- [x] "Apply setup" pressed by the owner. Console at 19:08 UTC on 2026-12-03: six groups loaded
      (40 rules), scrape `scraping`, uptime checks 100%, firing `AuraDependencyDown` twice
      (`hfspace` 503, `hosted3` 405) and `AuraOutboxBacklog`; `AuraGatewayDown` quiet. Right
      after applying, nothing was firing until the rules' wait times had passed again.
- [ ] The goal's 5 minute limit is **not yet measured**: it needs a new failure timed from its
      start to the phone.

Routing by severity, because Alertmanager's
[default](https://prometheus.io/docs/alerting/latest/configuration/) sends every firing alert as
an emergency: `critical` is priority 2 (repeats each minute until acknowledged,
[at most 50 times](https://pushover.net/api)), `warning` 0, `info` -1.

### Task B2: document the route

**Files:** modify `docs/deployment/observability.md` (alerting section): the steps above, without
values. **Acceptance:** the runbook says which Alertmanager delivers AURA alerts and how to test it.

## Route A (only if Gate 0 fails)

### Task A0: round-trip spike

**Acceptance:** a note answering the three questions below, from the real stack.

- [ ] Owner creates a service account token with Alerting Rules Reader, Rules Writer, Set
      provisioning status, Data sources Reader, and folder create/read/write.
- [ ] Owner imports one group, paused (`X-Grafana-Alerting-Alert-Rules-Paused: true`), into a
      scratch folder; read it back; delete it.
- [ ] Answer: do `expr`, `for`, `labels` come back unchanged (decides `same_rules`)? Does a second
      POST update in place? Does `GET /api/prometheus/grafana/api/v1/rules` report rule state with
      this token?

### Task A1: second Grafana credential

**Files:** `aura_core/domain/control.py` (add `Platform.GRAFANA_ALERTS = "grafana_alerts"` and its
token hint), `aura_core/adapters/platform_verify.py`, `aura_admin/src/lib/control.ts`,
`aura_admin/src/components/platform-card.tsx` and its translations,
`tests/unit/test_control_monitoring.py`. No migration: `aura_control_platforms.platform` is
unconstrained `TEXT`.

**Acceptance:** a `glsa_` token connects; a `glc_` token is refused with a reason; the token is
only ever sent to the `https://<slug>.grafana.net` URL that grafana.com reports for the stack.

- [ ] Write failing tests for those three behaviours, run them, implement, rerun, commit.

### Task A2: import rules as Grafana-managed

**Files:** `aura_core/adapters/grafana_cloud.py`, `aura_core/ports/control_plane.py`,
`aura_core/container.py`, `tests/unit/test_control_monitoring.py`.

**Interfaces:** `HttpGrafanaCloud(..., alert_token_source: Callable[[], Awaitable[str]])`;
`load_rule_group(namespace, group)` keeps its signature.

**Acceptance:** the import goes to the stack with the data source header, and a query error is
loud, not silent.

- [ ] Failing test:

```python
async def test_rules_are_imported_as_grafana_managed_with_a_loud_error_state() -> None:
    import httpx
    from aura_core.adapters.grafana_cloud import HttpGrafanaCloud

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "grafana.com":
            return httpx.Response(200, json={
                "slug": "aurastack", "url": "https://aurastack.grafana.net",
                "hmInstancePromUrl": "https://prometheus-prod-01.grafana.net",
                "hmInstancePromId": "123456"})
        seen.append(request)
        return httpx.Response(202)

    async def token() -> str:
        return "glc_test"

    async def alert_token() -> str:
        return "glsa_test"

    async def url() -> str:
        return "https://aurastack.grafana.net"

    api = HttpGrafanaCloud(token_source=token, stack_source=url, alert_token_source=alert_token,
                           transport=httpx.MockTransport(handler))
    await api.load_rule_group("aura", {"name": "aura-security",
                                       "rules": [{"alert": "X", "expr": "up == 0"}]})
    [request] = seen
    assert request.url.host == "aurastack.grafana.net"
    assert request.url.path == "/api/convert/prometheus/config/v1/rules/aura"
    assert request.headers["Authorization"] == "Bearer glsa_test"
    assert request.headers["X-Grafana-Alerting-Datasource-UID"] == "grafanacloud-prom"
    assert request.headers["X-Grafana-Alerting-Exec-Err-State"] == "Error"
```

- [ ] Run it (expected: unknown argument `alert_token_source`), implement, rerun, commit.

### Task A3: firing list and loaded state from Grafana

**Files:** the adapter, the port (`async def firing(self) -> Sequence[Mapping[str, str]]`),
`aura_core/control/monitoring.py` (replace the `ALERTS{alertstate="firing"}` query and, per A0,
`rule_groups`), `InMemoryGrafana`, tests.

**Acceptance:** the tab lists a firing Grafana-managed rule with its name and severity, and
reports "unknown", never "all clear", when it cannot read.

- [ ] Write the failing tests from A0's recorded response, implement, rerun, commit.

### Task A4: cut over

**Acceptance:** one email per firing critical alert within 5 minutes, and no duplicate rule sets.

- [ ] Deploy, press "Apply setup", confirm email for `hfspace`/`hosted3`, time it.
- [ ] Only then, with the owner's confirmation, delete the six data source-managed groups.
- [ ] Update `docs/deployment/observability.md`.

## Separate items that affect this

- **Trial:** "ends in 4 days" (seen 2026-12-03). The
  [free plan](https://grafana.com/pricing/) lists 10k active series, 14 days of metrics and 100k
  API test executions a month. The two uptime checks at 60 s and 300 s make about 52k executions
  per probe location, so two or more locations would exceed it. Locations and total series were
  not checked; a limit on alert rules was not found.
- **Outbox backlog:** 3 events stuck since 2026-11-25. Not part of this plan.

## Sources

- [Import data source-managed rules](https://grafana.com/docs/grafana-cloud/observe-and-act/alert-and-measure-reliability/alerting/alerting-rules/alerting-migration.md)
- [Access policies](https://grafana.com/docs/grafana-cloud/security-and-account-management/authentication-and-permissions/access-policies/)
- [Mimir HTTP API](https://grafana.com/docs/mimir/latest/references/http-api/index.md) and
  [mimirtool](https://grafana.com/docs/mimir/latest/manage/tools/mimirtool/index.md)
