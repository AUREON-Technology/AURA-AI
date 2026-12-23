# Plan: adaptation upgrade, tiers 1 to 4

Branch `claude/adaptation-upgrade` (from `main` at `da8c47e`). Designs: the Project Factory canvas
(main flow, Sources, Review, Drift inbox) shared on 2026-12-21.

## User decisions (do not re-ask)

- 2026-12-21: build tiers 1 to 4 ("Build all 4 tiers"). Tier 5 (write actions, more source kinds,
  learning from use) waits.
- 2026-12-21: the console screens follow the shared designs.
- Merges and deploys are the owner's.

## Goal

Make Track AP's adaptation pipeline safe to point at a real system and usable from the console:
no secret is ever read, personal data needs an explicit per-table yes, long work runs in the
background, and a change in a source is caught and decided before tools break.

## Tier 1: safety

- `adaptation/exposure.py`: every column is secret, personal or normal (name and semantic type).
  Secret columns are never read; personal ones only for tables named in `allow_personal`. Every
  hidden column is a `DroppedItem("column", id, reason)`.
- Gate: a gate-owned `sensitive_columns` suite fails any template that reads a secret column.
- Runtime: HTTP replies trimmed to the schema's fields; generated tools refuse a call with no tool
  allowlist; blueprint tools are not offered to an unrestricted kernel.
- Lifecycle: an enforced gate failure cannot deploy; rollback takes `expected_active_version` and
  refuses a repeated unnamed rollback; a lagging worker retires the old version's tools.
- Connectors: re-activation needs a new approval (`POST /admin/connectors/{id}/request-approval`);
  Postgres addresses in the query string are refused; discovery budgets keep whole tables.
- Knowledge: a document whose bytes changed since the approved twin is held, not ingested.

## Tier 2: background jobs and a stable twin

- `aura_adaptation_jobs` (migration `0067`), `adaptation/jobs.py`: snapshot, evaluate, drift
  check; one at a time per project (advisory lock); progress, cancel, heartbeat; a job whose worker
  stopped reads `interrupted`.
- Routes: `POST/GET /admin/adaptation/jobs`, `GET /admin/adaptation/jobs/{id}`,
  `POST .../cancel`, `GET /admin/adaptation/overview`.
- Twin: a snapshot that changes only statistics makes no new version (`structure_digest`); rename
  pairing is capped at 250k candidate pairs.

## Tier 3: console Project Factory

- Section `/adaptation` (Super Admin only): Sources, Blueprints, Drift inbox tabs.
- Sources: overview tiles, the running job with progress and Cancel, Take snapshot now, add a
  source (secret goes to the vault), test connection, turn on under a granted approval, turn off,
  ask to turn on again.
- Blueprints: versions list; review shows who compiled it, the data it reads (shown, secret,
  personal hidden or allowed), a per-table "allow personal columns" choice that compiles a new
  version, the checks, and the next step (run checks, ask for approval, approve, deploy, go back),
  each typed-confirmed.
- Drift inbox: open findings with changes, paused and to-check tools and changed documents;
  compile a new version or ignore until the next check; history.
- English and Egyptian Arabic strings; `tests/e2e/project-factory.spec.ts`.

## Tier 4: drift watch

- `aura_adaptation_drift` (migration `0067`), `adaptation/drift.py`: a scheduled check
  (`ADAPTATION_DRIFT_INTERVAL_S`, 0 = off, minimum 900) snapshots, diffs with the live blueprint's
  twin and records a finding with the affected tools. Tools that read something removed are
  paused; ignore resumes them; compile proposes a new version from the new twin, keeping the live
  version's role bindings and allowed personal columns unless the body says otherwise.

## Contract

Additive only: new routes, new optional body fields (`allow_personal`, `expected_active_version`),
new fields in replies (`data_access` on `GET /admin/blueprints/{version}`). No client app change.

## Rollout

1. Merge; migration `0067` runs on deploy.
2. Optional: set `ADAPTATION_DRIFT_INTERVAL_S` (for example 21600) on AURA-AI to schedule checks.
3. Open the console's Project Factory and walk the manual checklist below.

## Verification

- `pytest tests/unit -k adaptation`, `tests/architecture`; console `npm run lint`, `tsc`,
  `npm run build`; `tests/e2e/project-factory.spec.ts` (needs a Playwright browser).
- Manual: add a test Postgres source, approve it, turn it on, take a snapshot, compile, check
  that secret columns are listed as hidden, allow a table's personal columns, run checks, ask
  for and grant approval, approve, deploy; drop a column in the source, Check again now, see the
  finding and the paused tool, compile or ignore; go back to the previous version.

## Out of scope

Tier 5: write actions, more source kinds, learning from use.
