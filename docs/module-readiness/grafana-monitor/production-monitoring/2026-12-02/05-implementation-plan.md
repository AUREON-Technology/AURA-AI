# Grafana Monitor: proposed plan

Proposed only. Nothing here is approved for implementation. File lists are estimates. No effort
estimates are given.

## Order

S-1, then WP-1 and WP-2 (code, can run in parallel), then WP-3, deploy, WP-4, WP-5. WP-6 can start
at once.

## Release blockers

| ID | Work | Covers | Likely places | Done when |
|---|---|---|---|---|
| S-1 | Settle two unknowns in the real stack, changing nothing: does `up{job="aura-gateway"}` exist, and which Alertmanager receives ruler-loaded rules and can it push to a phone on this plan (if not, consider Grafana-managed rules) | F-01, F-04; BR-001, FR-001, FR-002 | Grafana Cloud | Both answers recorded; push product chosen |
| WP-1 | Make alert inputs true: share the worker's refresh result with the gateway and guard the rule; add datastore gauges and three critical rules that do not gate readiness; base "all providers down" and provider health on probed state shared between workers; add a missing-metrics rule | F-02, F-04, F-17, F-18; FR-002 to FR-004 | `aura.yml` and its packaged copy, `metrics.py`, `v3.py`, `router.py`, `tasks.py`, tests | New tests fail before and pass after; both rule files identical; `pytest` and the architecture tests pass |
| WP-2 | Console: unknown state, rule drift detection, working dashboard links or hidden cards | F-05, F-06, F-07; FR-007, FR-009 | `control/monitoring.py`, `grafana_cloud.py`, monitoring page, `grafana-frame.tsx`, i18n (English and Arabic), e2e | Backend tests, `npm run build`, `lint`, `test:e2e` pass |
| WP-3 | Runbook: Alertmanager to use, contact points and policy, probe mode, console address, new rules | F-01, F-09, F-10; OPS-001 | `docs/deployment/observability.md`, `CLAUDE.md`, gap register | Setup can be followed from it alone |
| WP-4 | Owner setup: token and scrape job, apply rules, email and push contact points, notification policy, two checks, import dashboards, trace variables, console Grafana URL (needs a console rebuild) | BR-001, BR-002, FR-001, FR-005 to FR-008 | Grafana Cloud, Railway | Console tab shows each part working; a trace and data in each dashboard |
| WP-5 | Fix provider health: restore or retire the Space; correct or remove `hosted3` | F-03 | Railway, Hugging Face | `/health/ready` shows every configured provider healthy |
| WP-6 | Prove it: temporary always-firing rule, temporary failing check, timed; remove; write report | VER-001, BR-001, BR-003, BR-004 | `docs/reports/` | Report committed with times and what arrived |

WP-4 to WP-6 change production or third-party settings and need the owner's go-ahead at the time.
WP-6 cannot finish before the others.

## Compatibility and rollback

- Rule changes are additive. Applying again replaces groups by name, but does not delete a removed
  group, so a removed group must be deleted in Grafana by hand until F-06 is fixed.
- Gateway changes deploy by merging to `main`; Railway ships it whether or not CI passes.
- Apply rules only after the gateway carrying them is live, because the packaged copy is what is
  applied.

## Important after launch

FR-010 (contact point status), F-11 (drift alert), F-12, F-13, F-14.

## Deferred

F-08 and F-15 (VPS), per D-001.
