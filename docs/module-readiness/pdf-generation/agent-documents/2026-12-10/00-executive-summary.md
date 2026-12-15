# PDF generation (agent-written documents): executive summary

Mode: DISCOVER. No application code was changed. Date: 2026-12-10. Branch: `anas/trusting-ramanujan-oxiq4e`.

## Scope

Capability: an AURA agent writes a PDF for the user, in a chat turn or in a project task, and the user
can keep and re-download it. Layers in scope: `aura_backend/` (tool, renderer, store, API),
`aura_client/` (chat bubble, task page, library screen, l10n). Out of scope for this pass: export
buttons on app screens, operator-console reports, customer-facing Track AP documents (the user
chose "agent-written documents" first; the other three are not decided against, only later).

## Result

**The capability does not exist.** PDF is read-only in AURA today. The backend's only PDF library is
`pypdf` (reading). Nothing in the backend, client, console or sandbox image can write a PDF, and no
roadmap, backlog or gap-register item plans one. Readiness verdict for this capability: **NO-SHIP by
absence** (nothing to ship yet), and not a regression: nothing is broken.

## Decisions that shape the build (user-confirmed, section 02)

| ID | Decision |
|---|---|
| D-1 | First target is agent-written documents. |
| D-2 | Both chat turns and project tasks can produce and deliver a PDF. |
| D-3 | Arabic and English are both release requirements (shaped Arabic, RTL, mixed text). |
| D-4 | Generated PDFs are kept in a durable "my documents" library until the user deletes them. |

## Why this is larger than it first looks

1. **Chat has no file-output channel at all**, and task delivery is a ZIP-only, one-per-task cache entry.
2. **D-4 forces new persistence.** Redis in production is `maxmemory 512mb` with `allkeys-lru`, so
   cache entries can be evicted at any time. There is no object store and no volume. The durable
   store is Postgres (a new Alembic migration, a real Postgres test, delete and list endpoints, a
   quota), and it reverses the ADR-043 "no table" stance for this feature.
3. **D-3 forces a shaping-capable renderer and a bundled font** in the backend image (no fonts, no
   Arabic shaping or bidi dependency today).

## Still open (section 02): these block implementation, not discovery

Storage mechanism sign-off (Postgres bytea), per-file and per-user quotas, encryption at rest,
account-deletion cascade, which personas get the tool, trust policy for turns with quarantined
context, and whether shared conversations expose PDFs.

## Files in this folder

`01-as-is-system-map.md`, `02-business-interview-and-decisions.md`,
`03-requirements-and-acceptance-criteria.md`, `04-gap-and-risk-register.md`,
`05-implementation-plan.md`. Not written: traceability matrix and production-readiness report (no
implementation to trace or verify yet).

## Not verified

No renderer library was installed or tried. Arabic shaping behaviour of the candidate libraries is
unproven here. CI is unreliable per `CLAUDE.md` (no Backend or Client CI run since 2026-10-31), so any
future verification must be run locally and said to be local. Nothing was run against Railway.
