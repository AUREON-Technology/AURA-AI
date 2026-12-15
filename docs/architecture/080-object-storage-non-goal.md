# ADR-080 — Object and file storage: a non-goal for now, with hard limits instead

**Status:** Accepted 2026-12-15 (KAN-234; resolves open decision **C1** of the storage readiness audit,
`docs/module-readiness/storage/design-docs-comparison/2026-11-25/00-executive-summary.md`). Built and
TESTED locally (`tests/unit/test_upload_limits_and_quota.py`); not CI-run, not deployed. ·
**Reads with:** ADR-007 (Postgres canonical, indexes derived), ADR-013/014 (Engineer workspaces),
ADR-064 (task attachments), ADR-074 (generated documents library), ADR-032 (per-user data keys)

## Context

The audit compared AURA with two design PDFs (the JERA IDE storage appendix) and found no object store:
no S3-compatible bucket, no presigned upload, no `assets` catalogue, no staged-upload reconciler (A1, A2,
A3, A9, A15). Decision C1 asked whether the PDFs' scope is in AURA's roadmap at all, or whether they describe a
different product.

What AURA holds as user "files" today, verified in the code:

| What | Where it lives | Bound |
|---|---|---|
| A knowledge upload (PDF, Markdown, text, HTML) | Only the **extracted text** is kept, in Postgres (`aura_documents`, `aura_chunks`); the file itself is discarded after extraction | `knowledge.max_document_bytes` (8 MiB) per file; the plan's `storage_bytes` per workspace |
| A task attachment (ADR-064) | The extracted text and files, in the **cache** with a 24 h TTL (`TaskAttachmentStore`) | 25 MB per file; **no total per person until this ADR** |
| Audio for `voice/transcribe`, `voice/task` | Transcribed and discarded | 25 MiB per request |
| A generated PDF (ADR-074) | Bytes in Postgres (`aura_generated_documents`) | A per-person byte quota (`generated_documents.BIG` in the tests) |
| An Engineer workspace checkout (ADR-013/014) | A directory on the host or a cloud sandbox | Disk quota per workspace, TTL, reaper |
| Backups | Offsite object storage through `rclone`, written by `backup.sh`, never read by the app | Retention policy |

No feature needs a durable user file the database cannot hold, and none lets a user download or share one by
a link. There is no code sync, and the PDFs' IDE scope (cloud code sync, assets attached to messages, video)
is not in the roadmap.

One real defect did sit in this area: every upload route read the **whole** file (`await file.read()`) and
checked its size afterwards, so the check protected nothing, and attachments had a per-file limit but no
per-person total.

## Decision

1. **Object storage is a non-goal for this release.** AURA will not add an S3-compatible port, presigned
   upload URLs, an `assets` table, a staged-upload reconciler or snapshot objects. C1 is answered: the PDFs
   describe a different product (an IDE with code sync), and A1-A3, A9 and A15 are *not applicable by decision*,
   not "missing".
2. **Every upload route enforces its limit while streaming** (`aura_core/api/uploads.read_upload`): it reads
   in 64 KiB chunks and stops at the first byte past the limit with `413 payload_too_large`
   (`details.limit_bytes`), so at most the limit plus one chunk is in memory, and a file whose spooled size is
   already known to be over is refused before any read. It sits behind `PayloadSizeLimitMiddleware`, which counts
   the bytes that arrive (a chunked body with no `Content-Length` included) and answers 413 before the route
   runs. The two are layered on purpose: the route's check must hold if the middleware is absent or its limit is
   higher. An oversize upload used to be `422 validation_error`; it is now `413`, which the Flutter client already
   treats as "too large" (`knowledge_center.dart`, `new_project_page.dart`).
3. **Server-held files are metered per person.** Unexpired task attachments count against
   `AURA_AGENT_TASKS_ATTACHMENT_USER_QUOTA_BYTES` (default 100 MB), lowered to the person's plan
   `storage_bytes` when the plan has less; going over is `402 plan_limit` with `limit: "attachment_storage"`,
   `used`, `allowed` and the plan id, the same shape the app already words for other plan limits. Knowledge
   uploads keep their existing per-workspace `storage_bytes` metering; generated documents keep theirs.
4. **Nothing else writes user files to the server's disk** except Engineer workspaces, which have their own
   quota, TTL and reaper (ADR-013/014). A new feature that wants to keep a user file must either fit in
   Postgres under a quota, or reopen this decision.

## Consequences

- No new infrastructure, secret, bucket policy or cost.
- The quota is a read-modify-write on a cache key, so two uploads in one instant can both pass a check one
  should fail: it bounds abuse, it is not an exact meter. The per-file limit times the race window is the real
  ceiling. Attachments live in the evicting cache (see `docs/deployment/redis-eviction.md`): an evicted
  attachment is a failed attach the person retries, not data loss, because the source file is on their device.
- A user-facing **file library** (list, download, share a file), audio or video retention, or code sync each
  need what this ADR declines (durable bytes outside Postgres, signed URLs, a reconciler). **Revisit** when
  any of them is asked for, when `aura_generated_documents` passes a size where Postgres bytes are the problem
  (watch table size against the Railway volume), or when attachments need to outlive a day.

## Not done

- No streaming of the multipart parse itself: Starlette spools the body to a temporary file (memory up to
  1 MiB, then disk) before the route runs; the middleware bounds that, and this ADR bounds what the route then
  holds. A body streamed straight to extraction, never held whole, would need the parser replaced.
- The per-person total counts attachments, not the transient bytes of a request in flight.
- Not run against a real nginx or Railway edge: `client_max_body_size 20m` on the VPS stack sits in front of
  the 25 MB audio limit (documented in `aura_service._apply_http_limits`).
