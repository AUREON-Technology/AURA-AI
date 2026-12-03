# Grafana Monitor: executive summary (discovery)

Dates: 2026-12-02 to 2026-12-03. Mode: DISCOVER, no application code changed. Code: `origin/main`
at `5b9d868e`, the revision production reported on 2026-12-02.

## Scope

Watching the Railway platform with Grafana Cloud: metrics, alert rules, delivery to the operator,
dashboards, uptime checks, traces, and the console screens that set this up and report it (D-001).
The VPS stack is out of scope.

## Result

**NO-SHIP.** The setup and status code is built and its tests pass, but there is no evidence that
monitoring works in production, and several alerts would not tell the truth.

Release blockers (P1):

| ID | Problem |
|---|---|
| F-01 | Nothing shows that a firing alert reaches a person |
| F-02 | The knowledge-freshness alert fires on a false value and misses real failures |
| F-03 | `hfspace` (503) and `hosted3` (405) would push to the phone immediately |
| F-07 | The console's Grafana links lead to 404 by default |
| F-17 | No alert watches Postgres, Redis or Qdrant |
| F-18 | "All providers down" may not fire in time, or at all (from code, not reproduced) |

## What was decided

| ID | Decision |
|---|---|
| D-001 | Railway with Grafana Cloud only |
| D-002 | One recipient, email and phone push |
| D-003 | Current severities stay |
| D-004 | Datastore alerts before release |
| D-005 | Everything is in the first release, including dashboards and traces |
| D-006 | A total outage reaches the phone within 5 minutes |
| D-007 | Proof by safe tests on production |

Still assumptions: other critical failures within 15 minutes; "total outage" means gateway, all
providers or Postgres; warnings by email digest; Grafana Cloud free tier.

## Verification run

Windows host, local virtualenv (not the locked Linux environment), in-memory adapters, snapshot
of `5b9d868e`.

- Eight monitoring-related test files: 72 tests, 71 passed, 1 skipped (Windows). One file was
  rerun after the snapshot first lacked `aura_admin/src/lib/session.ts`.
- `tests/security/test_route_auth.py`: 295 passed.
- `tests/unit/test_control_center.py`: 172 passed.

**Not run or seen:** console build, lint and Playwright tests; anything inside Grafana Cloud;
signed-in console screens; Railway variable values; a real Postgres.

## Next

`05-implementation-plan.md` is the overall proposal and `05-implementation-plan-code.md` the
detailed plan for the code fixes (added 2026-12-03, at the owner's request to plan the code
first). Neither is approved for implementation. S-1, two checks in Grafana Cloud that change
nothing, can run at any time.

## Files

`02` interview and decisions, `03` requirements, `04` gap register (18 findings), `05` plan, `06`
traceability. The system map is in `../2026-11-26/01-as-is-system-map.md`.

`07` (production readiness report) belongs to a later verification and was not written.
