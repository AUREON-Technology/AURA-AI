# Cloud sessions: logs, metrics and the orphan signal (ADR-072 WP-11, NFR-004)

**Status: built, not proven.** Everything here is emitted by code that is covered by
`aura_backend/tests/unit/test_cloud_observability.py` against an in-process broker stand-in. None of it
has been observed on a live run, no dashboard or alert rule exists, and **every threshold below is a
proposal that has never fired or been tuned.** Treat the numbers as starting points to be replaced by
what a staff verification run actually shows.

**Neutral when off.** With `AURA_SANDBOX_ENABLED`/`AURA_SANDBOX_PROVIDER=railway`,
`AURA_CLOUD_SESSIONS_ENABLED` and `AURA_SERVER_RUN_TURNS_ENABLED` all off, no new metric series is
exported (every metric is labelled, so none exists until used), `/health/ready` has no new key, and
nothing calls the sandbox vendor.

Related: `railway-sandboxes.md` (the janitor and its own staleness alert), `observability.md`
(the general stack), ADR-072.

## Where to look

| Question | Where |
|---|---|
| Is anything leaking at the vendor? | `aura_cloud_orphans`, and `cloud_sandbox.orphans` in `GET /health/ready` |
| Why was a person refused? | `aura_cloud_refusals_total{code}`; log event `cloud.eligibility.refused` |
| Are turns finishing? | `aura_turn_runs_total{outcome}`, `aura_turn_run_duration_seconds` |
| Is the sandbox pool full / is the month's budget gone? | `aura_cloud_sandboxes`, `aura_cloud_sandbox_limit`, `aura_cloud_sandbox_hours` |
| Are saves and restores slow or failing? | `aura_cloud_sandbox_operations_total`, `aura_cloud_sandbox_operation_seconds` |

## Logs

Structured JSON on stdout like every other log. Each line has `event` (the stable name below),
and the request's `correlation_id` when logged inside a turn. **A rename of an event is a breaking
change for every saved search and alert.** Fields are ids and enums only.

**Never logged:** email addresses, user ids, tokens, the broker token, repository names, session or
message text, titles, command output. A person appears only as `owner_ref` (`o_` + 12 hex of a salted
SHA-256: joinable across lines, not reversible to an address). A chat session key (which embeds the
user id) appears only as `session_ref`. The cloud session id, run id, vendor sandbox id and workspace
key are random or hashed, and are logged as given. Pinned by the scan in `TestLogsAreClean`.

| Event | Level | Fields | Bad value means |
|---|---|---|---|
| `cloud.session.created` / `.reused` / `.archived` / `.deleted` | info | `session_id`, `owner_ref` | A burst of `reused` is a client retrying create; `deleted` without `archived` is normal. |
| `cloud.turn.started` | info | `run_id`, `owner_ref`, `session_ref` | |
| `cloud.turn.finished` | info/warn | `run_id`, `owner_ref`, `session_ref`, `outcome`, `duration_s`, `reconciled` | `outcome=failed` is warn. `reconciled=true` means the end was found by the stale-heartbeat check, not reported by the worker. |
| `cloud.turn.interrupted` | warn | as above | The worker went away mid-turn (deploy, crash, OOM). Several in one minute is a restart, not a bug per turn. |
| `cloud.turn.stop_requested` | info | `run_id`, `owner_ref` | |
| `cloud.eligibility.refused` | info | `code`, `source` (`gate`/`allowance`), `owner_ref` | See the refusal table. |
| `cloud.sandbox.operation` | info/warn | `op` (`allocate`/`restore`/`checkpoint`/`release`), `outcome`, `duration_s`, `sandbox_key`, `sandbox_id` | Any non-`ok` outcome is warn. |
| `cloud.sandbox.orphans` | info/warn | `orphan_sandboxes`, `orphan_checkpoints` | Warn when either is above zero (logged when a scan runs, at most every 5 minutes). |

Not covered yet, because the code does not exist on `main`: clone and push outcomes, and a
cloud-session "stop" (a turn stop is logged; the `stopped` session status has no route yet).

## Metrics

Prefix `aura_`. Labels are closed sets (anything else is folded into `other`); `user`, `session`,
`run`, repository and sandbox ids are never labels. Series are created on first use.

| Metric | Type | Labels | Meaning |
|---|---|---|---|
| `cloud_refusals_total` | counter | `code`, `source` | A blocked action, by reason. `source=gate` is the per-request rule (WP-04); `allowance` is the sandbox admission check (WP-05). A capability probe (`GET /agents`) is not counted. |
| `cloud_session_events_total` | counter | `event` | created / reused / archived / deleted. |
| `turn_runs_total` | counter | `outcome` | Server-run turns (WP-02) by terminal status: done, failed, stopped, interrupted, waiting_approval. Covers every server-run turn, not only cloud sessions. |
| `turn_run_duration_seconds` | histogram | `outcome` | Start to terminal status. Buckets reach 3600 s (default cap `max_run_s` is 1800). |
| `cloud_sandbox_operations_total` | counter | `op`, `outcome` | `outcome`: ok, failed, checkpoint_missing (a restore whose saved copy is gone), lost (sandbox vanished before it could be saved), raced (another worker won). |
| `cloud_sandbox_operation_seconds` | histogram | `op` | Latency per operation. `op=restore` is boot-from-checkpoint. |
| `cloud_sandboxes` | gauge | `state` | `running` (open hours spans) and `saved` (checkpoint, no sandbox). Read at scrape time. |
| `cloud_sandbox_limit` | gauge | `kind=max_running` | The configured platform cap, for "running vs capacity". |
| `cloud_sandbox_hours` | gauge | `kind` (`used`, `cap`) | This month's platform sandbox hours against `AURA_SANDBOX_PLATFORM_MONTHLY_HOURS`. |
| `cloud_orphans` | gauge | `kind` (`sandbox`, `checkpoint`) | Vendor objects this runner made, that no record names, older than the 30-minute grace. |
| `cloud_orphan_scan_ok` | gauge | `source=broker` | 1 when the last vendor listing worked; **0 means the orphan reading is not trustworthy**, not that there are none. |
| `cloud_orphan_scan_age_seconds` | gauge | `source=broker` | Age of the last successful listing. |

