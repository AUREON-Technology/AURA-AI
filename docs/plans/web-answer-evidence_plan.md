# Plan: an answer says which web pages it read

Status: server draft built (2027-01-02, branch `claude/web-answer-evidence`), tested locally with made-up
sites; no live model called, not deployed. Apps draft built on top of it (`claude/web-answer-screens`), widget
tests only, not tried on a phone.

## Why

A screenshot (2027-01-02, web chat, Research Agent, Arabic): asked for a crochet book, AURA searched, failed to
open two pages with "HTTP 403", and then described the books anyway, one of them a tag page and one a video.

- **The model was never told.** `_step_notes` says which steps failed, but only `run` used it; the live chat
  (`_stream_untracked`) added the agent loop's notes alone. The reads' absence looked like "nothing to say".
- **"The second result" opened the first.** `${s1.output.results[1].url}` is rewritten to `${s1.output}` (since
  `c0db9074`, 2026-12-15) and `fetch_url` always took the first result of a search output.
- **One refusal ended the read.** Nothing moved on to another result.
- **Web pages were never sources**, so the answer wrote the address out, in percent codes.
- **One failure was shown three times**, with the tool's name and the status code, and the plan's closing step
  read as blocked under a finished answer.

## User decisions (do not re-ask)

- 2027-01-02: "Build both drafts": the server draft and the apps draft, as on the plan page. Merges are the
  user's, the server first.
- With it, the page's picks: every try counts toward a person's 100 page reads a day; the rules cover every
  agent that searches the web; an answer with more pages to read may take a few seconds longer; answers saved
  before the change keep their look.
- Not built: getting past a site that blocks AURA (that is the site's choice), and a book catalogue connection.

## Server

| What | Where |
|---|---|
| The turn's one record of pages: found, opened, refused, missing, timed out; refs `web-01`, `web-02`; shared with helper agents, each with its own room | `domain/web_reads.py`, `kernel/turn_scope.py`, `ToolContext.web_reads` |
| `fetch_url` takes `result` (1 for the first) with a search output, claims a page before reading it, and after a failure moves on to a result on a site that hasn't refused: 3 pages and 6 tries a turn, no new try after 30 s. A site that refused is not asked again in that turn, by address either. Timeouts and dead hosts are plain failures | `tools/builtin.py` |
| Each extra try takes one of the person's daily reads; at the limit it stops | `ToolContext.take_use`, `tools/registry.py` |
| The planner keeps the number of the result it named, and writes step descriptions in the goal's language | `planning/engine.py`, `task.plan_decomposition` 1.10.0 |
| Ten results by default (whole ones only, so the output stays JSON); the prompt holds the opened pages and five others, each with its ref and `opened` | `tools/websearch.py`, `results_for_prompt` |
| The live chat gets the step notes when a tool step failed, and both paths a note of what was opened and what was only seen. Refs only: titles stay off the SYSTEM channel (ADR-006) | `kernel/web_turns.py` |
| When pages were tried and none opened, the server writes the first line of the answer itself. Not for code, structured output or a helper's report | `WebReads.notice` |
| Pages are sources: kind `web`, with `url`, `site` and `opened`. One only seen in search is listed when the answer points at it or repeats it | `domain/answer_sources.py` |
| Addresses become links on the page's name before they are sent, never by a `revision`, which older apps show as a redaction | `domain/web_links.py` |
| A failed read's step says why in the turn's language, and the closing step counts as done once the answer is written | `execution/engine.py`, `kernel/folder_turns.py` |
| The Research Agent lists something as a book, product or place only where its source says it is one | `system.research_agent` 1.3.0 |

No migration and no setting.

## Apps

| What | Where |
|---|---|
| `done.web` and the sources' `url`, `site`, `opened`, kept with the message | `data/web_look.dart`, `data/turn_meta.dart`, `data/answer_sources.dart` |
| One notice above the answer when no page opened; the server's line is taken off the text, and the steps card, the plan notice and the tool note leave page reads out | `web_look_views.dart`, `message_bubble.dart`, `TurnMeta.planToExplain`, `TurnMeta.reasonsToExplain` |
| "Searched the web and read 2 pages · 11 s" in place of the step count; each page named in the opened steps | `step_messages.dart` |
| "1 site didn't let AURA open its page", under the sources, opens the list of pages | `WebShutLine` |
| Web source cards say opened or seen in search only, and open through the dialog that shows the address first | `answer_sources_view.dart` |

An answer saved before this, or from an older server, has no `web` and keeps its look. The Code screens are
unchanged.

## Contract (additive)

- `done.web` and `POST /api/v3/chat`'s `web`: `null`, or `{searches, opened, pages: [{ref, title, url, site,
  status, elapsed_ms}], notice?}`. `pages` are the ones AURA tried; `status` is `opened`, `refused`, `missing`,
  `timeout` or `failed`. `notice` is the line the answer starts with.
- `sources[]` of kind `web` from this turn's search also carry `url`, `site` and `opened`.
- Older apps show the line as the answer's first words, and the site (with "seen in search only") under the title.

## Rollout

1. Merge the server draft and wait for AURA-AI to restart. 2. Merge the apps draft; the website updates itself.
3. Make one phone build and one Windows build.

## Verification

`tests/unit/test_web_answer_evidence.py` holds the screenshot's turn, `test/chat/web_look_test.dart` its screens. By hand, once both are live:

1. Ask the same crochet question: other sites are tried, and each page has a card.
2. Open the steps line: page names, no error codes.
3. Tap a source: its address is shown, then the page opens.
4. Ask for one page on noor-book.com by its address: the "couldn't open" notice, if it still refuses.
5. Repeat the first step with the app in Arabic.
