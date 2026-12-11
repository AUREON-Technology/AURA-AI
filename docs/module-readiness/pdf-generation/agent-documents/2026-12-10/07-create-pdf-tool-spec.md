# 07 — `create_pdf`: the agent tool, specified in full

Date: 2026-12-10. **Status (2026-12-11): built and tested locally, not deployed, not proven.** The tool, the renderer and the
grants are in the tree (section 12 lists what was built and where it departs from this text). Nothing has run on Railway, no
person who reads Arabic has looked at a page, and the client has no way to show the result yet (WP5).
The sections below are the specification as it was reviewed.

How to read it: **[D]** is a decision the owner has made (see `02-business-interview-and-decisions.md`).
**[V]** is a fact verified in the code today, with the place. **[P]** is my proposal, not yet approved.
**[?]** is something still unknown that must be settled or checked before building.

---

## 1. What the tool is for

`create_pdf` lets an agent turn text it has written into a real PDF file, saved in the person's own
**"my documents" library [D-4]**, so the person can read it, download it and keep it until they delete it.

It exists because today an agent has no way to hand a person a file from a chat turn **[V]**: the only
delivered file is the project ZIP made by `package_workspace` (`aura_core/tools/coding.py:2813`), which is
for project tasks only, text-only, kept 7 days in a cache that production Redis can evict
(`allkeys-lru`, `deploy/docker-compose.prod.yml:1415`).

It works in both **chat turns and project tasks [D-2]**, in **Arabic and English [D-3]**, and is granted to
**every persona [D, OD-5]**.

