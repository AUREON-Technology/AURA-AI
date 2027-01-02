# ADR-082 — Files attached to a chat stay in that chat's context

**Status:** Accepted 2026-12-20 (owner said "Build with my picks" on the plan in
`docs/plans/chat-files_plan.md`). Built and TESTED locally (`tests/unit/test_chat_files.py`);
not deployed. Off by default (`AURA_CHAT_FILES_ENABLED=false`). ·
**Amended by:** [ADR-095](095-one-reader-for-every-file.md) (any file can be attached; one AURA cannot read is kept by its name) ·
**Reads with:** AR-5 / ADR-029 (caller context), ADR-031 (images), ADR-064/066/068 (project
attachments and their reader), ADR-080 (no object storage), KAN-112 (private context skipped)

## Context

The chat box's + menu offered "Add a document to Knowledge". Knowledge is shared by every chat,
and a turn takes at most `AURA_KNOWLEDGE_TOP_K` (2) passages of `PROMPT_CHUNK_CHARS` (280) from
it, and only when they match the question. An attached image was described for one turn and
then forgotten: history keeps only "[N images attached]". People expected a file they attached to
a chat to be read by that chat, on every turn, the way they attach files in other assistants.

## Decision

A chat has its own files (`aura_chat_files`, migration 0063). Only the text the reader gets out of
a file is kept (ADR-080); the reader is `tasks/intake.read_attachment`, with OCR for images, the
same one project attachments use.

Every turn of the chat carries its files as caller evidence (AR-5): DATA, fenced with the turn's
nonce, guarded, tainting, and SENSITIVE. They are loaded by the API layer
(`api/chat_files.turn_chat_files`), fitted into a fixed room (`AURA_CHAT_FILES_PROMPT_TOKENS`,
added to the turn's prompt cap and still bounded by the provider's window) by
`domain/chat_files.fit_chat_files`: a header per file always, small files whole (newest first),
then each remaining file's opening and the parts sharing the most words with the message. They are
never written to the chat's history, for the reason `_history_message` keeps image descriptions
out of it: a file's words must not come back as the person's own.

The owner's picks (2026-12-20):

1. A file that fits the room goes in whole; a bigger one goes in as its opening plus its
   best-matching parts. What did not fit is reported (`done.chat_files[].mode`), never cut
   silently.
2. Chat only by default. "Also save to Knowledge" is per file
   (`POST /chats/{id}/files/{file_id}/knowledge`) and off until the person turns it on.
3. What the vision model says about a chat image is kept as a chat file (`Image (description)`);
   the picture itself never is (`AURA_CHAT_FILES_KEEP_IMAGE_DESCRIPTIONS`).
4. 10 MB a file (`AURA_CHAT_FILES_MAX_FILE_BYTES`); 3 files a chat on Free
   (`AURA_CHAT_FILES_MAX_FILES_FREE`), 10 elsewhere (`AURA_CHAT_FILES_MAX_FILES`). The text counts
   against the plan's storage like a Knowledge document, and is given back to the same meter
   (`storage_workspace`) when the file or the chat is deleted.
5. When no provider may take SENSITIVE content but one could answer without the files, the files
   are left out and the `done` frame says `chat_files_skipped`. They never go to a provider whose
   ceiling is below SENSITIVE.
6. The chat on phone, web and desktop first. Helper agents (ADR-079) get no caller context and so
   no files; the leading agent does. Engineer project attachments are unchanged.

Ranking parts is lexical (shared words) in this first version; vectors per chat were in the plan
and are left for later, because a chat's files are few and short enough that the words of the
question pick well, and a per-chat index would add a store to delete from.

## Consequences

- A chat with files is SENSITIVE on every turn, so it needs a provider allowed private content
  (`AURA_PROVIDER_<NAME>_MAX_DATA_CLASSIFICATION=sensitive`) to use them.
- Deleting a chat (`DELETE /api/v3/chats/{id}` and `DELETE /api/v3/sessions/{id}`) deletes its
  files; account erasure has a `chat_files` step; `/me/export` leaves them out, with the reason in
  `security/owner_tables.py`.
- The non-streaming `/chat` carries the files too, but only `/chat/stream`'s `done` frame reports
  per-file modes.
