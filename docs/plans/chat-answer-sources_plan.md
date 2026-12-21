# Plan: clean up chat answers that read a file (sources, markers, notices, phone top bar)

Status: approved by the owner on Dec 20, 2026 ("Build the clean-up", designs on canvas QBDBwN3sw5uMbH6GFi9jbD, boards A-D). Built on branch claude/chat-answer-sources.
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

## User decisions (do not re-ask)
- 2026-12-20: build the clean-up as drawn, with the proposed picks: unused sources fold under
  "N more read, not used"; phone top bar shows files and meter as icons only; one "About this answer"
  row and sheet replaces the stacked notices; the untrusted-content notice is a line only when an
  action was held for the person's OK.

## Built
- Server: `aura_core/domain/answer_sources.py` (stdlib), `TurnResult.sources`, `done.sources` and
  `/chat` `sources` (additive). The non-streamed answer's copied labels are rewritten to [n].
- App: `features/chat/data/answer_sources.dart` (sources, label rewrite, legacy cards, fold split,
  marker links), `answer_sources_view.dart` (cards, fold, marker sheet), `TurnStatusRow` About row
  and sheet, compact `ChatFilesButton`/`ContextMeterButton` on the phone, 22 EN/AR strings.
- Deviation from the plan: the prompt's data label still names the entry id; the model's copied
  label is rewritten on the server (non-stream) and in the app (stream, older answers) instead of
  changing the prompt.
