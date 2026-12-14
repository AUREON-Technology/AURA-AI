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
