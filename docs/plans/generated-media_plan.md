# Plan: generated images, videos and files in chat (ADR-084)

Status: **approved by the owner 2026-12-20 ("Build media with these"), being built on
`claude/generated-media`.** Design canvas (owner's account): "AURA generated images, videos and
files in chat". Read at `main` e43a2a6.

## Goal

A chat turn can make a file (PDF, Word, Excel, Markdown, CSV), a chart, an image or a short made
video, and the person gets it in the reply as a card with a preview, Open and Download. Every made
file is also listed on a new **My files** page. Each kind is made the cheapest safe way.

## Today (from code, 2026-12-20)

- `create_pdf` (ADR-074) renders Markdown to PDF (fpdf2, Cairo fonts, Arabic shaping) and keeps the
  sealed bytes in `aura_generated_documents` (migration 0051). There is **no download route, no
  stream frame and no client UI**, so the person cannot open what was made.
- Sandboxes: Engineer tools only; the Railway broker exists but the gateway's sandbox settings are
  unset, so cloud sandboxes are off in production. The sandbox image has no chart, Office, ffmpeg or
  Arabic font packages; only the Railway runner can read binary files back.
- No image or video generation; outside inference is banned except pinned exceptions (ADR-030,
  ADR-038, ADR-081). Nothing checks generated media for safety.
- ADR-080 keeps user files in Postgres under a quota and named video as out of roadmap.
- The realtime worker (2 GB) ran out of memory on 2026-12-20, so rendering must not go there.

## User decisions (do not re-ask) — 2026-12-20

1. Documents and charts are made by built-in renderers from structured content on a render queue
   (its own small worker), not in the sandbox. No model-written code runs for them. Works on Free.
2. The sandbox makes custom-code files and made videos, **Pro and Team only**, once the owner turns
   the cloud sandbox on. It uses that person's sandbox hours.
3. Images come from **FLUX.1 schnell on Cloudflare Workers AI**, pinned like ADR-038, off until the
   owner sets the flag and token. 1024 px square, wide or tall.
4. Made videos (ffmpeg joining slides, charts, images and text, up to 30 s at 720p, 10 MB) now; **AI
   video is a later, separate decision**.
5. Files stay sealed in Postgres (extend `aura_generated_documents`). Free keeps files 30 days.
   Storage: Free 50 MB, Pro 1 GB, Team 2 GB per person. Revisit a bucket at about 20 GB in total.
6. Monthly limits per person (placeholders, owner edits them): Free 20 files and charts, 10 images,
   0 videos; Pro and Team 300 files, 200 images, 20 videos. Counted like messages.
7. If the turn used private content (Knowledge, memory, chat files), the person sees the exact image
   prompt and confirms before it leaves AURA.
8. Llama Guard (open weights, same Cloudflare account) checks every image prompt; a refused prompt
   makes nothing. Each image carries an "AI-made by AURA" mark in its file data and a badge in the
   app, and has a Report option.
9. Phone, web and desktop. Video plays inline on phone and web; desktop opens it in the system
   player. The lead agent decides automatically; the + menu also gets "Create image".

## Contract (additive)

### File reference (`FileRef`)

```json
{
  "id": "doc_<24 hex>",
  "name": "Q4 sales by region.pdf",
  "kind": "document | sheet | text | chart | image | video",
  "media_type": "application/pdf",
  "size_bytes": 184000,
  "page_count": 1,            // documents only, else null
  "width": 1024, "height": 576,   // images, charts, videos, else null
  "duration_s": 20.0,         // videos only, else null
  "language": "en",
  "ai_generated": false,      // true for images from the image model
  "has_preview": true,
  "created_at": "2026-12-20T18:00:00Z",
  "expires_at": null          // set on plans that keep files for a limited time
}
```

Kinds by media type: `application/pdf`, DOCX → `document`; XLSX, `text/csv` → `sheet`;
`text/markdown` → `text`; PNG from `make_chart` → `chart`; PNG/JPEG/WebP from the image model or the
sandbox → `image`; `video/mp4` → `video`.

### Stream (`/api/v3/chat/stream`)

- A finished step of `create_pdf`, `make_file`, `make_chart`, `create_image`, `make_files_with_code`
  or `make_video` adds `"files": [FileRef, ...]` to its `step` frame.
- The `done` frame adds `"files": [FileRef, ...]`: every file this turn made, in order. `[]` when none.
  Clients keep these in the (client-encrypted) turn data and draw cards from them.

### REST (signed-in person; another person's file is 404)

| Route | Answer |
|---|---|
| `GET /api/v3/files?limit=50&before=<cursor>&kind=<kind>` | `{"files": [FileRef + "source_kind", "source_id"], "next_cursor": str\|null, "usage": {"used_bytes", "allowed_bytes", "files", "retention_days"\|null, "month": {"files": {"used","allowed"}, "images": {...}, "videos": {...}}}}` |
| `GET /api/v3/files/{id}` | the bytes; `Content-Type` = media type; `Content-Disposition: attachment; filename*=UTF-8''<name>` |
| `GET /api/v3/files/{id}/preview` | `image/png` up to 512 px on the long side, or 404 when the file has none |
| `DELETE /api/v3/files/{id}` | 204 |
| `POST /api/v3/files/{id}/report` `{"reason": str (≤ 500)}` | 202 |
| `GET /api/v3/capabilities` | adds `"generated_media": {"files": bool, "images": bool, "code_files": bool, "videos": bool, "max_file_bytes": int}` |
| `GET /api/v3/admin/generated-media` (super admin) | `{"switches": {"files"\|"images"\|"code_files"\|"videos": {"on": bool, "reason": str\|null}, "ai_video": "not_built"}, "plans": {"<plan>": {"files", "images", "videos", "storage_bytes", "retention_days"}}, "month": {"period", "files", "images", "videos", "image_cost_usd", "stored_bytes"}, "reports": [{"id", "file_id", "kind": "report"\|"refusal", "reason", "created_at"}]}` |

A limit refusal is the existing `402 plan_limit` shape with `limit` = `files`, `images`, `videos` or
`generated_storage`; inside a turn the tool reports it to the model, which tells the person.

## Backend (`aura_backend`)

- ADR-084, amending ADR-074 (more media types, previews, expiry) and ADR-080 (short videos fit the
  Postgres quota; bucket revisit at ~20 GB).
- Migration 0064: `aura_generated_documents` gains `kind`, `preview` (sealed), `width`, `height`,
  `duration_ms`, `ai_generated`, `expires_at`; media-type check widened; `aura_generated_file_reports`.
  Additive; downgrade restores 0061's schema.
- Domain: media types, kinds, magic-byte checks per type, per-plan storage limits and expiry.
- Renderers (stdlib + Pillow, no new dependency): DOCX and XLSX written as OOXML with `zipfile`,
  CSV, Markdown, and charts (bar, line, pie) drawn with Pillow. PDF stays fpdf2.
- Tools: `make_file`, `make_chart`, `create_image`, `make_files_with_code`, `make_video`.
- Render mode: `AURA_GENERATED_MEDIA_RENDER_MODE=inline|queue` (default `inline`, one render at a
  time); `queue` sends renders to the Celery queue `render` once the owner creates `aura-render`.
- Images: `ImageGenerator` port, pinned Cloudflare adapter (FLUX.1 schnell + Llama Guard), flag
  `AURA_ALLOW_IMAGE_INFERENCE` (default off), account id and token from env.
- Sandbox media: `read_file_bytes` on the sandbox port, `/out` collector (allowed types, 10 MB each,
  8 files), sandbox image packages (ffmpeg, python3-pil, fonts-noto-core, fonts-noto-ui-core).
  Needs `AURA_GENERATED_MEDIA_SANDBOX_ENABLED` and a working sandbox.
- Plans: `files_per_month`, `images_per_month`, `videos_per_month`, `generated_storage_bytes`,
  `generated_retention_days` on `PlanLimits`; metered in `aura_usage_counters`.
- Routes above; `files` on step and done frames; capabilities; admin page data; erasure keeps
  working (`delete_all_for_owner`); beat task to purge expired files.

## Client app (`aura_client`)

- `GeneratedFileCard` under the answer for each `FileRef` (document, sheet, text, chart, image,
  video), with Open and Download; image full view (Download, Make another, Report, Delete); inline
  video (phone, web), system player on desktop; Markdown and CSV preview sheet.
- My files page in Library: type filter, storage bar, month counts, delete.
- "Create image" in the + menu (sends a prompt asking for an image).
- EN and AR strings appended to the ARB files (never reformat them; never run `dart format`).

## Console (`aura_admin`)

- AI and tools → **Generated media**: switches with the reason each is off, per-plan figures
  (read from the plan catalogue; edited with the Plan limits work), this month's counts and image
  cost, reports and refusals. EN and AR.

## Rollout

1. Merge: files, charts, cards and My files work at once (render mode `inline`).
2. Owner, optional: create the `aura-render` Railway service, then set render mode `queue`.
3. Owner: set the Cloudflare account id and token and `AURA_ALLOW_IMAGE_INFERENCE=true` for images.
4. Owner: turn on the cloud sandbox and `AURA_GENERATED_MEDIA_SANDBOX_ENABLED=true` for code files
   and videos.

## Verification

- `pytest` (default suite) and `pytest tests/architecture -q`; new tests for renderers in EN and AR,
  limits, private-prompt confirmation, safety refusal, quota and expiry, download ownership.
- `flutter analyze` and `flutter test`; console `npm run lint`, `npm run build`.
- Manual: ask for a PDF, a sheet, a chart; download each on phone, web and desktop; Arabic file;
  My files delete; Free account limits.

## Out of scope

Editing an uploaded image, public share links for files, voices and music, AI video, files from
Engineer workspaces (they keep ZIP delivery), slides (PPTX).
