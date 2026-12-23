# ADR-084 — Files, charts, images and short videos made in chat

**Status:** Accepted 2026-12-20 (owner approved the nine picks in
`docs/plans/generated-media_plan.md`). Built and tested locally; not deployed. Images and the sandbox
tools are off until the owner turns them on. ·
**Amends:** ADR-074 (generated documents: more media types, previews, expiry, reports) and ADR-080
(Postgres-only storage: short videos fit) · **Reads with:** ADR-030 / ADR-033 (gated outside
inference), ADR-038 (pinned Cloudflare models)

## Context

A chat could already write a PDF (`create_pdf`, ADR-074), but nothing showed it in the chat and no
route let the person download it. People also ask for Word and Excel files, CSVs, charts, pictures
and short videos. The cheapest safe way differs per kind, and some cost money per use.

## Decision

1. **One library, many kinds.** `aura_generated_documents` keeps every made file, sealed with
   FieldCipher as before, with a `kind` (`document`, `sheet`, `text`, `chart`, `image`, `video`),
   size and length fields, an `ai_generated` mark, an optional sealed PNG preview (≤512 KB) and an
   optional `expires_at`. Migration 0064. Reports and safety refusals go to
   `aura_generated_file_reports` (reason sealed).
2. **Built-in renderers first.** `make_file` (PDF, Word, Excel, CSV, Markdown) and `make_chart`
   (bar, line, pie PNG) render with the standard library, fpdf2 and Pillow: no new dependency, no
   outside call, Arabic shaped right to left. They run in the web process by default, or on a
   `render` Celery queue when `AURA_GENERATED_MEDIA_RENDER_MODE=queue` and a worker serves it.
3. **The sandbox for code-made files and short videos.** `make_files_with_code` and `make_video`
   (≤30 s, 720p, H.264 through ffmpeg) run in the person's cloud sandbox, only when the sandbox is on
   and `AURA_GENERATED_MEDIA_SANDBOX_ENABLED=true`, and only on plans that include it (Pro, Team).
4. **Images: FLUX.1 schnell on Cloudflare Workers AI, off by default.** Pinned like ADR-038:
   `IMAGE_MODEL` and `IMAGE_SAFETY_MODEL` (Llama Guard 3) in `config/external_inference.py`, called
   only from `adapters/cloudflare_images.py`, only when `AURA_ALLOW_IMAGE_INFERENCE=true`. The account
   id and token come from `AURA_IMAGE_CLOUDFLARE_ACCOUNT_ID` and the variable `AURA_IMAGE_API_KEY_ENV`
   names when both are set, else from the Cloudflare account connected in the console (read from its
   vault on each call, never logged). A switch that is on with neither never stops startup: pictures
   wait, and the app hides "Create image" until one is there. Only the prompt leaves AURA. Every prompt is checked first; a refusal
   makes nothing and is recorded without the prompt. Every image carries an "AI-made by AURA" PNG
   text chunk and the app shows a badge.
5. **Private content needs a yes.** When the turn has read Knowledge, memory, goals, attached files
   or private tool output, `create_image` is held for confirmation and the person sees the exact
   prompt first (`ToolSpec.confirm_when`, `prompt_leaves_aura_with_private_content`).
6. **Limits per person, per plan.** Monthly counts (`made_files`, `made_images`, `made_videos` per
   person) and storage: Free 20 / 10 / 0, 50 MB kept 30 days; Pro and Team 300 / 200 / 20, 1 GB and
   2 GB a person, kept until deleted. Placeholder figures the owner can change in
   `AURA_PLAN_CATALOGUE`. A failed make gives its count back.
7. **Delivery.** Each finished step frame and the done frame carry `files` (FileRef). `/files`
   lists, downloads (attachment, private, no-store), previews, deletes and reports, owner only;
   another person's id is a 404. `/capabilities` says what can be made; the console's Generated
   media page shows switches, plan rules, this month's counts and reports.
8. **Storage stays in Postgres** (ADR-080). Revisit a bucket when made files pass about 20 GB.
   `DEFAULT_MAX_DOCUMENTS` rises from 100 to 1,000 a person; plan storage is the real limit now.

## Consequences

- Rotation (`scripts/reencrypt_fields.py`) re-seals previews; report reasons are not yet covered.
- Export lists made files; erasure deletes files and reports together.
- `test_no_external_inference` now allows exactly two modules naming `/ai/run`: the extraction
  adapter (ADR-038) and the image adapter.
- AI-made video (text to video) is not built; the console says so.

## Amendment (2026-12-21): after the first live picture test

- **Diagrams are drawn, not pictured.** `make_diagram` draws a workflow (2 to 12 numbered steps top
  to bottom, arrows back for loops, the exact words, Arabic right to left) with Pillow on the render
  path, as a `chart` file counted with files. `media_intent` reads a workflow, flowchart, process or
  diagram request, and a picture asked for *of* one, as `diagram`, which reaches `make_diagram`
  ahead of `create_image`.
- **Pictures are kept whole.** FLUX.1 schnell on Workers AI takes only a prompt and draws a square;
  the square is no longer cut to the shape asked for (it lost a fifth at the top and bottom), only
  scaled down if larger. Every prompt ends with "No words, letters, numbers or labels anywhere in the
  picture", and the approval card shows that prompt as sent.
- **The answer around a made file.** Tool output is fenced as data, so the tool's "say in a sentence
  what you made" was ignored and the model wrote the request out in text. The kernel now adds two
  SYSTEM notes (`_media_notes`): one for a call held for the OK (one line, no work done in text) and
  one naming the *kinds* of files made (a caption only). File names stay off the SYSTEM channel.
- **A held call is waiting, not failed.** `TurnTelemetry.tool_failed` leaves out calls held for
  confirmation, so "A tool AURA used failed" no longer shows under a turn that only asked. The app
  shows a held step as "Waiting for your OK", then "Approved, made below".
