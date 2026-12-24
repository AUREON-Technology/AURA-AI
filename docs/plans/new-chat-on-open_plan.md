# Plan: AURA opens on a new chat
Status: approved by the owner on 2026-12-24 ("Build the new chat"); built on `claude/new-chat-on-open` from main `a24b689`, draft PR. Not run on a device.

## Goal
Every opening of the website or an app starts on a new, empty chat. The fixed first chat (`default_session`, shown as "Default Workspace") becomes an ordinary earlier chat.

## Decisions
- 2026-12-24 (owner): start a new chat on every opening, instead of the main chat.
- 2026-12-24 (owner, by approving this plan): phone return after 5 minutes away counts as an opening; a browser refresh does not; minimising the desktop app does not; a "Continue your last chat" row on Home.

## Client (`aura_client`), the only layer that changes
1. `features/chat/data/chat_repository.dart`: `ActiveConversation.build()` returns a fresh id (`newConversationId`), no longer `default_session`. `startNewChat` gives it the model for new chats, shared with `ChatViewModel.startNewSession()`.
2. New `features/chat/data/chat_opening.dart`: what a start opens on.
   - Web: the open chat id is kept in `sessionStorage`; it is reused only when the page load is a `reload` or the browser had discarded the tab (`core/platform/open_chat_memory{,_stub,_web}.dart`).
   - Windows, Linux: only at app start. An unused new chat's id is reused at the next start, so a linked phone never lists empty sessions. "Restart to update" saves the open chat and returns to it once.
3. New `features/chat/presentation/chat_return.dart`, Android and iOS: an `AppLifecycleListener` notes when the app is hidden; back after 5 minutes it starts a new chat, unless the open one is empty or holds something unfinished: unsent text, an attached picture, suggested actions, a held call, or a reply or live voice call that was under way when the app was left (even if it ended meanwhile, so the person comes back to its answer). `chat_page.dart` says whether its message box holds text.
4. `chat_sidebar.dart`: `default_session` is listed only when it has messages.
5. `empty_state_chat.dart`: a "Continue your last chat" row on narrow screens, with the last chat's title, time and status (Needs approval, Stopped). Hidden when there is no earlier chat, or when the chat list is on screen.
6. Sign-out, and another account signing in, start a new chat. "Sign in again" after an expired session keeps the open chat, as today.
7. Strings: `chatContinueLast` in `app_en.arb` and `app_ar.arb`; regenerate l10n. Never run `dart format`.

## Contract
No server, database, setting or API change. Chat ids are already made by the app. Older app versions keep opening on "Default Workspace"; both can be used at once.

## Tests
Opening rules (each case in the table, with a fake clock); launch on each platform; nothing stored or listed until the first message; default row hidden when empty and shown when used; a tapped notification wins over the new chat; new-chat model choice applied at launch; Continue row in English and Arabic (RTL); desktop reuse and update restart. Then `flutter analyze` and the whole `flutter test`.

## Rollout
1. Draft pull request; the owner merges. 2. The website updates itself after the merge. 3. Phone and Windows need a new build.

## Manual check (after the build)
Close and reopen; switch away briefly; return after 6 minutes; the same with text typed; refresh the website; open a second tab; tap an approval notification; Continue row; Arabic; desktop restart.

## Out of scope
Joining old chats together, renaming or deleting "Default Workspace", keeping an unsent message after the app is fully closed, links to a single chat.
