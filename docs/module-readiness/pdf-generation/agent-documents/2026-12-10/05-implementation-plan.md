# Implementation plan (draft, not approved)

File lists are **estimates** until verified in IMPLEMENT. Order matters: backend before client.
Nothing here starts until the user approves this plan and answers the open decisions in section 02.

## Release blockers (all of it, for D-1 to D-4)

| WP | Scope | Layers | Depends on | Acceptance |
|---|---|---|---|---|
| WP0 | Close OD-1 to OD-7. Write an ADR: generated documents, why a table, why not the cache. | docs | none | Decisions recorded; ADR merged |
| WP1 | Domain entity and `GeneratedDocumentStore` port (every method takes `owner_id`), plus an in-memory adapter that is a real implementation. Wire in `container.py` lazily. | `domain/`, `ports/`, `adapters/`, `container.py` | WP0 | Architecture tests pass; unit tests on in-memory store incl. cross-user |
| WP2 | Alembic `0051` with `downgrade()`, Postgres adapter, quota and cap enforcement, account-deletion coverage. | `alembic/`, `adapters/` | WP1 | Real-Postgres test through `migrated_database()`; roundtrip test passes; deletion test (OD-4) |
| WP3 | Renderer engine: structured blocks in, PDF bytes out, off the event loop, deterministic, Arabic shaped, font bundled. **Spike first** on the Arabic fixtures. Candidates: (a) WeasyPrint (HTML/CSS, native Pango/HarfBuzz shaping, needs system libraries in the image); (b) fpdf2 with `uharfbuzz` (pure-Python plus wheels, no apt change; shaping to be proven); (c) ReportLab plus `arabic-reshaper` and `python-bidi` (most manual, most brittle). Recommendation: spike (b) first because it avoids touching the image's system packages, fall back to (a). **Unverified here.** | `aura_core/` engine, `requirements*.lock`, `Dockerfile` | WP0 | Arabic-only, mixed, RTL-table fixtures; text round-trips through `pypdf`; SEC-002 and NFR-001 tests; lock drift clean |
| WP4 | Tool `create_pdf` (name to confirm): schema, caps, result, grants per persona (OD-5), policy (OD-6). | `tools/`, `agents/registry.py` | WP1, WP3 | Unit tests; taint and policy tests; quarantined-turn behaviour per OD-6 |
| WP5 | API: list, get metadata, download, delete under `/api/v3/documents`; turn metadata carries document ids; task `delivered` lists documents. Rate limits, owner scoping, sanitised filename. | `api/` | WP2, WP4 | Endpoint tests incl. cross-user 404, hostile titles, rate limit; v3 contract documented |
| WP6 | Client: model and repository (copy an existing thin `core/*` client), chat download card, "My documents" screen, task-page list, saves via `save_download`, strings in ar and en. | `aura_client/` | WP5 deployed or contract frozen | `flutter analyze` clean; `flutter test`; l10n both languages; visual check of RTL |
| WP7 | Docs: user guide section, status files, roadmap and gap-register entries, `CLAUDE.md` mention if it changes a rule. | docs | WP6 | Docs match behaviour |

## After launch

- Export buttons on screens, console reports, Track AP documents (the three scopes not chosen first).
- Tagged/accessible PDF output; page-level styling options.

## Verification plan (WP8, runs inside each package)

1. Backend: default `pytest`, `pytest tests/architecture -q`, legacy `unittest`, and the real-Postgres
   migration roundtrip. Baseline failures recorded before changes (`TestUploadScannedPdf` is a Tesseract-dependent
   test that the engineer task-to-delivery audit report records as failing in some environments).
2. Arabic: fixtures checked by `pypdf` text extraction **and** by a person who reads Arabic looking at a
   rendered page. Extraction alone cannot prove correct shaping.
3. Client: Flutter 3.44.6 per `CLAUDE.md`; quote real counts. Headless, so no screen-reader or font-fallback
   proof on devices.
4. Deploy: the migration applied on Railway and `/health/ready` showing the new revision; one real
   create, download, delete round trip on the live target. Without this the verdict cannot be
   `PRODUCTION-READY`.

## Dependencies and sequencing

WP0 first. WP1 then WP2 and WP3 in parallel. WP4 after both. WP5, then WP6. Backend ships before the
client that depends on it.

## Status (2026-12-10)

| WP | State |
|---|---|
| WP0 | ADR-074 **Accepted** (2026-12-10). OD-1 and OD-3 closed; OD-2 (figures) approved; OD-5 (all personas), OD-4 (erase with account), OD-6 (allowed in quarantined turns) and OD-7 (shared-link viewers can download) decided. **OD-7a** decided: access derived from the share link. |
| WP2c | **Built, TESTED locally** (2026-12-10): `generated_documents` step in `_erase_core` (`api/admin_platform.py`), two tests in `tests/unit/test_erasure.py` (erases only the person's own documents; a failing store is reported so the account row is kept). The test first failed because the step passed a `UserId` object where the store expects the plain string; fixed. Not run on Postgres through the account route; not CI-run yet. |
| WP5b | **New, not built (mechanism decided, OD-7a):** share-scoped download route for shared conversations (G-16, SEC-006). ADR-074 needs an amendment first. |
| WP3 | Spike result in `06-arabic-renderer-spike.md`: fpdf2 + HarfBuzz + Cairo renders shaped, RTL, mixed and table fixtures in a scratch environment. **Not verified by a person who reads Arabic;** nothing added to the locked requirements. |
| WP1 | Built: domain module, port, in-memory adapter, lazy container wiring. |
| WP2 | Built: migration `0051`, Postgres adapter, quota under a per-owner advisory lock, sealing. Key rotation coverage (G-14) and the `/me/export` section (G-15) are built, see WP2d. |
| WP2d | **Built, TESTED locally** (2026-12-10): `scripts/reencrypt_fields.py` re-seals `aura_generated_documents` (real-Postgres test in `tests/load/test_field_encryption_postgres.py`); `/me/export` lists the library (`tests/unit/test_export_api.py`); the table is registered in the single-access-path architecture guard. Not CI-run yet. |
| WP2b | Built: limits read from `GeneratedDocumentsSettings` (approved figures; env override; `validate()` check). |
| WP4 | **Built, TESTED locally** (2026-12-11): `create_pdf` in `aura_core/tools/documents.py`, granted to every persona, wired in the container, 3 test files. Not deployed. Open: long documents cannot reach it through the planner, service keys are not refused (`07-create-pdf-tool-spec.md` section 12). |
| WP3 (rest) | Built, TESTED locally: the renderer (fpdf2 + HarfBuzz + bundled Cairo) behind a port, the Markdown parser, `fpdf2`/`uharfbuzz`/`fonttools` in `requirements.lock` (no other pin moved). **Still owed: a person who reads Arabic must look at rendered pages.** |
| WP5 to WP7 | Not started. |
