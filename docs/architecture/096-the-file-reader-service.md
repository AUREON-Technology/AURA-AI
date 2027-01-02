# ADR-096 — A separate service opens the files that need other programs (amends ADR-095)

**Status:** Accepted 2027-01-02 (owner: "Build three drafts"); built, not deployed, **off until its address is set** · **Amends:** [ADR-095](095-one-reader-for-every-file.md) (what stays named only) · **Reads with:** ADR-080 (no file storage), ADR-031 (people's content stays on AURA's servers), ADR-043 (short-lived records in the shared cache) · **Plan:** [`all-file-types_plan.md`](../plans/all-file-types_plan.md)

## Context

After ADR-095 every file is taken, but Office files from before 2007, RAR, 7Z, Outlook messages, iPhone photos, recordings and
film are only named. Opening them needs LibreOffice, ffmpeg, an archive library and a speech model. These are large programs
with a long history of faults in how they open files, and the server that answers chats holds every key AURA has.

## Decisions

1. **A private service of its own** (`aura_file_reader/`, `Dockerfile.reader`). It has no public address, no database, no model
   key and no AURA secret but the one it is called with. The gateway reaches it over Railway's private network.
2. **One process for each file,** under a user id of its own, with an empty environment, a folder that is removed afterwards,
   1.5 GB of memory and a time limit: 1 minute for a document, 10 for scans, 20 for recordings. A kernel filter takes away
   every network socket, so a file that takes the process over can reach nothing. No container runtime is needed for this.
3. **One reader still.** The service runs `tasks/intake.py`, the same code as the gateway, with an *opener* that turns a file
   into text, a picture or a file the reader already knows. The two places cannot disagree about a file.
4. **The gateway reads what it can itself.** Only a file that needs a program is sent. If the service is off or down, the rest
   works as before. A file that needed it says *Try again* when it is down, and is kept by name when it is off.
5. **Long reads do not hold an upload.** The gateway waits 12 seconds. After that the file is stored as `state: reading`, with a
   ticket in its details that no app sees. Whoever next looks at the file, or the worker that took it, finishes it; the change
   from *reading* is a single conditional write, so two lookers store it once.
6. **Recordings:** speech is written down by Whisper small on the service's own processor, language detected (a doubtful one is taken as
   Arabic or English), one at a time. The
   first 30 minutes of each file are heard. Each person has 30 minutes a UTC day on Free and 3 hours on Pro and Team. What was
   set aside and not used is given back. Film adds the words on pictures taken from it at even steps.
7. **Nothing is kept.** A file is deleted when it has been read, a result when the gateway has it, and anything left after 6
   hours. The logs hold a file's type, size and time, never its name or words.
8. **25 MB for chat and Library files too,** as projects had (owner decision).

## Alternatives rejected

- **The cloud sandbox (ADR-074 to ADR-076).** It is made for a person's own code: it starts in seconds, costs by the hour, and is
  counted in their plan. Opening a letter should not use up someone's coding hours.
- **Installing the programs in the gateway's image.** About 1.5 GB more in every worker, and a fault in one of them would run
  beside the keys.
- **An outside transcription company.** People's recordings stay on AURA's servers.
- **Whisper large.** About six times slower on a processor. Small wrote 81% of the words right on
  six recordings of Egyptian speakers reading aloud (`tests/file_reader/speech_check.py`); talk in dialect will be lower. The model is
  one setting (`READER_WHISPER_MODEL`) and can change without the gateway knowing.
- **A queue in Redis.** The service would then need a key to the cache that holds sign-ins.

## Consequences

- The owner creates the service once (`deploy/railway/services.json`, `aura-file-reader`), about $3 a month while little used.
  Then `AURA_FILE_READER_URL` and `AURA_FILE_READER_SECRET` on AURA-AI switch it on, and removing the address switches it off.
- It answers on IPv4 and IPv6 alike, as Railway's private network needs. One copy of the service. If it restarts, files being read are lost and say *Try again*. Nothing else notices.
- The image carries the speech model at one commit, so building needs huggingface.co once and reading needs no network.
- A photo with no words in it is still kept by name. Describing pictures is the plan's draft 4.
- `file-reader-ci.yml` builds the image on every change to it and reads real files through the running service.
