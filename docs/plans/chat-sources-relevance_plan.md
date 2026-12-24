# Plan: only relevant, safe sources under chat replies

Status: built (2026-12-24), draft PR, not deployed. The server is tested locally; the app and the console are
checked by CI only. Not tried on a phone.

## Why

Two phone screenshots (2026-12-24): the Research Agent answered "I finished the exams" and listed
unrelated public articles, one on an adult topic, plus a source called only "Document".

- **One shared word was a match.** A three-word message sharing one word with a passage scored about
  0.41 against the 0.35 floor. The cross-encoder had timed out on a cold worker (KAN-365), so the word
  check decided alone.
- **Everything was listed when nothing was cited**, and the passages were in the model's prompt too.
- **Wikipedia sources with no topic read the most-read pages**, and nothing looked at the subject of
  an article, when storing it or when searching (the article's origin is inferred: the live database
  was not read).
- **A pinned document lost its title** on the way to the app.
- **"Actions need your OK" showed under every answer that read a public article**, against the owner's
  decision of 2026-12-20; "2 steps in 0.2 s" added up the planned steps of a 46 second wait.

## User decisions (do not re-ask)

- 2026-12-20: sources read but not used fold under "N more read, not used"; "Actions need your OK"
  shows only when an action was held.
- 2026-12-24: the plan and its designs approved ("Build the fix"): the two-word rule, no search for
  greetings and thanks, the adult filter for new and stored articles with Allow and Remove in the
  console, Wikipedia topics in place of most read, used/not used per source, real waiting time.
  When nothing matches, the reply stands alone: no line about sources or an empty library.

## Backend

| What | Where |
|---|---|
| A passage must share two of the message's content words; one is enough for a one-word question, or for a two-word one when the passage repeats that word three times. Anything less scores under the floor. A pass from the cross-encoder still counts by itself | `knowledge/retrieval.py` |
| Greetings, thanks and the like are not looked up | `planning/evidence.py` `is_small_talk`, `kernel/kernel.py` |
| Adult content by title and opening, English and Arabic; health, law, protection and study stay. Held back by the refresh, hidden by every search (stored ones too), nothing deleted | `knowledge/content_policy.py`, `learning/knowledge_refresh.py`, `knowledge/engine.py` |
| Topics for Wikipedia sources with no article, category or search: `metadata.topics`, up to 12, or defaults per language | `learning/open_apis.py` |
| `sources[].used`; pinned documents by title, listed only when used | `domain/answer_sources.py`, `text/support.py`, `domain/cag.py` |
| `done.elapsed_ms`, the whole wait | `kernel/kernel.py` |
| `PUT /admin/sources/{id}/topics`, `GET /admin/knowledge/held-back`, `POST .../allow`, `POST .../remove` | `api/admin.py` |

"Used" means cited, or that at least 40% of one sentence's content words (three or more) are in the
passage. An answer in another script than the passage cannot be judged that way and counts as used.

No migration: topics, the held list and the allowed ids live in the source's `metadata`, merged with
one `jsonb ||` statement. All fields are additive. A person's own documents are never judged.

## App

- Cards for what was cited or used and for the chat's own files; the rest folds, also when nothing
  shows. In answers saved before `used`, uncited public articles are left out and own documents fold.
- "Actions need your OK" only while an action waits. The two "no sources" notes are gone.
- The folded steps line gives the whole wait, reads "Searched your documents" when that was all, and
  is absent when no tool, search or helper ran.

## Console (Knowledge)

- Topics on Wikipedia sources, with "Edit topics" (Super Admin).
- "Held back for adult content": Allow, Hold back again, and Remove, which asks for the word first.

## Contract and rollout

1. The server and the console go live on merge. Older apps get fewer sources and ignore the new fields.
2. The app part needs the web release and a new app build.
3. The owner reviews the held list, and presses Remove where wanted.

## Verification

- New: `test_chat_source_relevance.py`, `test_library_content_policy.py`, additions to
  `test_answer_sources.py`, `test_cag.py`, `test_source_fetchers.py`, `test_postgres_sources.py`, and
  `tests/load/test_source_metadata_postgres.py` (run on Postgres 16).
- Offline word-check run on the retrieval test corpora: right documents found 30/55 Arabic and 11/20
  English, the same as before; sources under small talk went from 13 of 20 messages to none.

## Out of scope

- KAN-365, the slow first cross-encoder check after a restart.
- Articles about unrelated subjects that are already stored: they stay, and need two matching words.
- Railway settings.
