# ADR-074: a durable library for documents the agent writes (PDFs first)

**Status:** Accepted by the owner on 2026-12-10 (in the build session; OD-1 storage and OD-3 sealing included). The store is built and
tested on the in-memory substrate, on a real Postgres and in CI. The renderer and the `create_pdf` tool were built on 2026-12-11 (section "As built" below); no API or client exists yet, and nothing is deployed.
**Quota figures** approved by the owner on 2026-12-10 (section 4) ·
**Date:** 2026-12-10 · **Related:** ADR-043 (task records live in the cache, no table), ADR-063 (task ZIP
delivery), ADR-073 (field encryption), ADR-032 (per-user data keys), ADR-006 (trust channels) ·
**Readiness record:** `docs/module-readiness/pdf-generation/agent-documents/2026-12-10/`

## Context

AURA reads PDFs everywhere and writes none. The owner chose (decisions D-1 to D-4 in the readiness record)
that an agent can write a document in a chat turn or in a project task, that Arabic and English are both
release requirements, and that what it writes is kept in a **durable "my documents" library** until the
person deletes it.

The one existing delivery path does not fit:

- ADR-063's ZIP lives in the shared cache, one artifact per task, media type fixed to `application/zip`.
- Production Redis runs `--maxmemory 512mb --maxmemory-policy allkeys-lru`
  (`deploy/docker-compose.prod.yml:1415-1416`): a cache entry can be evicted before its TTL, so a 7-day ZIP
  is not guaranteed for 7 days, and a durable library cannot sit there at all.
- Chat has no file-output channel.
- There is no object store, no S3 client and no Railway volume. The only durable store is Postgres.

## Decision

### 1. A table, owned by one adapter

`aura_generated_documents` (migration `0051`), one row per document, metadata and bytes together:

| Column | Notes |
|---|---|
| `id` TEXT PK | generated server side |
| `owner_id` TEXT | the person; every port method takes it |
| `title` TEXT | **sealed** (free text), context-bound to the row |
| `media_type` TEXT | `application/pdf` today; the column is not PDF-specific |
| `language` TEXT | `ar` or `en` |
| `page_count`, `size_bytes` INT | `size_bytes` is the plaintext size, for quotas and display |
| `source_kind`, `source_id` TEXT | where it came from: `chat` (turn id) or `task` (task id) |
| `content` BYTEA | **sealed**, context-bound to the row |
| `created_at` TIMESTAMPTZ | |

An index on `(owner_id, created_at DESC, id DESC)` serves the listing. A listing never reads `content`.
No SHA-256 of the plaintext is stored: Fernet already authenticates the bytes, and a plaintext hash left
in the clear would let someone holding a dump confirm a guess at a document.

The Postgres adapter is the only code that names the table. Alembic is the schema authority (CB-20); the
migration has a working `downgrade()` that drops the table, which restores `0050` exactly.

### 2. Why not the cache, and why not an object store

- **Cache:** evictable (above); ADR-043's "no table" decision was for short-lived task records and says so.
  Reusing the ZIP store for a library would lose files silently.
- **Object store or volume:** the right shape for large blobs, but nothing in the repo or on Railway
  provides one, and adding one is a bigger, separate infrastructure decision. **Postgres `bytea`** with a
  per-file cap fits what exists. If volume ever outgrows it, the port (`GeneratedDocumentStore`) is the seam:
  an object-store adapter replaces the Postgres one without touching callers.

This **reverses ADR-043's stance for this feature only**. Task records stay in the cache.

### 3. Sealed at rest

`title` and `content` are sealed with the existing `FieldCipher` (ADR-073 option A), bound to the row id
so a ciphertext cannot be moved to another row. The cipher gains bytes-safe `encrypt_bytes` /
`decrypt_bytes` with the same envelope prefix and key rotation (`scripts/reencrypt_fields.py` handles the
rotation of rows it knows about, and it re-seals this table: `title` and `content`, a few rows per batch
because a file can be 10 MB). Without a key
(development) values are stored as given; staging and production already refuse to start without one. A
stored value that fails authentication raises `DataIntegrityError`; it is never returned as the wrong bytes.

The server holds this content in the clear while rendering and serving, as it does for memory: this is
server-side encryption, not end-to-end. ADR-032's end-to-end rule applies to synced chat rows, which the
server never reads; a document the agent wrote on the server is by construction readable there.

### 4. Quotas, enforced in the store

