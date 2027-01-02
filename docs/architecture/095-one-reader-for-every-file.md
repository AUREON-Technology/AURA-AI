# ADR-095 — One reader for every file, by what it is (amends ADR-064 and ADR-082)

**Status:** Accepted 2027-01-02 (owner: "Build three drafts"); built, not deployed · **Amended by:** [ADR-096](096-the-file-reader-service.md) (the files that stay named only) · **Amends:** [ADR-064](064-project-intake.md) (what the reader opens), [ADR-082](082-chat-files-in-context.md) (a file with no text was refused) · **Reads with:** ADR-080 (no file storage), ADR-031 (pictures stay on AURA's servers), AR-5 (a file's words are data) · **Plan:** [`all-file-types_plan.md`](../plans/all-file-types_plan.md)

## Context

People add files in three places, and each had its own rules. A chat refused what it could not read. The Library took four
extensions and refused the Word files a chat could read. A project took everything and named the rest. Types were judged by
name in one place and by content in another, and some reads were wrong without saying so:

- A CSV that an older Windows program saved in Arabic came out as Western letters, marked *read*.
- RTF, OpenDocument, email, e-books and notebooks were read as their own code. One 385 KB sheet became 12 million characters.
- A chat file was advertised at 10 MB and a project's at 25 MB, and a flat 5 MB cap refused everything between.

## Decisions

1. **One reader.** `tasks/intake.read_attachment` reads files for the chat, the Library and projects. `FileReading` runs it off
   the event loop, two at a time in each server process.
2. **The content decides, not the name.** `knowledge/file_types.py` looks at the bytes, the names inside an archive and the
   first characters. The name only tells plain text apart. A program named like a document is called out, and never opened.
3. **Text is read in its own alphabet:** UTF-8, UTF-16, then the Arabic, Cyrillic or Western Windows alphabet, by how the
   letters fall. What is neither is binary, even without a zero byte in it.
4. **The words a person sees, not the markup.** Email with its attachments, e-books, notebooks, web pages, RTF and
   OpenDocument give their text. A project keeps a web page's or notebook's source, because there the source is the point.
5. **Totals are worked out at reading time.** A turn sees a few pages of a file, so each table's row count and its number
   columns' totals are computed over every row and always reach the model. Rows that are already totals are left out of them.
6. **Archives:** ZIP and TAR (plain, GZ, BZ2, XZ). An archive inside one is opened once. All of it shares ADR-064's limits:
   100 files and 50 MB expanded.
7. **Nothing is refused for its type.** A file AURA cannot read is kept by its name, its real type and the reason, and the model
   is told that this is all there is. Only an app that sends `any_type=true` gets this; the others keep the refusal they know.
8. **A reason is a code, not a sentence.** `details.reason` and `details.type` let each app say it in the person's language.
9. **2 million characters a file** in a chat or the Library. Past that the file is cut and says so. A project is not cut.
10. **The advertised limit is the real one,** and a test compares them for every file route.

## Alternatives rejected

- **A detection library (libmagic).** A system package for a list this short, and it cannot tell a Word file from a ZIP alone.
- **Converting everything to PDF first.** Slow, needs LibreOffice for files that are plain text inside, and loses the totals.
- **Refusing unknown types with a better message.** The owner asked for every type, and a named file can still be talked about.

## Consequences

- Recordings, film, iPhone photos, RAR, 7Z and Office files from before 2007 are still named only. They need programs this
  server should not carry, and come with the file reader service (the plan's draft 3). `aura_chat_files.state` is there for it.
- `aura_chat_files` gains `state` and `details` (migration 0076). Older rows read as finished. Going back to 0075 drops both.
- An Arabic text file stored before this stays garbled. It has to be added again.
- Reading still runs in the process that answers chats. The two-at-a-time limit bounds it; the service removes it.
