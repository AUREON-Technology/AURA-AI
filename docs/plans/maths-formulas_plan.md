# Plan: maths formulas in AURA's chat, and the note under picked models

Status: approved by the owner on 2026-12-24 ("Build the fix"); built on `claude/maths-formulas` from main `98e63a7`, draft PR. Not run on a device.

## Goal
Formulas read as maths in every place an answer is shown. The note about private content is true, and shows only when it matters.

## Decisions
- 2026-12-24 (owner, by approving this plan): draw formulas with `flutter_math_fork`; a picked model's note names that model and shows only under a message that asked for something private.

## Causes
- `message_bubble.dart` draws answers with `flutter_markdown`; the client has no maths support. Markdown reads `\(`, `\[` and `\,` as escaped punctuation and drops the backslash. Any model, all apps.
- `kernel._private_context_unservable` asks only about the picked model, so for a pick that may not read private content every message drops the private tools and sends `private_tools_skipped`. The app's text for it blames the whole server and outranks `chatTurnPickedWithoutPrivate`.

## App (`aura_client`)
- New `core/markdown/math_markdown.dart`: block and inline syntaxes for `\( \)`, `\[ \]`, `$$ $$`, `$ $` (guarded against prices) and bare `\begin{…}`; code is untouched. Drawn by `flutter_math_fork` 0.7.4 (Apache-2.0).
- One shared widget for the chat bubble, answer tables, file preview, agent task result and team shared chats.
- Own paragraph for lines with formulas: Flutter swaps inline widgets on a right-to-left line. Arabic words inside a formula are drawn as shaped text.
- Wide display formulas scroll sideways with a fade; long inline ones break at an operator. A formula still being written is a quiet block. One that cannot be drawn shows its text as code.
- `linkSourceMarkers`, `directionOfText` and the table splitter skip formulas; a ```` ```math ```` fence is drawn too.
- Each widget reads its own formulas (`TexTrees`): the package's tree holds global keys and does not redraw for a new font size, so one shared by two places loses one of them.
- The full stop after a formula, or the bracket before it, is drawn with it, because Flutter may break a line on either side of an inline widget.
- `speech_text.dart`: formulas to words, English and Arabic. The same words are the screen reader's label.
- Copy and Markdown export keep the model's own text.
- `chatTurnPickedWithoutPrivate` reworded in both ARB files.

## Server (`aura_backend`)
- `private_tools_skipped` only when no configured model may read private content. For a pick or a backup: `private_context_skipped`, and only when the message asks for something private (`planning/private_intent.py`: own files, documents, memories, tasks, calendar, records, repository, and files to make; "plan my week" counts, "plan a week in Rome" does not). Engineer turns are private from the start and never reach a pick, so agents need no rule of their own.
- `PRIVATE_TOOLS_SKIPPED_NOTE` (what the model is told) names the picked model instead of the server.
- `spoken_text.py`: the same formula words as the app.
- No migration, no setting, no contract change.

## Tests
App: each delimiter, prices, code, lists, tables, right-to-left order, Arabic words, streaming, broken formula, wide formula, light and dark. Server: pick with a plain question, pick with a private question, backup, no model at all; spoken words. Full suites and `flutter analyze`.

## Rollout
One draft PR. After the merge the server part and the web app go live; phone and Windows need a new build.

## Manual test
1. Web, DeepSeek: "What is the integral of tanh(x)?" The formulas are drawn, and no note shows under the answer.
2. Same model: "Summarise my contract file". The note names DeepSeek and offers Automatic.
3. Automatic, in Arabic: "احسب تكامل tanh(x) واشرح الخطوات". Each formula stands where the sentence needs it.
4. "Compare a $5 plan with a $20 plan". Prices stay prices.
5. Press read aloud on a maths answer: words, no "backslash".
6. Light and dark, a narrow window (a wide formula slides sideways), and an answer while it is being written (a quiet block, no code).
7. Phone and Windows: the same, after a new build. An older app keeps showing formulas as text, with the corrected note.

## Out of scope
Chemistry formulas (`\ce`), copying one formula, formulas inside generated PDF and Word files, replacing `flutter_markdown`.
