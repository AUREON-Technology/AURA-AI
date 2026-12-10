# Requirements and acceptance criteria (draft)

Source tags: **D-n** user decision (section 02), **REC** agent recommendation awaiting approval,
**EXIST** an existing project rule. Anything tagged REC is not a business rule until approved.

## Journeys

1. **Chat.** A person asks for a document. The agent calls the PDF tool. The reply shows a download card
   for the new file. The person saves it, and finds it later in "My documents".
2. **Project task.** A task produces a PDF as part of its result. The task page lists it under what was
   delivered, next to any ZIP or PR.
3. **Library.** The person lists, downloads and deletes their documents. A deleted document is gone for good.
4. **Arabic.** Any of the above in Arabic, or in mixed Arabic and English, gives a correct file.
5. **Failure.** Over a limit, over quota, a renderer error or an unsupported input gives a clear message
   to the model and the person; no empty or partial file is stored.

## Requirements

| ID | Requirement | Source | Acceptance criteria |
|---|---|---|---|
| BR-001 | An agent MUST be able to produce a PDF in a chat turn and in a project task. | D-1, D-2 | A scripted turn and a scripted task each end with a stored PDF owned by the caller. |
| BR-002 | A generated PDF MUST be kept until its owner deletes it. | D-4 | Survives process restart and cache flush (real Postgres test); no TTL. |
| BR-003 | A person MUST be able to list, download and delete their documents. | D-4 | Endpoint and client tests; delete then download returns 404. |
| FR-001 | The PDF tool MUST take structured content (title, language, blocks: heading, paragraph, bullet and numbered list, table) and the server renders it. The tool MUST NOT accept raw PDF bytes, raw HTML or remote resources. | REC | Schema rejects unknown block types; an `<img src=http://...>` string renders as text and causes no network call (test). |
| FR-002 | The tool MUST return the document id, title, page count and size so the model can tell the person what was made. | REC | Tool result asserted in a unit test. |
| FR-003 | A chat turn MUST carry references to the documents it produced so the client can show a download card. | D-2 | Turn metadata contains the ids; client renders the card; replayed history still shows it. |
| FR-004 | A project task MUST list its documents under delivered results, alongside any PR or ZIP. | D-2, EXIST ADR-063 | `GET /agents/tasks/{id}` includes them; task page shows them. |
| FR-005 | The client MUST save through `core/platform/save_download.dart` on every platform it supports. | EXIST | Widget test with a fake saver; web and desktop paths reviewed. |
| SEC-001 | Every document read, list, download and delete MUST be scoped to the owner at the port signature (`owner_id` argument). Another person's id returns 404, never 403. | EXIST (ports rule, ADR-063 pattern) | Cross-user test per endpoint; architecture test unchanged. |
| SEC-002 | Rendering MUST make no network call, execute no script and embed no action or attachment. | REC | Test that the rendered file has no `/JS`, `/OpenAction`, `/Launch`, `/EmbeddedFile` and no outbound request occurs during render. |
| SEC-003 | Filenames in `Content-Disposition` MUST be sanitised as the ZIP route does. | EXIST `agent_tasks.py:772` | Test with hostile titles. |
| SEC-004 | Create, list, download and delete MUST be rate limited like other reads and writes. | EXIST `enforce_rate_limit` | Test hits the limit. |
| SEC-005 | A turn with quarantined context MAY create a PDF; the tool is `side_effecting=False` because it writes only to the owner's library. | D-OD-6 (decided) | Policy test: the tool runs in a quarantined turn without confirmation and writes only to the caller's library. |
| DATA-001 | The table MUST be created by an Alembic migration with a working `downgrade()` that restores the parent schema. No adapter creates tables. | EXIST CB-20 | `tests/load/test_migration_roundtrip_postgres.py` passes with the new revision. |
| DATA-002 | The row stores owner, id, title, media type, size, SHA-256, language, created time, source (chat turn or task id) and the bytes. | REC (OD-1) | Real-Postgres adapter test via `migrated_database()`. |
| DATA-003 | A per-file cap and a per-user quota MUST apply; going over refuses with an error naming the limit. | REC (OD-2) | Boundary tests at cap, cap+1, quota. |
| DATA-004 | Deleting an account MUST delete its documents (OD-4, decided). A `generated_documents` step in `erase_account` (`api/admin_platform.py`), reported in counts; a failure keeps the account row so the call can be retried. | D-OD-4 | Test: create documents for two owners, erase one, only that owner's are gone, the other's remain; test for the failure path. |
| SEC-006 | People who open a shared-conversation link MAY see and download PDFs made in that conversation (OD-7, decided). Access is through a separate share-scoped route, never the owner library routes; it cannot list or fetch any other document; it ends when the share is revoked or expires, and when the owner's account is erased. | D-OD-7 (mechanism OD-7a decided: derived from the share) | Tests: viewer gets the PDF for a document in the shared range; 404 for a document outside it; 404 after revocation; no listing endpoint; rate limited. |
| UX-001 | Arabic text MUST be shaped (joined letters), laid out right to left, and mixed Arabic/English paragraphs and tables MUST keep correct order. | D-3 | Fixtures for Arabic-only, mixed, and RTL table; extracted text round-trips through `pypdf`; visual check of a rendered page by a person who reads Arabic. |
| UX-002 | The backend image MUST bundle a font covering Arabic and Latin (Cairo is already in the repo). | D-3 | Font present in the built image; missing font fails the render loudly, not silently. |
| UX-003 | PDF metadata SHOULD carry title and language. | REC | Metadata asserted. |
| UX-004 | Client strings MUST exist in both `app_en.arb` and `app_ar.arb`. | EXIST | l10n test and `flutter analyze` clean. |
| NFR-001 | Rendering MUST run off the event loop and finish inside a stated deadline; page count and content size MUST be capped so a worst-case document completes. | EXIST (sizing rule in `CLAUDE.md`) | Worst-case fixture test with a timeout; caps are numbers to be set (OD-2). |
| NFR-002 | Rendering MUST be deterministic for the same input (no timestamps or random ids in the bytes except metadata). | REC | Two renders compare equal apart from creation date. |
| NFR-003 | Dependencies MUST be added to both lockfiles with hashes, using the documented regeneration command. | EXIST | `scripts/lock_drift.py` clean. |
