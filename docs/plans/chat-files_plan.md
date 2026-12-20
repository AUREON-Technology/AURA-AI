# Plan: files attached to a chat stay in its context

Design canvas: "AURA chat files kept in context: plan and designs" (owner's claude.ai artifact).
ADR: `docs/architecture/082-chat-files-in-context.md`.

## User decisions (2026-12-20, do not re-ask)
1. Small files whole every turn; big files as opening + best-matching parts.
2. Chat only; per-file "Also save to Knowledge" switch, off by default.
3. Keep image descriptions (and text read from them) as chat files; never the picture.
4. 10 MB a file; Free 3 files a chat, Pro and Team 10; text counts against plan storage.
5. No private model available: answer without the files and say so under the answer.
6. Chat on phone, web, desktop first; leading agent reads files, helpers do not; Engineer project
   attachments unchanged.

## Backend (`aura_backend`)
- `domain/chat_files.py` (record, fitting), `ports/chat_files.py`, in-memory and Postgres adapters,
  migration `0063_chat_files` (additive; downgrade drops the table).
- `api/chat_files.py`: `POST/GET /chats/{session_id}/files`, `DELETE /chats/{session_id}/files/{id}`,
  `POST /chats/{session_id}/files/{id}/knowledge`; `GET /capabilities` gains `chat_files`.
- `/chat`, `/chat/stream`: optional `use_chat_files` (default true), `images[].name`; `done` gains
  `chat_files` and the `chat_files_skipped` degraded reason.
- Kernel: `TurnRequest.chat_files*`, `_admit_chat_files`, prompt cap + room, image descriptions kept.
- Chat and session delete free the files and their storage; erasure step `chat_files`.
- Settings: `AURA_CHAT_FILES_ENABLED` (false), `_MAX_FILE_BYTES`, `_MAX_FILES`, `_MAX_FILES_FREE`,
  `_PROMPT_TOKENS` (6000), `_KEEP_IMAGE_DESCRIPTIONS` (true).

## Client (`aura_client`)
- `core/ai/chat_files/chat_files_client.dart` + providers; + menu "Attach file" first; chips while
  uploading; "Files in this chat" sheet (room meter, remove, also save to Knowledge); file pill in the
  top bar; under the answer "Read N files" / left-out notices. English and Arabic strings.

## Rollout
1. Merge (owner). Migration 0063 runs on deploy.
2. Railway AURA-AI: `AURA_CHAT_FILES_ENABLED=true`; a prompt cap that fits files
   (`AURA_LLM_MAX_PROMPT_TOKENS` about 3000); a provider allowed private content.
3. Phone and web test (checklist in the PR).

## Out of scope
Storing original files, sharing a chat's files, Engineer project attachments, voice notes,
vector ranking per chat.