Gauges use `livemostrecent` under multiprocess mode, like the billing and outbox ones.

## Refusal codes: what a rising count means

| `code` | Meaning | Look at |
|---|---|---|
| `engineer_not_entitled` | Plan or role lacks the Engineer. | Rare: every built-in plan has it. A catalogue that leaves it out? |
| `cloud_not_in_plan` | No workspace of the person's has a plan with cloud sessions. | Expected from Free. From paying customers: does `AURA_PLAN_CATALOGUE` say `"cloud_sessions": true`? |
| `cloud_unavailable` | Sandbox off, customers off, or a gate fact could not be read (fail-closed). | **A spike with the sandbox meant to be on is an outage of a dependency** (GitHub identity, consent or allowance store). Check the `reason` in `details` of the 503s. |
| `github_not_connected` | No personal GitHub identity. | Onboarding friction, not a fault. |
| `cloud_consent_required` | Notice not accepted. | Same. |
| `sandbox_hours_exhausted` | Person/team or platform month spent. | If `scope=platform`, everyone is refused until the month rolls. |
| `sandbox_capacity` | Platform running cap reached. | Compare `cloud_sandboxes{state="running"}` with the limit; is the janitor saving idle workspaces? |

## Orphans (gap G-16)

The count is **read-only**. It uses the janitor's exact predicate (unrecorded, made by this runner, older
than the grace, creation time known), so it agrees with what `scripts/cloud_sandbox_janitor.py` would
remove; deletion stays with the janitor (WP-07). The vendor listing is an HTTP call, so a scrape
refreshes it at most every 5 minutes and waits at most 8 seconds. `/health/ready` shows the last scan
only (it never calls the vendor) under `cloud_sandbox.orphans`
(`ok`, `scanned_at`, `sandboxes`, `checkpoints`, `oldest_age_s`), exists only when the cloud runner is
configured, and **never changes `healthy`**: a leak costs money, it does not stop the gateway serving.

## Proposed alerts (UNTESTED proposals: none has fired, none is configured)

| Proposal | Condition | Why |
|---|---|---|
| Orphan sandboxes | `aura_cloud_orphans{kind="sandbox"} > 0` for 30 min | Longer than one janitor cycle (5 min) plus grace: the sweep is not working. Each one bills until removed. |
| Orphan checkpoints | `aura_cloud_orphans{kind="checkpoint"} > 5` for 2 h | Lower urgency; storage only. |
| Orphan scan blind | `aura_cloud_orphan_scan_ok == 0` for 15 min, or `aura_cloud_orphan_scan_age_seconds > 1800` | The alert above cannot fire if the listing fails. |
| Capacity | `aura_cloud_sandboxes{state="running"} / aura_cloud_sandbox_limit > 0.8` for 10 min | Refusals follow at 100%. |
| Hours | `aura_cloud_sandbox_hours{kind="used"} / aura_cloud_sandbox_hours{kind="cap"} > 0.8` | Warn before the platform cap refuses everyone. Reset monthly. |
| Refusals | `increase(aura_cloud_refusals_total{code=~"cloud_unavailable\|sandbox_capacity"}[15m]) > 5` | Operator-actionable refusals; the other codes are the person's to fix. |
| Save failures | `increase(aura_cloud_sandbox_operations_total{op="checkpoint",outcome=~"failed\|lost"}[30m]) > 0` | A failed save leaves the sandbox running; lost work is user-visible ("workspace lost"). |
| Restore failures | `increase(aura_cloud_sandbox_operations_total{op="restore",outcome=~"failed\|checkpoint_missing"}[30m]) > 0` | Nothing runs when a restore fails (ADR-072 decision 3). |
| Slow saves | `histogram_quantile(0.95, sum by (le) (rate(aura_cloud_sandbox_operation_seconds_bucket{op="checkpoint"}[1h]))) > 120` | Placeholder: replace with the p95 from a real run. |
| Interrupted turns | `increase(aura_turn_runs_total{outcome="interrupted"}[10m]) > 3` outside a deploy window | Workers dying. |
| Failed turns | `sum(rate(aura_turn_runs_total{outcome="failed"}[30m])) / sum(rate(aura_turn_runs_total[30m])) > 0.2` | Placeholder ratio. |

## Gaps

* No dashboard, no alert rule and no console page: nothing in `aura_admin/` reads these yet.
* Metrics are per-process counters/histograms; the gauges are computed at scrape time from the shared
  records, so they are right under multiple workers, but counters are only as complete as the scrape
  of every worker (multiprocess mode must be on, as for the existing catalogue).
* `turn_runs_*` includes non-cloud server-run turns, because the runner is shared. Split by session
  kind once WP-06 binds turns to cloud sessions.
* Clone/push outcomes and a session-level "stop" event are not instrumented: no such code on `main`.
* The orphan count only sees what the runner's `vendor_inventory` returns; a broker that lists
  nothing reads as "no orphans" with `scan_ok=1`.
