# Plan: chat shows the user's prompt before the AI reply

Status: **approved 2026-12-06, built, automated checks green; awaiting the owner's manual test.**
Verified locally: new test fails without the fix (3 of 4), passes with it; `flutter analyze` no issues; `flutter test` 2361 passed, 4 skipped.
Open: sync pull (`sync_client.dart`) inserts server rows in the server's order; a same-second pair the server returns assistant-first on a fresh install would still tie-break that way. Needs a backend read of the pull order.

## Goal

In the chat screen, every turn reads top to bottom as

```
{user's prompt}
{ai response}
```

today the AI reply can appear above the prompt it answers.

## Decisions (do not re-ask)

- 2026-12-06 — Symptom confirmed by the owner: the AI reply appears above the user's prompt.
- 2026-12-06 — Fix in the query with a deterministic tie-break, not by changing how `createdAt` is
  stored. No migration, no backend change, no sync-format change.
- 2026-12-06 — Tie-break is **row insertion order (`rowid`)**, not "user before assistant". A role
  rule would reorder fast back-to-back turns that fall in the same second (an instant error reply
  followed by a new prompt). Insertion order is what `pendingOutbox()` already relies on
  (`database.dart:434`).

## Cause (read from the code, to be proven by a failing test first)

- `Messages.createdAt` is a Drift `dateTime()`, stored in whole seconds.
- `sendMessage` (`chat_repository.dart:496–538`) inserts the user row and then the empty assistant
  placeholder milliseconds apart, so they usually share one `createdAt`.
- `watchMessages` (`chat_repository.dart:239`) orders by `createdAt` only. With a limit (the chat
  page always passes one) it sorts `DESC`, then `.reversed`. SQL leaves ties undefined, so the pair
  can come out assistant-first.
- `_turnOf` (`chat_repository.dart:874`, retry/regenerate) has the same single-key order and can
  pair a reply with the wrong prompt.

## Client (`aura_client/lib/features/chat/data/chat_repository.dart`)

- `watchMessages`: order by `createdAt`, then `rowId`, in the same direction.
  - unlimited: `createdAt ASC, rowId ASC`.
  - limited: `createdAt DESC, rowId DESC`, then `.reversed` as today (exact reverse of the ascending order).
- `_turnOf`: `createdAt ASC, rowId ASC`.
- `rehydratePendingConfirmations` and `recoverInterruptedTurns`: add `rowId` as the second key so
  their order is stable too (no behaviour change intended).
- `chat_page.dart` and the desktop/Engineer panels read this stream unchanged; no UI change, no
  new strings, no RTL or theme impact.
- Check how sync inserts server rows (`SYNCABLE_MODELS`, pull order). If a pull can insert a
  same-second pair assistant-first, order the pull by `createdAt, id` or the server's own sequence
  and say so in the hand-off. If it cannot be fixed without a server change, stop and ask.

## Tests (added first, must fail before the fix)

- `test/chat_message_order_test.dart` (new, next to `chat_message_pagination_test.dart`):
  - a user row and an assistant row with the **same** `createdAt`, assistant stored second: both the
    limited and unlimited `watchMessages` return `[user, assistant]`.
  - two turns inside one second return `[u1, a1, u2, a2]`.
  - `limit` smaller than the history still returns the newest rows in chronological order.
  - `_turnOf` through the public retry/regenerate path pairs the reply with its own prompt.
- Existing `chat_message_pagination_test.dart` and `chat_interrupted_recovery_test.dart` must still pass.

## Contract

No endpoint, field, event or enum changes. Older app versions and the backend are unaffected.

## Rollout order

Client only. Ships with the next client build (`client-ci.yml`; web app and desktop follow their own
channels). Existing chats are fixed on the next launch with no data change.

## Verification

1. Baseline first: `cd aura_client && flutter pub get && dart run build_runner build --delete-conflicting-outputs && flutter analyze && flutter test`
   (Flutter 3.44.6 / Dart 3.12.2 per CLAUDE.md). Record counts before the change.
2. New test fails, then passes after the fix.
3. `flutter analyze` clean (info-level lints fail CI) and the full `flutter test` run matches the baseline plus the new tests.
4. Manual test on a device or the web build:
   1. Open a chat and send "hi". Expect your prompt, then the reply below it, also while it streams.
   2. Send three short messages quickly. Expect prompt/reply pairs in order every time.
   3. Close and reopen the app. Expect the same order.
   4. Open a long chat and tap "Load earlier messages". Expect older turns above, each prompt still before its reply.
   5. Tap Retry or Regenerate on a reply. Expect the new reply under the same prompt.
   6. Desktop: ask the Engineer panel something. Expect the same order.

## Out of scope

- Storing `createdAt` in milliseconds.
- Any layout change beyond the order (bubble style, spacing, newest-first).
- Backend session history order.
