# Commit and push the person's own changes from a chat

Owner report 2026-12-30, 12:54 PM Cairo: in the Windows app, "commit and push the uncommited files in the current workspace" answered "Could not open your folder. The 'look_in_folder' tool timed out after 45s." and committed nothing. Decision record: ADR-092.

## Cause

* Every chat works in its own copy of the project. The first look, added the same day, made that copy before it read anything and waited 45 seconds. The server's log shows the computer connected and no answer in that time. That making the copy was the slow part is inferred: the log does not name the step.
* The copy is made from the last commit, so it never holds uncommitted files. The request could not have worked with any time limit.
* After a failed look the plan was told to answer straight away.
* A second request while the copy is still being made was handed the half-made copy, where files that had not arrived yet look deleted (reproduced with a slowed git).

## Owner's decisions (do not re-ask)

1. Two draft pull requests, the server first. Merges and app builds are the owner's.
2. The card may push to the branch that is open in the folder, `main` included, after the owner's OK on the card.

## Draft 1, the server

| What | Where |
|---|---|
| What git says about the folder, the plain message, what the card may change | `domain/folder_commit.py` |
| `commit_folder_changes`, offered only to a chat in a folder on a connected computer | `tools/folder_commit.py`, `kernel/folder_turns.py` |
| A tool that fills its own call in before the person is asked | `ToolSpec.prepare` and `server_filled`, `tools/registry.py`, `execution/engine.py` |
| A message written from the changes (one short model call; files of passwords are named, never read; without a model, the files' names) | `llm/commit_message.py` |
| `approval_edits` on `POST /api/v3/chat` | `execution/confirmations.py` |
| Looks and reads use the folder until the chat has a copy | `read_handle` in `tools/coding.py` |
| "Making this chat's own copy of the project" as a step, when it takes more than a moment; five minutes for it instead of two | `tools/coding.py`, `adapters/host_agent.py` |
| The first look: 15 seconds, twice, then plain words in the person's language and a `reason` (`offline`, `no_answer`) | `kernel/folder_turns.py` |
| One slow computer no longer holds up other people's turns on the same worker | `_SandboxSessionCache` |

No migration, no setting. It works with the Windows app people have, with two limits that draft 2 lifts:

* the computer asks once more for the push (and for each command in a folder that is not trusted);
* from a phone or the web the tool cannot read git's state, because an older program on the computer runs no command without an approval. It says so and asks nothing.

## Draft 2, the computer's program and the apps

| What | Where |
|---|---|
| A copy that is still being made is never handed out: a second request waits for it, and one that stopped halfway (no index in it, and nobody finishing it for 20 seconds) is made again | `isolated_task_registry.dart`, `worktreeIsFinished` in `git_service.dart` |
| `folder_changes` (reads, asks nothing, never sends what a file of passwords holds) and `commit_changes` (one consent, the folder checked before and after it) | `folder_commit.dart`, `task_handler.dart` |
| The server uses them where the computer has them, and git commands where it does not | `HostAgentSandboxRunner`, `tools/folder_commit.py` |
| The card: files, message (editable), branch, where it goes, "Commit and push", "Commit only", "Not now" | `folder_commit_card.dart` |
| The computer's own question is answered by the app when it is the commit just approved on that card | `commit_consent.dart`, `ApprovalNotifier` |
| "Your computer didn't answer", with "Try again" and, on the computer, "Open file access" | `folder_no_answer_card.dart` |

Merge it after draft 1. It needs a new Windows app (the program on the computer comes with it) and, for the card on the phone, a new phone app. Every older pairing keeps working: a new app with the old program, and the old app with the new program, ask one question more.

## Test it (after both drafts, with a new Windows app)

1. In Hr-1, ask a new chat to commit and push your changes. Expected: within seconds, a card with the three files, the message, `main` and the repository. Nothing has changed yet.
2. Press "Not now". Expected: the Source Control panel still shows the three files.
3. Ask again, change the message, press "Commit only". Expected: a commit with your words, and an arrow with 1 to push.
4. Ask "push my commits". Expected: a card without files; after "Push", GitHub shows the commit.
5. Change a file, ask for a commit, and before you press the button switch the branch. Expected: AURA says the folder has changed and commits nothing.
6. Ask AURA to add a comment to a file. Expected: "Making this chat's own copy of the project" shows if it takes a moment, and your folder stays as it was.
7. Turn off file access on the computer and ask again. Expected: plain words within half a minute, no tool's name.
8. Do step 1 in Arabic from the phone. If the project has git checks of its own and "Allow terminal commands from phone" is off, expected: the answer names the checks that did not run.
