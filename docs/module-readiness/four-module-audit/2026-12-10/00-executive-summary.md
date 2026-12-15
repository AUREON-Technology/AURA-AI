# Readiness audit: Tools, Agents, Storage, UI/UX (2026-12-10)

**Mode:** DISCOVER (no application code changed; only these report folders were written).
**Base:** `main` at `a4db16dd`, worktree branch `Anas/module-readiness-tools-c2745a`, clean before the run.
**Scope (D-1):** four fresh audits, one per module. Earlier reports (12-03 to 12-07) were used as hints only, because
each area had changed a lot since (83 tool commits since 12-03; 50 storage and 68 client-UI commits since 12-06).

## Verdict: NO-SHIP for all four modules

| Module | Report | P0 | P1 | P2 | P3 | What blocks release |
|---|---|---|---|---|---|---|
| Tools | [tools/](../../tools/full-audit/2026-12-10/00-executive-summary.md) | 0 | 2 | 9 | 3 | TL-001 operator telemetry offered to any user where `AURA_OPS_*` is set (P0 on such a target); TL-011 per-agent tool pre-approval (R9c) unbuilt and its ADR-006 exception not written |
| Agents | [agents/](../../agents/full-audit/2026-12-10/00-executive-summary.md) | 0 | 12 | 12 | 4 | Stop-all misses the task queue (AG-101); team scope never rechecked (AG-102); recurring and triggered runs, guardrails, pre-approvals and team agents decided for this release but unbuilt (31 of 54 requirements) |
| Storage | [storage/](../../storage/full-audit/2026-12-10/00-executive-summary.md) | 1 | 9 | 7 | 9 | ST-001 no proven production backup; ST-002 no Celery worker/beat on Railway (outbox never drained, no purge runs); ST-003 erasure gaps; export claims "end-to-end encrypted" (false) |
| UI/UX | [ui-ux/](../../ui-ux/full-audit/2026-12-10/00-executive-summary.md) | 1 | 14 | 18 | 18 | UX-001 no design-conformance evidence for any signed-in screen; approval push opens the wrong page; R1/R2 unbuilt; Projects (and now Tasks) not at release quality |

Counts are the module registers' own. The Tasks supplement (F-8) adds **0 P0, 5 P1, 9 P2, 5 P3** to UI/UX
([04b-tasks-supplement.md](../../ui-ux/full-audit/2026-12-10/04b-tasks-supplement.md)). Two of its P1s:
- No Tasks page is reachable, yet chat and the `create_task` tool create tasks the user can't see (UX-201).
- No layer can link a task to a project: there is no `project_id` in the backend model, the client database, the
  sync payload or the tools (UX-202).

Its 22 existing task tests pass.

**The decided release scope is much larger than the code.** The owner chose to ship recurring and event-triggered
agent runs (R9), team-owned shared agents (R13), Projects on every client with tasks inside (R6, F-7, F-8) and plan
quotas on all storage (R20) in this release. None of that exists yet. Readiness for that scope is far off. That
comes from the owner's choices, not from defects in the existing code.

## What was actually run (local Windows host, no live target, no CI)

| Check | Result |
|---|---|
| Tools: targeted backend pytest, 3 batches (2,689 tests) | 2,564 passed, 71 failed, 37 errors, 17 skipped. Every failure traced to the Windows host or the worktree path (`os.O_DIRECTORY`, `/bin/true`, the space in `E:\AURA AI`, `.claude` skip); 4 timing failures believed Windows-clock, unconfirmed. Not re-run on Linux |
| Agents: targeted backend pytest, 4 batches | 907 of 908 passed; 1 Engineer-loop test fails here, cause unknown |
| Agents: Flutter, 5 files | 52 of 52 passed |
| Storage: targeted backend pytest | 594 passed, 0 failed, 2 skipped (need Postgres); `alembic heads` single head `0050` |
| UI/UX: `flutter analyze` | No issues found |
| UI/UX: `flutter test`, 16 design-system/a11y/l10n/routing/push files | 230 of 230 passed |
| Console (`aura_admin`) lint/build/e2e | **Not run**: no `node_modules` in the worktree; nothing installed |
| Real Postgres (`tests/load`), device, screen reader, Railway | **Not run** (no Docker/Postgres on this host; no device; no live access) |

