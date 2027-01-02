# ADR-064: project intake — any file, read in full; one place to start a project

Status: Proposed (built and tested on the in-memory substrate; **no real model has planned from an
attachment**, nothing is deployed, and no CI run has executed it)

Amended by: [ADR-095](095-one-reader-for-every-file.md) (the same reader for chats and the Library, files known by their
content, more types read, and an archive inside an archive opened once)

## Problem

Audit finding COMP-006:
- **Four formats.** Chat uploads accepted only PDF, Markdown, text and HTML.
- **Chunks, not the spec.** An upload went into the knowledge corpus, and each turn retrieved only
  two chunks of it.
- **No files on tasks.** The task page took text only.
- **Readers the person could not reach.** The backend could already read Word, PowerPoint and Excel
  files, but no user path led to those readers.

UX findings:
- UX-01: starting a project was an unlabelled icon.
- UX-02: the composer was a bare four-line field.
- UX-09: GitHub was a separate Settings page, with no repository picker.

Owner decision D-5: accept **all types and formats**.

## Decision

### Reading (`tasks/intake.py`, `read_attachment`)

"All types" cannot mean every binary is understood. So:

- **Read in full:** everything the platform already reads, through the shared `read_source_bytes`:
  - PDF, with OCR where an engine is configured;
  - Word, PowerPoint and Excel;
  - any text: Markdown, code, JSON, YAML, CSV, HTML.
- **ZIP:** opened one level deep:
  - limits: 100 members, 50 MB expanded, 25 MB a member;
  - reading stops at a limit and says so; the reader never trusts a header's claimed size;
  - member names are made safe (no `..`, no absolute path);
  - nested archives are listed, not opened, whatever their name.
- **Images, audio, video, executables:** accepted and named, with status `unreadable` and a reason,
  **never guessed and never silently dropped**.

### Upload and attach (`POST /agents/tasks/attachments`, `tasks/attachments.py`)

- **Upload:** one file of up to 25 MB, read at once. The answer is
  `{id, name, bytes, kind, status, chars, notes, members}`. The text is kept, owner-scoped, in the
  shared cache for 24 h (ADR-043: no table, by decision).
- **Attach:** `POST /agents/tasks` takes `attachments: [id]` (up to 20).
- **How the text reaches the turn:**
  - each attachment's whole text joins the turn as caller context: DATA, guarded and fenced
    (ADR-006, AR-5), in order;
  - it is preceded by an entry naming the file in any script, and followed by a plain note for
    anything unread;
  - there are up to 60 entries (about 120k characters); more is
    `422 attachments_too_large`, naming the files, never a silent cut.
- **Ownership:** another person's attachment id is 404.
- **Carried forward:** plan approval and revision carry the attachments to the next task.

### Repositories (`GET /api/v3/integrations/github/repos`)

The person's own linked account (the per-user client) lists the repositories it can push to,
newest push first, filtered by `GITHUB_ALLOWED_REPOS` where set. It answers
`409 github_not_connected` when none is linked. This needed a new port method,
`CodeHostClient.list_repositories`.

### The app

`NewProjectPage` (`/engineer-tasks/new`) has:
- the spec, with a counter against 32,000 characters;
- **Attach files**, with a status per file and Retry / Remove;
- **Where it runs:** Cloud or This computer;
- **Delivery:** a GitHub repository picker, Connect GitHub when none is linked, and a validated
  base branch.

A labelled **New project** action on the Engineer page, the tasks page and the command palette
leads to it.

## Found in passing (fixed here)

- **Seams lost whitespace.** Context entries are trimmed, so a chunk cut at whitespace lost it:
  "must do" came back "mustdo". `split_context_text` now cuts only between two non-space
  characters. It is used for attachments and for the plan hand-off (ADR-061).
- **Some file names were refused.** A context `source` allows only `[A-Za-z0-9_-.:/ ]`, so a file
  named with parentheses or in Arabic would have been refused. `safe_context_source` makes the
  label valid; the real name travels in the text.

## Not built, or not proven (stated, not hidden)

- **No OCR for standalone images or transcription for audio yet.** Those engines exist behind tools
  (`ocr_image`, `transcribe_audio`), but intake reports images and audio as unreadable rather than
  calling them.
- **The raw bytes of an unreadable file are not kept.** The Engineer cannot place an attached image
  into the project's workspace as an asset yet.
- **"This computer" is offered whether or not a desktop is paired.** The page says it needs AURA
  Desktop; nothing checks the pairing before submission.
- **The 120k-character cap is the turn's, not the model's.** On a small-window model (the CPU tier's
  8k) the kernel's context budget still trims what reaches the prompt.
