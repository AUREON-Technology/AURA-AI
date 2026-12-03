# Grafana Monitor: traceability and test matrix

Code: `5b9d868e`. Local runs on Windows with in-memory adapters. "Live" means an unauthenticated
request to production. Nothing inside Grafana Cloud was inspected.

## Test runs

| Run | Result |
|---|---|
| Eight monitoring-related test files | 72 tests: 71 passed, 1 skipped (Windows); includes a rerun of one file after a snapshot omission |
| `tests/security/test_route_auth.py` | 295 passed |
| `tests/unit/test_control_center.py` | 172 passed |

## Matrix

| Requirement | Current evidence | Status | Gap | Verification still needed |
|---|---|---|---|---|
| BR-001 | None | UNVERIFIABLE | F-01 | Received test alerts |
| BR-002 | Severities are in `aura.yml`; no routing seen | UNVERIFIABLE | F-01 | Notification policy |
| BR-003 | Rule holds only | GAP | F-04, F-17, F-18 | Timed tests |
| BR-004 | Rule holds only | UNVERIFIABLE | F-03 | Calculation and one timed test |
| BR-005 | Parts built | GAP | see FR rows | all |
| FR-001 | Shared multiprocess directory (test); live `/metrics` challenges for a token | UNVERIFIABLE | scrape job unknown | `up` in Grafana |
| FR-002 | No `absent` rule | GAP | F-04 | Rule test and live removal test |
| FR-003 | No rule or gauge | GAP | F-17 | Tests |
| FR-004 | Local probe shows a false input value | GAP | F-02, F-03, F-11, F-12, F-18 | Tests, then a quiet day |
| FR-005 | Console shows values to enter | UNVERIFIABLE | checks not known to exist | Grafana |
| FR-006 | Three JSON files; queried metrics are registered | UNVERIFIABLE | import unknown | Open each dashboard |
| FR-007 | Default link path returns 404 live | GAP | F-07 | Signed-in click |
| FR-008 | Span tests passed | UNVERIFIABLE | variables unknown | A trace in Grafana |
| FR-009 | Query errors are listed; scrape reads "not set up" | PARTIAL | F-05, F-06 | Tests, Playwright |
| FR-010 | None | GAP | F-01 | Test |
| NFR-001 | Free tier was chosen; no usage data | UNVERIFIABLE | | Usage page |
| NFR-002 | Scrape refreshes have timeouts (code) | PARTIAL | no hanging-datastore test seen | Test |
| SEC-001 | `test_metrics_fail_closed.py` passed; live refusal | PASS | | |
| SEC-002 | `test_tracing_spans.py` passed | PARTIAL | metric labels not reviewed | Label review |
| SEC-003 | Route and control-center tests passed, including both monitoring routes | PASS | | |
| SEC-004 | Adapter contract tests passed (no token in errors); vault storage read in code | PASS | | |
| DATA-001 | `apply` journals (code); partial-failure test passed | PASS | | Live entry |
| INT-001 | Byte-identity and ruler-path tests passed; no live apply | PARTIAL | | Live apply |
| OPS-001 | Runbook contradicts other docs and live state | GAP | F-01, F-09, F-10, F-16 | Walkthrough |
| VER-001 | No report | GAP | | Safe tests |

Not run: console build, lint and Playwright tests.
