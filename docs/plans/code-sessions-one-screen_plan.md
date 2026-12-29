# Plan: code sessions keep their conversation, can be steered, and share one screen

**Asked:** 2026-12-29. The owner compared AURA's code sessions with other apps and picked "Faults, steering and new screen":
items 1 to 4 of that comparison. Merging is the owner's.

## User decisions (do not re-ask)

1. Build items 1 to 4 first: keep a cloud session's conversation, give the planner the conversation, steer / queue / stop, one
   session screen with a result card.
2. Not in this change: the look-decide-act loop, questions with choices, line comments, going back to a message, keeping
   phone-started desktop work running, a pull request that follows its checks, and the preview.

## How it worked before

- **Cloud session reopened: empty.** `CloudSessionPayload` had `text`, `output` and `events`, and nothing wrote them. The page
  kept its lines in memory and did not rejoin a running turn.
- **Planner:** it got the newest message only (`follow_up_goal` adds the previous reply for a bare "yes, do it" and for a short
  web request). "Now do the same for /orders" reached it with no "the same".
- **Steering:** `POST /agents/redirect` (ADR-059) reached every running turn of the person, and only the Run history page used it.
- **Screens:** the cloud page showed plain text, no mode, model, queue or changed files; the phone's session page hid the
  changed-files card.

## Backend

### 1. The conversation is kept
- `domain/cloud_transcript.py` (new, stdlib): one entry per message and per reply, folded from the run's own frames: text (after
  `revision` and `post_hoc`), steps, status, error, the context meter's figures, and steering messages that were taken.
- `TurnRunner` tells `CloudSessionTurnStatus` which run and turn it is. A turn starting stores the person's message; a turn
  ending (also one whose worker died) stores the reply read from the run log.
- `CloudSessionStore.edit_payload` (new): read, change and write under one row lock, so the copy's progress and a message sent
  at the same moment cannot overwrite each other. The copy (`cloud_clone`, #665) writes with a compare-and-set on the same
  row, so it notices a message stored in between and writes again on top of it.
- `GET /cloud/sessions/{id}` adds `run` (`{run_id, status}`) while a turn runs. `events` holds the entries. Both additive.
- Bounds: 400 KB per session. The oldest steps' long output goes first, then the oldest entries, and the answer says so
  (`trimmed` on the first entry kept).
- **No migration.** Entries live in the payload that is already encrypted, deleted after 30 days, with the session, and on
  account erasure.

### 2. The planner sees the conversation
- `Goal.conversation` (new, empty by default): the recent exchange, newest kept, bounded. Set for the Engineer only, so an ordinary
  chat's planning prompt is unchanged. It is placed after the request, marked as background, and gives way to the request when
  room is short. Every replan and a plan resumed after an approval keep it.

### 3. Steer one session
- `POST /agents/redirect` takes `session_id` and `instruction_id` (both optional; without them it behaves as before).
- The `redirected` frame carries the ids it took. `redirect_failed` (new) says that the new plan could not be made, so the client
  sends the message as the next turn instead of losing it.
- A message that arrives during the last step is taken before the answer is written, not dropped.

## Client

- `code_turn_view.dart` (new): the person's message, the formatted reply, its steps, what was added while it worked, and how it
  ended. Used by the cloud page and the followed desktop session; the computer session keeps Copilot's bubble in its Code look
  and shows the same notes and card.
- `turn_result_card.dart` (new): the files with their line counts, how the last test run ended, **Review changes** and **Draft
  pull request**. The second sends an ordinary message, so the usual approval still applies.
- `code_session_bar.dart` (new): under the message box, where the session runs, its permission mode, its model and how full its
  context is.
- `session_steer.dart`, `chat_message_queue.dart`, `queued_message_bar.dart`: **Send now** and **After this turn**. One message
  is held at a time. It leaves the queue only when a `redirected` frame names it.
- Cloud page: loads the stored conversation, joins a running turn from its first frame with Stop, sends the chosen mode and
  model, and reads the session again when the app comes back to the front.
- Every new string in English and Arabic.

## Contract

Additive only. An older app ignores `run`, the entries and the new frame. A newer app on an older server finds no `run` and no
entries, and steers nothing: a waiting message is sent after the turn, as before.

## Settled while building

- **Auto mode is not offered in a cloud session.** ADR-072 says that auto-approve does not apply there.
- A steering message is never lost: if no `redirected` frame names it before the turn ends, it goes as the next message.

- A followed desktop session has no Send now: the desktop app takes messages its own way. Copilot's chat keeps its queue as it
  was, and so does the desktop app's own chat panel.
- The files of a followed desktop session show the last count the desktop app reported for each, not a sum.

## Rollout

This branch contains #665 (the cloud session fixes). Merge that one first.

Server first (Railway deploys on merge), then the website; phones and Windows need a new app build. No setting changes.

## Verification

Backend: `pytest` and the legacy `unittest` suite. Client: `flutter analyze`, `flutter test`. Manual steps are in the pull request.