`put` takes the per-file cap, the document-count cap and the total-bytes cap and refuses over any of them,
atomically (the Postgres adapter takes a per-owner advisory lock inside the transaction, so two concurrent
creates cannot both slip under a limit). **Approved by the owner on 2026-12-10**
and read from settings (`GeneratedDocumentsSettings`; `AURA_GENERATED_DOCUMENTS_MAX_DOCUMENT_BYTES`,
`AURA_GENERATED_DOCUMENTS_MAX_DOCUMENTS`, `AURA_GENERATED_DOCUMENTS_MAX_TOTAL_BYTES`): 10 MB per file, 100
documents, 200 MB total per person. A value outside its bounds refuses to start, and a per-file limit above
the total fails `validate()`. Over a limit the store raises `GeneratedDocumentQuotaError` (HTTP 409, `kind =
"generated_document_quota"`, with the limit named in `details`) and stores nothing.

### 5. Ownership, erasure, sharing

- Every method takes `owner_id`; another person's id is "not found" (404 at the API), never "forbidden".
- `delete_all_for_owner(owner_id)` exists for account erasure. The erasure flow is
  `erase_account` in `aura_backend/api/admin_platform.py`, called by `POST /api/v3/account/delete` and
  the operator route `POST /api/v3/admin/users/{subject}/forget`: one named step per store, and a failed
  step keeps the account row so the call can be retried. **Owner decision (2026-12-10, OD-4): documents are
  erased with the account.** The step (`generated_documents`) is added (work package WP2c, tested locally against the in-memory store). (An earlier draft of this ADR said no erasure flow existed. That search covered
  only `aura_core/` and was wrong.)
- **Sharing (owner decision 2026-12-10, OD-7): people who open a shared-conversation link can see and
  download the PDFs made in that conversation.** This replaces the earlier text "a shared conversation does
  not expose its owner's documents". It adds a read path that is not owner-scoped. The mechanism is
  **decided (OD-7a, 2026-12-10): access is derived from the share link itself**, not from a per-document
  grant. It is **not built**. The owner-scoped store methods stay owner-only; a shared download is a
  separate, narrowly checked route: the document must belong to a turn inside the shared conversation,
  there is no listing, and access ends when the share is revoked or expires or the owner's account is erased.
- `GET /me/export` lists the library (title, type, size, pages, source, date; never the bytes) in a
  `generated_documents` section, capped at 1000 rows with `truncated` (tested locally).

## What this ADR does not decide

The tool is granted to **every persona** (owner decision, 2026-12-10); the grant is built with the tool (below).

Whether a turn with quarantined context may create a document (the working
assumption is yes: it writes only to the owner's own library, like `package_workspace`), the renderer
library, the API shape and the client. They are work packages WP3 to WP6 in the plan.

## Consequences

- A new table that grows without expiry. Only the quota bounds it; the figures above are the lever.
- Rows hold up to roughly 1.4x the plaintext size (Fernet's base64) plus Postgres TOAST overhead.
- Backups grow with the library. Deleting a document removes the row; backups age out on the host's
  schedule, which is outside this repository.
- After the first merge that adds `0051`, check `/health/ready`'s `schema.revision` (Railway runs the
  dashboard's pre-deploy command, not `railway.json`).

## As built: the renderer and `create_pdf` (2026-12-11)

Tested locally on the locked environment, **not deployed and not proven**. Full account, including what differs from the
specification: `docs/module-readiness/pdf-generation/agent-documents/2026-12-10/07-create-pdf-tool-spec.md`, section 12.

- **Renderer:** fpdf2 with HarfBuzz shaping (`uharfbuzz`), behind the async port `ports/document_rendering.py`; the only module
  that names `fpdf` is `adapters/pdf_renderer.py`, importing it lazily. Cairo Regular and Bold (SIL OFL) are bundled in
  `adapters/fonts/` with their licence. One house style: A4, no page settings for the agent.
- **Input:** a small Markdown subset parsed by our own code (`text/markdown_blocks.py`). HTML and images are refused; links are
  written out as text and never clickable; the PDF carries no script, launch, URI or embedded-file action (tested).
- **Tool:** `create_pdf(title, content, language)` in `tools/documents.py`. Not `side_effecting` (it writes only to the caller's
  own library), so no confirmation, including in a quarantined turn (OD-6). Owner is always the caller. Granted to every
  persona (OD-5); `decision_agent` and `analyst` hold it although they are otherwise read-only, because it is not a side effect
  on anything but the person's own library.
- **Bounds:** 200 000 characters in, 100 pages, 45 s deadline (all `AURA_PDF_*`, none yet approved by the owner), plus this
  ADR's three storage limits. Kill switch `AURA_PDF_TOOL_ENABLED`.
- **Known limits:** Cairo has no italic (drawn upright); characters it lacks print as `?` and are counted; shaping runs with the
  font's `rlig` feature off because with it on, Chrome's and poppler's copy and search return wrong letters for some Arabic pairs.
- **Not solved:** a long body cannot reach the tool through the planner (capped output, no authoring step for it); a service-key
  caller is not refused; a person who reads Arabic has not looked at a rendered page.

## Not done in this ADR's first slice

- (First slice, superseded above for the renderer and tool.) No API or client.
- Not run on the VPS or Railway.
