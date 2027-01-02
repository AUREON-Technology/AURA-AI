# Plan: AURA accepts and handles every file type

Status: **approved by the owner 2027-01-02 ("Build three drafts"): draft pull requests 1 to 3 below, with the six picks.**
Merging, switching on the file reader service in Railway and draft 4 (describing pictures) each need the owner's own yes.

## Goal

A person can add any file to a chat, to the Library or to a project in Code, and AURA says plainly what it could read of it.
The three places behave alike, on the phone, the website and Windows.

## User decisions (do not re-ask)

Recorded 2027-01-02.

1. **Pictures** are described by a small model on AURA's own server, tested first and shown to the owner (draft 4). Until then
   the words in a picture are read and nothing more. Pictures never go to an outside company.
2. **Files are opened in a separate private file reader service** (draft 3), away from the server that answers chats.
3. **AURA keeps only what it read**, never the file (ADR-080 stands).
4. **25 MB a file**, in all three places.
5. **Recordings:** the first 30 minutes of each. 30 minutes a day on Free, 3 hours a day on Pro and Team. Both can be changed.
6. **No virus scanner now.** AURA never runs a file, keeps it or passes it on.

## Draft 1, server (branch `claude/all-file-types-server`, ADR-095)

- `knowledge/file_types.py`: what a file is, by its content; text decoded in the alphabet it was written in.
- `knowledge/table_totals.py`, `rich_text.py`, `file_text.py`: totals over every row; RTF and OpenDocument; email, e-books,
  notebooks. Standard library only.
- `tasks/intake.py` is the one reader for chat, Library and projects; `tasks/file_reading.py` runs it, two files at a time.
- Chat: any file is kept, by name and details when it cannot be read, for an app that sends `any_type=true`. New
  `GET /chats/{id}/files/{file_id}` returns what was read.
- Library: takes every type, by content. Its list says what each document was and how much of it was read.
- The real size limits now match the advertised ones (chat 10 MB, project 25 MB; a flat 5 MB cap used to win).
- Migration `0076`: `state` and `details` on `aura_chat_files`. Additive, and it goes back.

## Draft 2, apps (branch `claude/all-file-types-app`, after draft 1)

- The + menu, Files in this chat, a file still being read, *What AURA read*, a file AURA cannot read, Library with several
  files at once, New build. English and Egyptian Arabic.
- An older server keeps today's screens. Phones and Windows need a new build.

## Draft 3, the file reader (branch `claude/all-file-types-reader`, after drafts 1 and 2, ADR-096)

- A private Railway service with LibreOffice, ffmpeg, an archive opener and a speech model: older Office files, RAR and 7Z,
  Outlook messages, iPhone photos, Photoshop previews, databases, recordings and film. One closed process for each file, with no internet, no keys and no saved data.
- Limits: 1.5 GB of memory a file; 1 minute for a document, 10 for scans, 20 for recordings (the plan said 10:
  30 minutes of speech takes about 10 to 12 on a shared processor, too close to stop at); 100 files and 50 MB unpacked.
- Chat and Library files go up to 25 MB, as projects had.
- Off until its address is set. Switching it on, the owner's: create `aura-file-reader` from `deploy/railway/services.json` with a
  `READER_SECRET`, then set `AURA_FILE_READER_URL` and `AURA_FILE_READER_SECRET` on AURA-AI. If it is down, what the server can read itself is read as today, and the rest says *Try again*.

## Contract

Additive only. New: the `any_type` query parameter (chat and Library uploads), `state`, `details` and `reason` on files,
`GET /chats/{id}/files/{file_id}`, `file` on Library documents, `202 {reading}` and the `reading` list in the Library (only for `any_type=true`),
`GET /agents/tasks/attachments/{id}`, `any_type` and `reads_media` in `GET /capabilities`. An older app attaches
exactly what it can today and gets the same refusals; a file a newer app attached shows there as left out.

## Rollout order

Draft 1 (restarts AURA once), then draft 2, then draft 3. Each works without the ones after it.

## Manual test, once live

1. Attach a Word file, an old `.xls` and a RAR in a chat. Each card says what was read (the last two need draft 3 on).
2. Attach a CSV saved by Excel in Arabic and ask for a name in it. It is spelled right.
3. Ask for the total of a column in a sheet with thousands of rows. It matches Excel.
4. Attach a 10-minute Arabic recording, keep chatting, then ask about it (draft 3).
5. Rename a program to end in `.pdf` and attach it. AURA warns and does not open it.
6. Attach a design file. The card says *Name and details only* and how to get it read.
7. Attach a file over the limit. The app refuses it before uploading, with the reason.
8. Add three files to the Library at once and ask about one in a new chat.
9. Switch the app to Arabic and open *Files in this chat*.
10. Open the old phone app. Attaching a PDF works as it does today.

## Out of scope

Keeping or downloading the original file, files over 25 MB, a virus scanner, telling speakers apart, and documents that come
from a company's connected systems (they keep their own list of types).