The orchestrator re-checked these in code: TL-001 (`tools/ops.py:353`), AG-101 (`api/v3.py:2974` calls
`agent_tasks.cancel_all` only), ST-003 (`api/admin_platform.py:460` `NOT_ERASED`), UX-002
(`push/notifier.py:102`, `push_registrar.dart:97-104`), UX-003 (`knowledge_center_page.dart:281-286`).

## Release blockers, in order

1. **Owner, today:** check whether Railway sets `AURA_OPS_LOKI_URL` / `_PROMETHEUS_URL` / `_TEMPO_URL` / `_RAILWAY_*`.
   If yes, unset them until the D-2/F-1 capability ships (TL-001 is then a live cross-tenant exposure).
2. **Owner:** enable Railway native backups, create the offsite backup service, run a restore drill that meets
   RPO 24 h / RTO 4 h, commit the report to `docs/reports/` (ST-001, D-6, D-7). Set offsite retention to 90 days (R19);
   `backup.sh` keeps monthlies about 6 months by default (ST-018).
3. **Owner:** deploy a Celery worker and beat on Railway (ST-002). Purges (D-3, R12, R17), the outbox and scheduled runs
   (R9) all depend on it.
4. **Code, security first:** TL-001 capability + `AURA_OPS_READ_ROLES` (D-2, F-1); D-8 taint on both retrieval paths
   (F-2, F-3); AG-102 team recheck + cancel (D-4); AG-101 stop-all scope incl. pausing schedules (D-5, F-4); per-user
   files root (R14); erasure coverage + test against the full table list (D-3, ST-003); export correctness (R21).
5. **ADRs before building:** the ADR-006 exception for pre-approved tools on tainted runs (R9c-taint); unattended and
   team-owned agents (R9, R13a); accept the two "073" ADRs (R3, R4) and renumber one; the duplicate 061 (TL-014).
6. **Then the decided features:** R9/R9a-c, R13a, R15, R16, R20, R2, R1/F-5, R6/F-7/F-8, R8/F-9.
7. **Evidence the standing rule requires:** design-conformance run on devices (UX-001), a Linux/CI run of the backend
   suites, a real-Postgres run for every new migration.

Each module's `05-implementation-plan.md` has the work packages, dependencies and acceptance criteria.

## Decisions

Every decision (D-1..D-8; R1-R21 with sub-items R9a, R9b, R9c, R9c-taint, R13a; F-1..F-16) is in
[02-business-interview-and-decisions.md](02-business-interview-and-decisions.md). Accepted risks, all owned by the
product owner: R3 (IDE redeems the pairing key), R9c-taint (pre-approved tools honoured on tainted runs, an ADR-006
exception) and R19 (backups in the same region). Still open elsewhere: D-ARCH-3 (legal), SD-6 and the deferred `fares`
decisions.

## Not verified

Anything on Railway or another live target; real Postgres; Linux test runs; the console's checks; any screen on a
device, beside its design, in Arabic or with a screen reader; push on a phone; runtime performance. The two
"ADR-073" files (and two "ADR-061" files) make "ADR-0xx" references ambiguous until renumbered.

## Files

- This folder: `00-executive-summary.md`, `02-business-interview-and-decisions.md`.
- Each module folder (`tools/`, `agents/`, `storage/`, `ui-ux/` under `full-audit/2026-12-10/`): `00`, `01`, `03`,
  `04`, `05`, `06`. UI/UX also has `04b-tasks-supplement.md`. No `07-production-readiness-report.md` (VERIFY not run).
