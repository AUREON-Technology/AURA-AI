# Grafana Monitor: interview and decisions

Mode: DISCOVER. Started 2026-12-02.

## Decision log

### D-001. Scope is Railway with Grafana Cloud only

- **Question (Q1):** should readiness cover Railway with Grafana Cloud only, or the VPS monitoring
  stack as well?
- **Answer:** "Railway only".
- **Source:** USER, 2026-12-03.
- **Effect:** in scope are the Railway gateway and its workers, Grafana Cloud, the console
  Monitoring tab and Grafana cards, and the shared rule and dashboard files.
- **Deferred:** F-08 and F-15 (VPS Prometheus and Alertmanager) stay recorded. They do not block
  this release. They would block any later use of the VPS stack as a monitored target.
- **Note:** `deploy/monitoring/alerts/aura.yml` is shared with the VPS, so a rule change must still
  keep the VPS file valid.

## Existing guidance found (not yet decisions about this release)

| Source | What it says |
|---|---|
| `docs/deployment/observability.md` section 2 | Add an email or phone contact point; critical immediately, warning in a digest. Names no person |
| `docs/deployment/launch-readiness.md` item 5 | Status BUILT. Exit: an alert firing in a test, after the owner adds a contact point |
| `docs/production/PRODUCTION_SLO.md` | Proposed, not approved: 99.5% availability; zero-tolerance targets page on first occurrence |

### D-002. Alerts go to one person by email and phone push

- **Question (Q2, 2026-12-03):** who receives alerts, and how? Options: email and phone push;
  email only; a team rota.
- **Answer:** "Email + phone push".
- **Source:** USER, 2026-12-03, accepting the recommendation. It named the user as the only
  recipient, stated as an assumption to correct, and no correction was made.
- **Effect:** critical alerts go to email and phone push immediately; warnings go to an email
  digest. Release needs a test alert recorded as received on both channels.
- **Follow-up (technical, for planning):** choose the push product and confirm that the
  Alertmanager receiving these rules supports it on the current Grafana plan. AURA's own app push
  cannot be the channel, because it depends on the gateway being monitored.
- **Affects:** F-01.

### D-003. Existing alert severities stay as they are

- **Question (Q3, 2026-12-03):** which failures should buzz the phone? Options: only user or money
  impact (recommended); keep the current severities; total outage only.
- **Found at the time:** nine alerts are `critical`. Three are backup rules that cannot fire on
  Railway. The rest are gateway down, all providers down, any single provider down, insecure mode,
  billing cycle stale and billing notification errors.
- **Answer:** "Keep current levels".
- **Source:** USER, 2026-12-03.
- **Effect:** every `critical` alert pushes to the phone, including any single provider down.
  `severity` values in `aura.yml` do not change.
- **Consequence:** `hfspace` (503) and `hosted3` (405) would push as soon as monitoring goes live,
  so F-03 is now a release blocker (P1).
- **Not settled by this answer:** whether datastore alerts are added (Q4).

### D-004. Datastore outage alerts are added before release

- **Question (Q4, 2026-12-03):** add critical alerts for Postgres, Redis and Qdrant? Options:
  before release (recommended); after release; accept the gap.
- **Answer:** "Yes, before release".
- **Source:** USER, 2026-12-03.
- **Effect:** three datastore alerts at `critical` severity, pushing to the phone, are release
  requirements. F-17 is a release blocker (P1).

### D-005. The first release includes everything

- **Question (Q5, 2026-12-03):** what must work besides alerts? Options: add the uptime checks
  (recommended); require everything; alerts only.
- **Answer:** "Require everything".
- **Source:** USER, 2026-12-03.
- **Effect:** alerts, both uptime checks, the three dashboards, working Grafana links or cards in
  the console, and traces are all release requirements. F-07 is a release blocker (P1).

### D-006. A total outage reaches the phone within 5 minutes

- **Question (Q6, 2026-12-03):** how quickly must a total outage reach the phone? Options: total
  outage within 5 minutes and other critical failures within 15 (recommended); every critical
  failure within 5; 15 minutes for everything.
- **Answer:** "Within 5 minutes".
- **Source:** USER, 2026-12-03, for a total outage.
- **Assumption (from the recommendation, to correct if wrong):** other critical failures within
  15 minutes.
- **Effect:** timed acceptance tests; check frequencies and rule holds must meet these bounds.

### D-007. Alerting is proven with safe tests on production

- **Question (Q7, 2026-12-03):** how is alerting proven before release? Options: safe tests on
  production (recommended); a staging copy broken for real; a planned production outage.
- **Answer:** "Safe tests on production".
- **Source:** USER, 2026-12-03.
- **Effect:** a temporary always-firing rule proves delivery; a temporary check pointed at a
  failing address proves timing; both are removed afterwards and the results recorded. No real
  outage is rehearsed. This replaces the staging test in `launch-readiness.md` item 5 for
  delivery; that billing-specific test remains the owner's call under billing launch.
- **Not permission yet:** creating those temporary rules and checks changes production monitoring
  and needs the owner's go-ahead at the time.

## Assumptions to confirm (from recommendations, not asked)

| ID | Assumption |
|---|---|
| A-1 | Other critical failures reach the phone within 15 minutes (D-006) |
| A-2 | "Total outage" means: gateway unreachable, every model provider down, or Postgres unreachable |
| A-3 | Warnings go to the same person as an email digest (D-002) |
| A-4 | The Grafana Cloud free tier remains the limit (`runtime_feature_enablement_plan.md`, decision 6, 2026-11-17) |

## Open questions

None that block requirements.
