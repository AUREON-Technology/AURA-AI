# Plan: desktop app fixes (from the test of 2026-12-30)

The owner's desktop test ([report](../reports/desktop-e2e-2026-12-30.md), #685) left faults open that #683, #684 and #686 do not touch. This plan fixes them in two drafts. The grey Sign-in methods, Two-step and Profile pages are fixed by #686.

## User decisions (2026-12-30, do not re-ask)

- Plan the fixes and show the corrected screens first; then: build both drafts.
- The simpler app's step 5 owns the New build page. Here only the button that opens it is renamed.
- The server keeps no text of what was asked in a run (`AGENT_RUNS_STORE_PREVIEW` stays off, for privacy). A run is named by when it ran.
- A chat's unused folder copy may be removed by AURA after a day (draft 2). It replaces "only a person discards a copy", and only for copies that hold no change and no commit of their own.

## Draft 1: the app (`aura_client`)

| Fault | Cause | Fix |
|---|---|---|
| "Open the web app" opens the chat | A new tab passes through `/login`, which forgot the page | `PendingPage` holds it in memory until the first sign-in of that run (`core/routing/pending_page.dart`) |
| Plan, Approvals, Team, Team chats and a run's steps show a spinner for 38 s before an error | Riverpod repeats a failed provider ten times, and is "loading" in between | `whenShown` shows the error at once with "Trying again by itself…"; `retryProviderAfter` does not repeat a refusal (4xx, except 401, 408 and 429). Everything else is repeated as before: agents and tools need it while the server wakes |
| Plan: the error had no Retry, and could take 76 s | `currentWorkspaceProvider` waited for the list's tries, then repeated itself | It follows the list, and the page shows the list's own error, with Retry |
| `run_command` in Approvals, the bell, the Agent panel and Notifications | The tool's name was the title | `toolActionName`: words in both languages; an unknown tool is its name, title-cased |
| "Approva…" in the Agent panel | Three equal shares | Each tab is as wide as its name; the count is a badge |
| Runs titled "engineer" | No request text is kept, so the agent's name stood in | "Code run, 4:10 PM" and "6 actions" |
| No way back from New task and the file access page | They open in a navigator of their own with nothing under them | "Back to IDE" in the rail of every full page |
| "Update check failed" with nothing published | The manifest answers 404 | Settings > Updates says that no update has been published; no alert. Every other failure is still shown (audit D2) |
| Two token limits on one card | A person's own limit differs from the plan's | "Your own limit is X." |
| A broken part is a grey box in a release build | Flutter's default | "This part couldn't be shown", with the rest of the page working |
| Profile says nothing about the password | These apps sign in through the browser | A row that leads to Sign-in methods |
| "Not Now", "New task" | Wording | "Not now", "New build" |

Moved to draft 2: opening a folder inside a shared one. The app would only have to stop asking, but the daemon takes exact shared folders for Source Control and the file tree, so the daemon changes too.

## Draft 2: the daemon and the app (`aura_hostd`, `aura_client`)

| Part | How |
|---|---|
| A folder inside a shared one opens without a question | `POST /roots {action: open}`: the daemon makes it a shared folder of its own that remembers the one it is `within` (`WorkspaceRoots.openWithin`). Source Control, the file tree, the terminal and the agent then take it as any other. It starts with that folder's trust, and stopping or trusting that folder does the same to it. Outside every shared folder the answer is `covered: false`, and the app asks as before. Like a grant, it needs the app that started the daemon |
| Search in files, Ctrl+Shift+F | `GET /search`, over the reader of #684: no program is run, no link is followed, generated folders are skipped, and no line of a file of passwords or keys is shown. The panel shows results by file, a tap opens the line, capital and small letters can be told apart, and there are words for "nothing", "more", "not shared" and an older daemon. It looks on Enter, not while typing |
| Unused copies of a chat's folder | `IsolatedTaskRegistry.removeUnused`, every hour, not while the agent runs a command. A copy goes when no turn used it for a day and it holds no change, no new file, no ignored file and no commit of its own; `git worktree remove` without `--force` and `git branch -d` refuse the rest. The chat gets a new copy when it comes back |

Stricter than first planned: a copy with an ignored file (a `.env`, installed packages) is kept too, because Git would not say so.

## Verification

`flutter analyze`, the whole `flutter test`, `aura_hostd`'s `dart analyze` and `dart test`. Nothing was run on Windows or on a phone.

## Manual test on Windows, after a new build

1. Settings > Account > Sign-in methods > Open the web app. The browser shows Sign-in methods, not the chat, once you are signed in there. Profile has a row that leads to the same place.
2. Turn the network off, open Plan and Approvals. Each shows an error at once. Turn it on: the page fills in.
3. Open Approvals and the bell with something waiting. Both use plain words, and the tab's name is whole at the panel's narrowest.
4. Share a folder, then open a folder inside it. There is no question, and Source Control works there. A folder outside it still asks. (Draft 2)
5. Press New build, then Back to IDE. You are back where you were, with your files open.
6. Press Ctrl+Shift+F, type a word of the project and press Enter. The lines are listed by file; click one, and its file opens at that line. (Draft 2)
7. Repeat steps 1, 3 and 6 in Arabic. The pages read from right to left and nothing is cut.

An older app keeps working: nothing in the API changes.
