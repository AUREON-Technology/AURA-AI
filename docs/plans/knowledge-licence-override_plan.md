# Plan: Super Admin force-add for knowledge sources

Decision record: [ADR-078](../architecture/078-super-admin-licence-override.md).
Branch `claude/knowledge-licence-force-add`, draft PR.

## User decisions (do not re-ask)

- 2026-12-13: a Super Admin can add any knowledge source by force, skipping the licence checks.

## Defaults chosen in the build (not yet confirmed by the owner)

- A reason is required with every forced add (3 to 500 characters).
- Force with a licence that passes the checks is a plain approval.
- Force does not lift a takedown unless `restricted=false` is also sent.
- Connector sources cannot be forced.

## Built

- Backend: `overridden` status, `license_override` record, `force`/`force_reason` on create and
  provenance, `admin.source.force` audit, migration 0057, refresh metadata flag.
- Console (`aura_admin/app/(console)/knowledge/page.tsx`): force checkbox and reason on Register
  and on Provenance, "forced" badge, and the "Forced by … on …" line on the sources table.

## Verification

- Unit: `tests/unit/test_source_licence_override.py` (with `test_source_licence.py`).
- Postgres: `tests/load/test_source_licence_override_postgres.py` and the migration round-trip.
- Console: tsc, lint, build; e2e test added in `tests/e2e/knowledge-ops.spec.ts` (run in CI).

## Follow-up 2026-12-14: Force all

- Decision (owner, 2026-12-14): a "Force all" button that forces every registered source the
  licence checks keep out, so all of them are ingested.
- Defaults chosen without asking: one reason for the whole run; taken-down and per-user sources are
  left alone; enabled is not changed; an allowed but unapproved licence is approved, not forced.
- Built: `POST /admin/sources/force-all` (`aura_core/api/admin.py`), `admin.source.force_all` audit,
  the Sources card button in the console. Tests: `tests/unit/test_source_force_all.py` and the
  Force all tests in `tests/e2e/knowledge-ops.spec.ts`.
- After merge and deploy: press Force all, then Run now on the refresh card, and check each source
  in the refresh report (a source can still fail to fetch, for example a bad URL).
