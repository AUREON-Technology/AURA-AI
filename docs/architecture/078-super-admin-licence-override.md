# ADR-078: a Super Admin can force a knowledge source past the licence checks

**Status:** Proposed (code on branch `claude/knowledge-licence-force-add`, draft PR; not deployed).
**Date:** 2026-12-13 · **Amends:** owner decision D-001 (licences allowed in the global corpus,
`docs/module-readiness/knowledge/source-registry/2026-11-22/02-business-interview-and-decisions.md`)
· **Related:** ADR-008 (nightly refresh), ADR-007 (documents and chunks)

## Context

D-001 lets only allow-listed licences (`DEFAULT_ALLOWED_LICENSES`, overridable with
`AURA_KNOWLEDGE_ALLOWED_LICENSES`) feed the global corpus. Today there are three gates, all on
knowledge **sources**:

1. `POST /admin/sources` refuses a licence that is not on the allow-list (422). A source with no
   licence is stored as `unknown` and is never fetched.
2. `PUT /admin/sources/{id}/provenance` runs the same check; a `restricted` source stays restricted
   unless the request sends `restricted=false`.
3. The nightly refresh (`learning/knowledge_refresh.py`, `_stage_source`) skips any source whose
   `permits_global_corpus` is false (`LICENSE_NOT_APPROVED`).

Direct document ingest and upload (`api/knowledge.py`) has no licence check, because it writes to
the caller's own scope.

The owner asked (2026-12-13) that a Super Admin can add any source by force, skipping the licence
checks.

## Decision

1. A new licence status, `overridden`. `permits_global_corpus` treats it like `approved`, after the
   owner check (connector sources still never feed the global corpus).
2. `POST /admin/sources` and `PUT /admin/sources/{id}/provenance` take `force: bool` and
   `force_reason: str`. The server enforces it: the route is Super Admin only and checks the role
   again when `force` is true, so the console is not the gate.
3. `force_reason` is required with `force` (3 to 500 characters after trimming); a reason without
   `force` is refused.
4. When a forced request's licence would fail a check, the source is stored as `overridden` with a
   `license_override` record on the row: `by`, `by_user_id`, `at`, `reason`, `skipped_checks`
   (`licence_not_stated`, `licence_not_on_allow_list`) and `license_spdx`. When the licence passes
   anyway, the request is an ordinary approval and no record is written.
5. Each forced add writes the audit action `admin.source.force` with the skipped checks, licence,
   reason and previous status, beside the usual `admin.source.register` or provenance entry.
6. Force does not lift a takedown on its own: forcing a `restricted` source is refused unless the
   request also sends `restricted=false`. Force with `restricted=true` is refused.
7. Connector (owned) sources cannot be forced.
8. Documents the refresh stages from a forced source carry `license_overridden: true` in their
   provenance metadata, so a forced licence stays visible downstream.
9. The record is shown in the API and console only while the status is `overridden`; it stays on
   the row after a later change for the audit trail.

Migration `0057_knowledge_source_licence_override` adds `overridden` to the status CHECK and a
nullable `license_override JSONB` column. Its downgrade turns `overridden` rows back to `unknown`,
which stops them being fetched, and drops the column (needs `AURA_ALLOW_DESTRUCTIVE_DOWNGRADE=true`).

## Amendment 2026-12-14: Force all

The owner asked (2026-12-14) for one action that forces every registered source the licence checks
keep out, so the whole registry is ingested. `POST /admin/sources/force-all` (Super Admin, one
`force_reason` of 3 to 500 characters):

1. Walks every registered source. Per-user (connector) sources, taken-down (`restricted`) sources
   and sources that are already ingestible are left alone, each listed with why (`per_user_source`,
   `taken_down`, `already_in`). Lifting a takedown stays a deliberate, per-source act.
2. A source whose licence is missing or off the allow-list is forced exactly as a single forced
   provenance edit forces it: `overridden`, the `license_override` record and an
   `admin.source.force` audit entry each.
3. A source whose licence is already allowed but was never approved is approved, with no record.
4. Enabled or disabled is not changed, and the run writes one `admin.source.force_all` audit entry
   with the reason and the forced, approved and left ids. Running it again forces nothing new.
5. The console shows a "Force all" button on the Knowledge page's Sources card to Super Admins
   only, with a typed confirmation, the count it would force and the reason.

## Consequences

- The global corpus can now hold content whose licence D-001 would refuse. Responsibility for that
  sits with the named Super Admin, through the record and the audit entry.
- Defaults chosen without asking (each can change): reason required; a passing licence is a plain
  approval; force does not lift a takedown; connector sources are refused.
