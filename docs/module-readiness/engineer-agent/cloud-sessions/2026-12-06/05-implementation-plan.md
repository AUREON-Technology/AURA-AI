# 05 Implementation plan (not approved; no code changes made)

Sizes are not estimated: nothing here supports a figure. File lists are **estimated** until verified in implementation. Every step ships **off by default** because each push to `main` deploys to production (CLAUDE.md). Rollback for all backend work: `AURA_SANDBOX_ENABLED=false`.

## Group 1: Release blockers (P0/P1)

| WP | Work | Closes | Depends on | Acceptance / test |
|---|---|---|---|---|
| **WP-00 Owner steps** | Railway Pro + sandbox project + project token; deploy broker (private network, no public domain); register GitHub App, set `AURA_GITHUB_OAUTH_*`; approve consent wording; provide an Engineer model slot on Railway; decide on a production worker/beat or other reaper | G-04, G-05, G-11 (wording) | none | Broker reachable only privately; `/health/ready` shows the model slot |
| **WP-01 ADR** | ADR-072 **Accepted 2026-12-06** (D5, D6); WP-01 done as a document. Covers: server-run turns, cloud session record, retention/encryption (D4), 24 h hold and checkpoint-release (D3), per-caller customer sandbox gate (D2), the file/diff/undo route exception to ADR-006/011. Amend phone spec P6/11.1 and the sheet design | G-17, enables G-01..G-08 | WP-00 wording not needed | Owner approves before code |
| **WP-02 Server-run turns** | Turn keeps running without its device; live state with seq replay; explicit stop; "stop all" still reaches every turn; step/time/spend limits bound an unwatched turn. Likely a large phase on its own (spec expects it to split) | G-01 | WP-01 | Disconnect/reconnect tests; stop tests; architecture tests; live lock test |
| **WP-03 Cloud session record** | Migration with downgrade: repo-bound session, unique open (owner, repo), activity timestamp, encrypted payload columns; routes create/list/get/stop/message/events | G-02, DATA-001/003 | WP-01 | Round-trip test on real Postgres; concurrency test for the unique rule; IDOR tests |
| **WP-04 Customer gate + availability** | Per-request entitlement check; replace the startup refusal with a pinned new rule; `execution` block on `GET /agents`; error codes of BR-004 | G-03, G-09 (server half) | WP-01 | Role/plan matrix, cross-tenant tests, config test updated deliberately |
| **WP-05 Railway "PR 3"** | Consent routes, hours metering with per-plan allowance and platform cap, per-person capacity, erasure of sandboxes/checkpoints, save on turn end, routing | G-10, G-11, G-13 | WP-00 (for live), WP-03 | Plan's verification list (limits, no cross-customer eviction, failed save never destroys, erasure, consent refusal, migration round trip); opt-in `-m load` test against a real broker |
| **WP-06 Approval hold + restore** | 24 h hold for Engineer sessions only; pause saves and releases; Approve restores and runs exactly the approved call; lost-checkpoint state | G-06 | WP-02, WP-05 | Approve at 23 h / 25 h; changed-argument refusal; deleted checkpoint |
| **WP-07 Retention and erasure** | 30-day purge job, delete-with-chat, erasure incl. vendor objects, sweeper for orphans | G-08, G-16 | WP-03, WP-05 | Clock-fixture purge test; erasure test against the stand-in broker and one real run |

## Group 2: Before general availability (P1/P2)

| WP | Work | Closes |
|---|---|---|
| **WP-08 Workspace file view and undo** (route + ADR exception honoured; changed files only; secret paths refused) | G-07 |
| **WP-09 Client** (repo picker, Connect GitHub, consent sheet, refusal states, session page cloud variant, file view, undo; en/ar strings; remove operator-only copy and update the pinned test; Copilot conversation unchanged) | G-09, UX-* |
| **WP-10 Clone/push hardening** (async clone with progress, stated limits, branch ownership check) | G-14, G-15 |
| **WP-11 Observability** (logs, metrics, orphan alert) | NFR-004 |

## Group 3: Verification gate

**WP-12 Live proof.** `verify-railway-sandboxes` (to be written) run against the real broker with a committed report in `docs/reports/`; phone-and-computer live check (start in cloud, lock the phone mid-turn, receive each alert, approve after a wait, undo, stop) written up; `flutter analyze` and `flutter test` counts quoted; `pytest` plus the legacy `unittest` suite; migration round trip. Without it the phase is **built, not proven**.

## Group 4: After launch
Customer rollout behind `AURA_SANDBOX_CUSTOMERS_ENABLED` after staff verification (owner decision); Team hour pooling review; iOS push key; the older SDK-vs-REST question for the broker.

## Sequencing

WP-00 and WP-01 first and in parallel. WP-02 is the long pole and gates WP-06. WP-03/04/05 can proceed in parallel after WP-01, backend deployed **before** the client (WP-09), as older apps must keep today's behaviour and grey what the server cannot do (PS 7). Customer exposure last.

## Risks
Server-run turns touch the kernel's only execution path (ADR-006): the change needs the architecture and security suites, not just new tests. Moving the customer gate from a startup switch to per-request checks is the highest-severity change in the plan.
