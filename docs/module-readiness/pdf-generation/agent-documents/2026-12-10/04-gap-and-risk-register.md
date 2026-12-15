# Gap and risk register

Every requirement in section 03 is currently `GAP` because nothing exists. The rows below are the
distinct causes. Severity assumes the capability ships to real users.

| ID | Sev | Finding | Evidence | Impact | Fix |
|---|---|---|---|---|---|
| G-01 | P1 | No PDF writer anywhere | `requirements.txt` has only `pypdf` (read) | Capability absent | WP3 |
| G-02 | P1 | No Arabic shaping, bidi or font in the backend | no such dependency; image installs only tesseract; Cairo only in client and console | An Arabic PDF would be garbled and look plausible to a non-reader (D-3 breach) | WP3 |
| G-03 | P1 | No durable store for generated files | no object store, no volume; only Postgres durable | Cannot meet D-4 | WP1, WP2 |
| G-04 | P1 | No agent tool that produces a document | search of `tools/` | Capability absent | WP4 |
| G-05 | P1 | No file-output channel for chat | no artifact handling in `api/v3.py`; chat client handles attachments in, not out | Cannot meet D-2 for chat | WP5, WP6 |
| G-06 | P2 | Task delivery is ZIP-only and one artifact per task | `api/agent_tasks.py:773`, `tasks/artifacts.py` | A task cannot list a PDF next to a ZIP | WP5 |
| G-07 | P1 | No client UI: card in chat, library screen, task list | `aura_client/lib` search | Users cannot reach the feature | WP6 |
| G-08 | P2 | The library reverses ADR-043's "no table" stance for this feature and no ADR records it | ADR-043 | Undocumented architectural change | WP0 |
| G-09 | P2 | Cache is unsuitable for this data | Redis `allkeys-lru`, `maxmemory 512mb` (`docker-compose.prod.yml:1415-1416`). This also means the existing 7-day ZIP is not guaranteed for 7 days. | If someone later "reuses the ZIP store" for PDFs, files vanish silently | Do not reuse; note against ADR-063 |
| G-10 | P2 | Account-deletion coverage unknown | not traced | Possible retention of deleted users' files (privacy) | WP2, answer OD-4 |
| G-11 | P2 | Encryption at rest undecided | not investigated | User content stored in plain `bytea` | answer OD-3 |
| G-12 | P3 | CI cannot confirm anything | `CLAUDE.md`: no Backend or Client CI run since 2026-10-31 | Evidence must be local and labelled so | WP8 |
| G-13 | P3 | The Engineer sandbox cannot make PDFs | `deploy/sandbox/Dockerfile:26-35` | None if the tool is server-side (recommended); only matters if someone proposes "have the Engineer run a script" | none |

## Risks to watch

- **Migration on Railway.** Railway reads the dashboard's pre-deploy command, not `railway.json`. After the
  first merge that adds the migration, check `/health/ready` `schema.revision` shows the new head
  (`CLAUDE.md` deploy section).
- **Image size and build.** A shaping stack (HarfBuzz) may need system libraries or wheels; the Railway
  image build is the first place that shows it.
- **Untrusted content in a durable file.** Model output and DATA-channel text land in a file the person may
  forward. The PDF itself is inert (SEC-002), but the content is the model's. Say so in the UI wording.
- **Storage growth.** A durable library has no expiry; only the quota bounds it.

## Status after WP0 to WP2 (2026-12-10)

| ID | Now |
|---|---|
| G-03 | **Built, tested locally** (in-memory and real Postgres 16), not deployed. |
| G-08 | **ADR-074 written** (Proposed). |
| G-09 | Stands; ADR-074 records why the cache is not used. |
| G-10 | **Open, narrower (corrected 2026-12-10):** an erasure flow exists (`erase_account`, `api/admin_platform.py`; used by `POST /api/v3/account/delete`). The deletion primitive exists but no step calls it yet. Owner decided (OD-4) that documents are erased with the account. Work: WP2c, now built and tested locally (see 05). |
| G-16 | **New, P1:** OD-7 (owner decision) lets shared-conversation link viewers download PDFs, which is a non-owner read path to sealed personal content. Needs a design decision (OD-7a), a share-scoped route, tests that a viewer cannot reach any other document or list the library, and that revoking or expiring the share ends access. Also affects the privacy text and the "erased with the account" path (shared access must end with erasure). Not built. |
| G-11 | **Built:** sealed at rest. `scripts/reencrypt_fields.py` now re-seals this table (**G-14 closed**, tested on a real Postgres: rotate, drop the old key, read everything, second run finds nothing). |
| G-01, G-02, G-04, G-05, G-06, G-07 | Unchanged: nothing built. |

**G-15 closed:** `GET /me/export` now has a `generated_documents` section (details, never the bytes; capped and marked `truncated`). Tested locally with the in-memory store.
