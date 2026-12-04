# Grafana Monitor: requirements and acceptance criteria

Scope: Railway with Grafana Cloud (D-001). Decisions are in
`02-business-interview-and-decisions.md`. `D-n` means the user decided it, `A-n` an unconfirmed
assumption, `REC` a recommendation not yet approved. Everything here is release priority unless it
says SHOULD.

## Actors and permissions

| Actor | May |
|---|---|
| Operator (the one alert recipient, SuperAdmin) | Receive alerts; connect, disconnect and apply in the console (step-up and typed confirmation); work in Grafana Cloud |
| Admin and other roles | Nothing on monitoring routes (403) |
| Grafana Cloud scraper | Read `/metrics` with the bearer token, nothing else |
| Unauthenticated caller | `/health/live` and `/health/ready` only |

## Journeys

**Something breaks.** Precondition: setup done. The rule or check goes pending, then firing; the
operator gets a push and an email; they open the Grafana dashboard or the console tab; after
repair they get a resolved notice. Failure path: the monitor itself cannot see the service, which
must itself alert (FR-002).

**Setting up or changing monitoring.** The operator connects Grafana, applies the rules, performs
the manual Grafana steps, and the console tab shows each part as working, not working or unknown.

**Alert states:** inactive, then pending (condition true, hold running), then firing (notified),
then resolved (notified).

## Business rules

| ID | Rule | Source | Acceptance |
|---|---|---|---|
| BR-001 | Critical alerts MUST reach the operator by email and phone push; warnings by email digest | D-002, A-3 | A test critical alert is received on both; a test warning arrives by email only |
| BR-002 | Existing severities MUST stay; every critical alert pushes | D-003 | Notification policy routes `severity="critical"` to both contact points; `severity` values unchanged |
| BR-003 | A total outage MUST reach the phone within 5 minutes | D-006, A-2 | For each of gateway unreachable, all providers down and Postgres unreachable: a test that the failure satisfies its rule, and interval plus hold within 5 minutes. One safe production test timed end to end (D-007); no real outage |
| BR-004 | Other critical failures MUST reach the phone within 15 minutes | A-1 | Computed from scrape interval plus hold for each critical rule, and timed for one |
| BR-005 | The first release MUST include alerts, uptime checks, dashboards, console links and traces | D-005 | FR-001 to FR-009 pass |

## Functional requirements

| ID | Requirement | Source | Failure and edge cases | Acceptance |
|---|---|---|---|---|
| FR-001 | Grafana Cloud MUST collect gateway metrics from all workers every 60 s under job `aura-gateway` | ADR-037, runbook | Token rotated; wrong token | `up{job="aura-gateway"} == 1`; request totals steady across scrapes |
| FR-002 | Losing the metrics MUST alert, including a deleted or misnamed job | REC (F-04) | No `up` series at all | Removing a temporary test job raises its alert |
| FR-003 | Postgres, Redis and Qdrant unreachability MUST each raise a critical alert | D-004 | A check that throws must not read as healthy | One test per datastore: failing check sets its gauge to 0 and the rule is satisfied |
| FR-004 | An alert MUST reflect the real state: no critical or warning alert firing on a healthy platform, and no failure hidden because a worker is not scraped | REC (F-02, F-03, F-18) | Fresh restart; no traffic; manual refresh | Tests per rule input; 24 hours after setup with nothing firing that is not a real fault |
| FR-005 | Liveness and readiness MUST be checked from two locations and alert on failure | D-005, runbook | Readiness probes spend provider quota | Both checks green; a temporary failing check alerts within the BR bounds |
| FR-006 | The three dashboards MUST be imported and show data, with no broken data source links | D-005 | Some series do not exist on Railway; the dashboard files contain no Loki reference, although the runbook mentions Loki trace links | Each panel shows data or is documented as empty on Railway |
| FR-007 | Console Grafana links MUST open the matching dashboard | D-005 | Grafana not configured: hide the card | Each of the three links opens its dashboard from production |
| FR-008 | A chat turn MUST produce a trace in Grafana with provider and turn spans | D-005 | Exporter failure must not fail the turn | One recorded trace; chat still works with a wrong endpoint |
| FR-009 | The console tab MUST distinguish working, not working and unknown, and detect rules that differ from the repository | REC (F-05, F-06) | Token lacks a scope; Grafana unreachable | Tests for each state; a changed rule shows as not up to date |
| FR-010 | The console SHOULD show whether a contact point exists | REC (F-01) | Token cannot read it | State shown, or "unknown" |

## Non-functional, security and data requirements

| ID | Requirement | Source | Acceptance |
|---|---|---|---|
| NFR-001 | Monitoring MUST stay within the Grafana Cloud free tier | A-4 | Usage page below limits after 7 days; retention noted |
| NFR-002 | A scrape MUST answer even when a datastore is down | existing design | Test with a hanging dependency: `/metrics` answers within 10 s |
| SEC-001 | `/metrics` MUST refuse callers without the token | existing | Tests; live request refused |
| SEC-002 | Spans and metric labels MUST carry no message text, identifiers or addresses | existing | Span test; a review of metric labels |
| SEC-003 | Monitoring routes MUST be SuperAdmin only; writes need step-up, confirmation and audit | ADR-037 | Tests for refusal and success |
| SEC-004 | The Grafana token MUST be stored encrypted and never returned or logged | ADR-037 | Tests |
| DATA-001 | Changes made from the console MUST be journalled with actor and result | ADR-037 | Test; entry visible in Changes |
| INT-001 | Packaged rules MUST be identical to `aura.yml` and accepted by the Grafana ruler | existing | Test; live apply with every group accepted |
| OPS-001 | The runbook MUST name the Alertmanager for contact points, the real console address and the probe mode | REC (F-01, F-09, F-10) | A reader can complete setup from it alone |
| VER-001 | Delivery and timing MUST be proven by safe tests on production, removed afterwards and recorded | D-007 | Committed report with times and what arrived where |

## Provider health, a release dependency

`hfspace` (503) and `hosted3` (405) must be healthy, correctly probed or removed before release,
or FR-004 and BR-001 cannot hold. Which of those to do is a platform decision outside this module.