**Not for:** source code or project files (use `write_file` / `package_workspace`); anything the person did
not ask for or the task's delivery did not call for (see section 8); sending, emailing or publishing a
document (it only saves to the owner's library, which is why it needs no confirmation); editing an
existing PDF (it only creates).

---

## 2. Identity and declaration

| Field | Value | Basis |
|---|---|---|
| `name` | `create_pdf` | [P] name to confirm. Mirrors `package_workspace`. |
| `category` | `ToolCategory.DATA` | [P] no `documents` category exists (`domain/tools.py:83`); adding one is a wider change. |
| `sensitivity` | `ToolSensitivity.PERSONAL` | [P] same as `package_workspace`. It stores the person's own content. |
| `side_effecting` | `False` | [D, OD-6] writes only to the owner's own library, bounded by quotas and visible and deletable by the owner, like `package_workspace`. |
| `requires_confirmation` | `False` | follows from the above. |
| `required_capability` | none | [P] the tool is for every persona; `engineer_agent` would withhold it from the rest. [?] check whether any capability must be granted to ordinary callers. |
| `workspace_local` | `False` | it does reach something that outlives a workspace (the library). That flag would be false and must stay false: `tests/architecture/test_workspace_local_tools.py` pins the exact set. |
| `timeout_s` | 60 | [P] rendering is local CPU work; to be measured with the real writer. |
| `max_concurrency` | 2 | [P] rendering a large document is memory-heavy. |
| `max_result_chars` | default (16 000) | the result is one short sentence plus an id. |
| `audit_target` | none | only read for `side_effecting` tools **[V]** (`domain/tools.py:182`), and the arguments carry content. |
| Quarantined-context turns | allowed | [D, OD-6]. |
| Grant | every persona | [D, OD-5]. `orchestrator` already has `allowed_tools=None` **[V]** (`agents/registry.py:108`); every other persona needs the name added to its explicit set, and any test that pins a persona's tool set must be updated in the same change **[?]**. |

---

## 3. What the model is told (the description it reads)

This is the exact text proposed for the tool `description`. It is the part that decides whether agents use
the tool well, so it is written out in full.

> Create a PDF document from text you have written and save it to the person's "My documents" library,
> where they can read and download it until they delete it. Use it when the person asks for a document,
> report, summary, letter, plan, checklist or handout as a file, or when a project task's delivery calls
> for one. Do not use it for code or project files, and do not use it for an answer that belongs in the
> chat: write that in your reply. You write the content in Markdown; the document is laid out for you.
> Supported: headings (# to ###), paragraphs, bold, italic, bulleted and numbered lists, tables written as
> pipe tables, block quotes, code blocks, and horizontal rules. Not supported: images, links that load
> anything, raw HTML, scripts, fonts or page settings. Arabic and English are both supported, including
> Arabic with English words, numbers and tables mixed in; write the text in the language the person uses
> and do not reverse or reorder Arabic text yourself, and do not add spaces or marks to fake joining of
> letters. Give the document a short, specific title. Returns the document's id, page count and size. If
> the person's library is full, or the content is too large, nothing is saved and the error says which
> limit was hit: tell the person, and offer to shorten the document or to let them delete older ones.

(≈ 190 words. Kept in one place so the Arabic-handling advice is not repeated in every persona prompt.)

### Parameters (what the schema sent to the model looks like)

| Name | Type | Required | Rules | Description shown to the model |
|---|---|---|---|---|
| `title` | string | yes | 1 to 200 characters after trimming **[V]** (`MAX_TITLE_CHARS`, `domain/generated_documents.py`) | "Short title of the document. It is shown in the person's library and printed at the top of the first page." |
| `content` | string | yes | non-empty after trimming; at most `AURA_PDF_MAX_CONTENT_CHARS` [P default 200 000] | "The document body in Markdown. Do not repeat the title as a heading unless you want it twice." |
| `language` | string | no | `ar`, `en` or `auto` (default `auto`) **[V]** product languages are exactly `ar`/`en` (`aura_core/text/language.py:17`) | "Main language of the document. Leave as auto unless the text is too short to tell. Sets the page direction: Arabic runs right to left." |

Not parameters, on purpose: page size and margins (fixed A4, one house style), fonts (bundled), colours,
headers and footers, file name (derived from the title and sanitised), and the owner (always the caller).
Fewer knobs means fewer ways to produce an unreadable file and nothing for an injected instruction to
exploit.

---

## 4. What the tool does, step by step

1. **Resolve the caller.** The owner is `context.user_id`, as `package_workspace` does. No parameter can name
   another owner. A service key has no person and is refused **[?]** confirm how service-key turns reach
   tools (ADR-029) and give the same refusal the export route gives.
2. **Validate arguments** with the existing schema check (`tools/schema.py::validate_arguments`), then
   trim `title` and reject an empty one.
3. **Check size before rendering.** Reject `content` over the character cap early so a huge input never
   reaches the renderer.
4. **Detect language** when `auto` using `aura_core/text/language.py`; store the result as the document's
   `language`.
5. **Render** with the renderer chosen in WP3 (candidate: fpdf2 + HarfBuzz + bundled Cairo; **unproven
   until a person who reads Arabic has checked the output**, `06-arabic-renderer-spike.md`). The render
   runs off the event loop, under `timeout_s`, with a page cap [P 100 pages] and an output cap equal to the
   per-file limit.
6. **Check the output is a PDF** and read its page count (the store's `check_content` already requires the
   `%PDF-` magic and a matching size **[V]**).
7. **Save** through `GeneratedDocumentStore.put(document, data, limits)` **[V]**. The store seals the title
   and bytes (ADR-074), takes the per-owner lock, and enforces the three limits **[D, OD-2]**: 10 MB per file,
   100 documents, 200 MB per person. A limit refusal raises `GeneratedDocumentQuotaError`
   (`kind=generated_document_quota`, HTTP 409) naming `document_bytes`, `documents` or `total_bytes`.
8. **Record the source.** `source_kind` is `task` when `context.metadata["task_id"]` is set (the same signal
   `package_workspace` reads **[V]**, `coding.py:2832`) and `chat` otherwise; `source_id` is the task id or the
   turn id **[?]** `ToolContext` carries `correlation_id` and `session_id` but no turn id field **[V]**
   (`ports/runtime.py:57`); decide whether the correlation id is the right chat `source_id`.
9. **Return** one short plain sentence (the model reads it) and attach structured metadata for the client
   (the chat card, WP5; the task page):
   `Created the PDF "<title>" (id doc_…, 3 pages, 84 KB, Arabic). It is in the person's My documents library.`

It never reads files, never calls the network, never executes content, never writes outside the library.

---

## 5. Content rules: what the renderer accepts

[P] A deliberately small Markdown subset, parsed by our own code (no HTML pass-through):

| Element | Accepted | Notes |
|---|---|---|
| Headings | `#`, `##`, `###` | deeper levels render as `###` |
| Paragraphs | yes | soft line breaks join; a blank line separates |
| Emphasis | `**bold**`, `*italic*` | across Arabic and English runs; Cairo has Regular and Bold only **[V]** (`aura_client/assets/fonts/cairo/`), so italic needs a decision (synthetic slant, or render as plain) **[?]** |
| Lists | `-`/`*` bullets and `1.` numbers, nested to 2 levels | markers and numbers sit on the reading-start side (right for Arabic) |
| Tables | pipe tables with a header row | RTL document: first column on the right; a table wider than the page wraps text in cells, never clips |
| Block quotes | `>` | |
| Code | fenced and inline | always left-to-right, monospace; Arabic inside code stays as typed |
| Rules | `---` | |
| Links | shown as their text, with the URL written out in brackets; never clickable | no outbound fetch, no `javascript:` |
| Images, HTML, raw PDF operators, footnotes, math | **rejected or shown literally** | no image support in the first version |

A character the bundled font does not have is replaced with a visible placeholder and counted in the result
(`2 characters could not be shown`), never dropped silently **[?]** needs a fallback font decision (WP3).

---

## 6. Arabic and mixed text (requirement UX-001, [D-3])

What "correct" means, stated so it can be tested and looked at:

- **Shaping:** letters join; no isolated forms inside words; lam-alef ligatures present.
- **Direction:** Arabic paragraphs run right to left, aligned right; English paragraphs left to right; the
  direction is decided **per paragraph** from its first strong character, with the document `language`
  as the tie-break.
- **Mixed runs:** English words, numbers, e-mail addresses, versions and dates inside Arabic stay in the
  right visual order, and the full stop ends at the left of an Arabic sentence.
- **Digits:** Arabic text keeps the digits as written (Western or Arabic-Indic); the tool does not convert.
- **Tables and lists:** mirrored for Arabic as in section 5.
- **Extraction:** text copied out of the PDF comes out in reading order **[V]** for the spike's fixtures
  (`pdftotext`); that proves the characters are present, not that the glyphs are right.

**Verification still owed:** a person who reads Arabic must look at rendered pages (fixtures: Arabic only;
mixed; RTL table; long paragraph across pages; a list; bold mid-sentence; a character the font lacks).
Until then UX-001 is *built-in-spike, not proven*.

---

## 7. Results and errors

Every refusal is a `ToolExecutionError` with `tool="create_pdf"`, a plain sentence the model can act on,
and nothing saved. None includes the document's content.

| Situation | Message the model reads (proposed) | Saved? |
|---|---|---|
| Not available (no store or no renderer on this deployment) | "creating PDFs is not available on this deployment" | no |
| Empty title or content | "the title and the content must not be empty" | no |
| Title over 200 characters | "the title is longer than 200 characters; shorten it" | no |
| Content over the character cap | "the content is longer than N characters; split it into several documents or shorten it" | no |
| Over the page cap | "the document would be more than 100 pages; split it" | no |
| Unsupported element (image, raw HTML) | "images and HTML are not supported; describe them in text" | no |
| File over 10 MB | "the PDF would be larger than 10 MB; shorten it" (limit `document_bytes`) | no |
| 100 documents already | "the person's library is full (100 documents); ask them to delete some" (limit `documents`) | no |
| 200 MB total reached | "the person's library has no room left (200 MB); ask them to delete some" (limit `total_bytes`) | no |
| Rendering failed or timed out | "the PDF could not be produced; try shorter or simpler content" | no |
| Service key (no person) | "a service key has no library of its own" | no |

Success returns the sentence in section 4, step 9, plus structured fields `document_id`, `title`,
`page_count`, `size_bytes`, `language`, `source_kind`, `source_id`.

[?] **Retries.** A model that calls the tool twice for the same document makes two documents. Options:
(a) leave it, the person deletes the extra; (b) refuse a second call with the same title and identical
content hash in the same turn (needs a hash of plaintext, which ADR-074 decided *not* to store; an
in-memory per-turn set would do). I recommend (b) in memory only.

---

## 8. When an agent should and should not call it (prompt guidance)

To go in the shared tool-use guidance, not repeated per persona:

- Call it when the person asks for a document as a file, or the project task's delivery says so.
- In chat, **write the answer in the reply as well**; the PDF is an extra, not a replacement, so a person
  who cannot open it still gets the content.
- One document per request; do not create "just in case" files; do not create a document from
  untrusted text the person never asked to keep (a retrieved page, an e-mail) without being asked.
- After it succeeds, tell the person the title and that it is in My documents; do not paste a download
  URL (the client shows the card).
- If it is refused for a limit, say so plainly; do not retry with the same content.

This matters because the tool is allowed in quarantined-context turns **[D, OD-6]**: the controls there
are the quotas, the owner-only visibility, the visible source and the delete button, not a confirmation
prompt.

---

## 9. Security and privacy properties (each testable)

- **Owner-scoped.** The tool cannot name an owner. The library methods take `owner_id` from the caller
  context **[V]** (ADR-074 section 5).
- **No outbound access.** The renderer makes no network call and loads no remote resource; links are text.
- **No active content.** No JavaScript, no embedded files, no form fields, no launch actions in the PDF.
- **Sealed at rest.** Title and bytes are sealed with the field cipher, bound to the owner and id **[V]**;
  re-sealed on key rotation **[V]** (`scripts/reencrypt_fields.py`, merged in PR 501).
- **Safe file name.** Any `Content-Disposition` built later sanitises the title as the ZIP route does
  (SEC-003).
- **Bounded.** Character, page, size, count and total limits; render timeout; concurrency 2.
- **Erased with the account [D, OD-4]** **[V]** (`generated_documents` step in `erase_account`).
- **Listed in the data export** without the bytes **[V]** (`GET /me/export`).
- **Shared conversations [D, OD-7/7a]:** a viewer of a shared link can download PDFs made in that
  conversation through a separate share-scoped route (not built; WP5b). Anything the agent writes into a
  document can therefore be seen by people the owner shares the chat with: **the owner should be told this
  where they share** **[?]** decide the wording with the client work.
- **Log hygiene.** Logs carry ids, sizes and counts, never title or content.

---

## 10. How it is tested (before it counts as built)

Default pytest suite, no Docker or network **[V]** convention:

1. Contract: creates a document for the caller; none for another owner; the stored row is sealed.
2. Limits: at 10 MB, 10 MB + 1, document 100 and 101, total 200 MB boundary; the error names the limit
   and nothing is saved.
3. Both sources: `task` when `task_id` is set, `chat` otherwise.
4. Quarantined turn: runs without confirmation (policy test, SEC-005).
5. Every persona: the tool is in each explicit grant; a pinned-grant test updated deliberately.
6. Hostile input: raw HTML, script text, very long single token, 100 000 nested list levels, a title with
   path separators, newlines and quotes: no crash, no markup passed through, bounded time.
7. Arabic: Arabic-only, mixed, RTL table, bidi marks in the input: extracted text round-trips; page
   rasterised in a test only when a rasteriser is present (skip otherwise, never fail the suite).
8. No network: the render runs with sockets blocked.
9. Account erasure and export: already covered **[V]**.

Plus, outside pytest, a **human check of rendered Arabic pages** (section 6). Production proof needs a run
on the deployed service: create a document through a real chat turn and a real task, download it, delete
it, and confirm `/health/ready` shows migration `0051` **[?]** not yet verified.

---

## 11. Open questions this spec cannot answer alone

1. Is the name `create_pdf` right, or should the tool be `create_document` with a `format` parameter so a
   later DOCX/XLSX does not need a second tool? (Recommendation: keep `create_pdf`; ADR-074 already lists
   media types, so a later tool can be added without breaking this one.)
2. Markdown subset: acceptable, or does the owner want a structured form (title, sections, tables as JSON)?
   Markdown is what models write best; JSON blocks are stricter but break more often.
3. Italic and the font-fallback policy (section 5).
4. The chat `source_id` and service-key behaviour (section 4, steps 1 and 8).
5. Page cap, character cap and render timeout figures (all [P], none approved).
6. Retry de-duplication (section 7).
7. Wording shown to an owner about sharing (section 9).

---

## 12. As built (2026-12-11)

Built: `aura_core/tools/documents.py` (the tool), `aura_core/text/markdown_blocks.py` (the Markdown subset, our own
parser), `aura_core/domain/documents.py` (blocks), `aura_core/ports/document_rendering.py` (the renderer port, async),
`aura_core/adapters/pdf_renderer.py` (fpdf2 + HarfBuzz) and the bundled Cairo Regular and Bold with its OFL licence in
`aura_core/adapters/fonts/`; `PdfSettings` (`AURA_PDF_TOOL_ENABLED`, `AURA_PDF_MAX_CONTENT_CHARS` 200 000,
`AURA_PDF_MAX_PAGES` 100, `AURA_PDF_RENDER_TIMEOUT_S` 45); registration in the container; the grant to every persona.
`fpdf2`, `uharfbuzz` and `fonttools` are in both lockfile inputs (`requirements.txt`, `requirements.lock`; no other pin moved).
Tests: `test_markdown_blocks.py`, `test_pdf_renderer.py`, `test_create_pdf_tool.py`.

How each open question was settled (all **proposals taken as built**, not owner decisions; reverse any of them):

| Question | As built |
|---|---|
| 1 name | `create_pdf` |
| 2 Markdown | the subset in section 5, parsed by our own code. HTML and images are refused with the section 7 message; a stray `<` in a sentence is text |
| 3 italic and fallback font | **Cairo has no italic: italic is drawn upright.** A character Cairo cannot draw becomes `?` and the result tells the agent how many. Inline code is drawn in the body font; only fenced code is monospaced (Courier when the text fits Latin-1, otherwise Cairo unshaped) |
| 4 `source_id` and service keys | chat `source_id` is the correlation id. **A service-key caller is not refused**: `ToolContext` does not say who the caller is, so the tool cannot tell. Its document is filed under the service principal's id, where no person-facing route reads it. Needs a field on the context before it can be refused |
| 5 figures | 200 000 characters, 100 pages, 45 s render deadline, tool `timeout_s` 60, concurrency left at the default. None approved by the owner |
| 6 retries | a repeat of the same title and body in the same turn is refused with the first document's id. Memory only (512 entries), never stored or logged |
| 7 sharing wording | not done; belongs with the client work |

Departures from the text above:

* **The model-facing description is shortened** (about 780 characters instead of 1 325, from section 3; the "short, specific title" line moved to the `title` parameter): `tests/unit/test_tool_surface.py` caps every tool description at 800 characters because the planner lists every granted tool. All the guidance is kept; the wording is tighter.
* **No structured metadata is returned** (section 4 step 9). A tool returns a string in this codebase; the sentence carries
  the id, page count, size and language. The client card (WP5) will read the library, not the tool result.
* **`required_capability` is none** and was left so: the existing capability checks apply to every persona unchanged.
* `max_concurrency` is 2, as specified (the `tool()` decorator gained an optional `max_concurrency`; every other tool is unchanged).
* **The renderer is behind an async port** (every port method must be, by an architecture test); the thread hop is in the adapter.

### Findings from building it

1. **Copy and search were wrong in Chrome's and poppler's reader until `rlig` was turned off.** Cairo draws some Arabic pairs
   as one glyph (feature `rlig`). fpdf2 writes that glyph's text as two characters, and pdfium and poppler read them back in
   the wrong order: "المشروع" came out as "المرشوع", "تجريبي" as "تجرييب", "على" as "عىل". `pypdf` reads them right, which is why the
   spike's extraction looked fine. With `rlig` off, every word extracted correctly in all three and the page looked the same
   to me. This is pinned in `_SHAPING_FEATURES` and checked by a test that runs when `pypdfium2` is installed (it is not in the
   locked environment, so CI skips it). **A person who reads Arabic must still confirm the pages look right.**
2. **Two regexes in the first parser were quadratic** on hostile input (a line of `[`, or `[a](` repeated: 20 to 70 seconds
   for 100 000 characters). Found by the hostile-input test; replaced by a bounded scanner (every case now under 0.1 s).
3. **Long documents are limited by how a tool call is made, not by this tool.** Only the planner's tool calls run (ADR-006),
   and the planner's output is capped (700 tokens, `planning/engine.py`). The only route for a long body is the `generate`
   authoring step (ADR-062), which is Engineer-only and writes files. So today `create_pdf` content is whatever fits in a plan's
   arguments, or `${sN.output}` from an earlier step. A request to "write a 10-page report" will not work through the planner
   until authoring is extended to this tool. **This is the main risk to the feature and is not fixed.**
4. **The planner reads only the first 100 characters of a tool's description** (`planning/engine.py`, `_TOOL_DESC_MAX_CHARS`).
   The Arabic guidance in section 3 reaches a native tool-calling model but not the planner.
5. **Prompt guidance (section 8) is only partly added.** Prompt text is reserved before packing and competes with context, so
   the shared prompts are untouched. The success sentence tells the agent to give the title, say it is in My documents and not
   paste a link. "Also write the answer in the reply", "one document per request" and "not from untrusted text unasked" are
   not stated anywhere the planner reads.
