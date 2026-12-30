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

* A copy that is still being made is never handed out: a second request waits for it, and one that stopped halfway is made again.
* Two new calls, `folder_changes` (reads) and `commit_changes` (one consent for the whole act), so that the phone and the web work too.
* The card: files, message (editable), branch, where it goes, "Commit and push", "Commit only", "Not now".
* A card for a computer that did not answer, with "Try again".

## Test it (after both drafts, with a new Windows app)

1. In Hr-1, ask a new chat to commit and push your changes. Expected: within seconds, a card with the three files, the message, `main` and the repository. Nothing has changed yet.
2. Press "Not now". Expected: the Source Control panel still shows the three files.
3. Ask again, change the message, press "Commit only". Expected: a commit with your words, and an arrow with 1 to push.
4. Ask "push my commits". Expected: a card without files; after "Push", GitHub shows the commit.
5. Change a file, ask for a commit, and before you press the button switch the branch. Expected: AURA says the folder has changed and commits nothing.
6. Ask AURA to add a comment to a file. Expected: "Making this chat's own copy of the project" shows if it takes a moment, and your folder stays as it was.
7. Turn off file access on the computer and ask again. Expected: plain words within half a minute, no tool's name.
8. Do step 1 in Arabic from the phone.
