# Plan: clean up chat answers that read a file (sources, markers, notices, phone top bar)

Status: waiting for the owner's approval (designs on canvas QBDBwN3sw5uMbH6GFi9jbD, boards A-D). No code yet.
Read at main 0c12ea3, Dec 20, 2026.

## Problems (from the owner's phone screenshot)
1. Phone top bar cuts the title to one letter; "1 file" and "11%" take the room.
2. The answer shows a raw tag the model copied from the prompt's DATA label (`source="chat-file-..."`).
3. Source cards show ids (`doc-...`, `chat-file-...-h`/`-0`); one attached file appears as two cards.
4. Retrieved public-library passages the answer did not use are listed as sources.
5. The owner's knowledge document shows by id, without its title.
6. Three stacked notices; "reduced mode" gives no reason.

## Proposed (owner's picks pending)
- Server: additive `sources` list in the done frame (n, kind, title, location, cited); one source per chat file;
  titles from chat file name / chunk `title` metadata / public record title; answer tags rewritten to [n];
  prompt asks the model to cite by number; plain degraded reason.
- App: [n] chips linked to cards; readable cards; cited first, rest folded under "N more read, not used";
  one "About this answer" row + sheet; icon-only files and meter on the phone; legacy tag/id clean-up for old messages; EN/AR strings.
- Out of scope: retrieval tuning, database or Railway changes.
