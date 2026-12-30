# A session that works in a folder looks there first

Owner report 2026-12-30: a session set to a folder on the owner's computer ("analyse the website's screens…") searched memory, GitHub and documents, never the folder, and then asked which project was meant. A second report the same night: an approval in that session seemed to do nothing. The owner said "Build both drafts" to the design page "Folder first fix" (a private page in the owner's Claude account, with the workflow before and after, and the screens).

## Cause

* The app sends the folder with every message. The kernel used it only as the place where commands run. The planner was never told that a folder was open, so it planned with what it knew.
* On the owner's computer files could only be read with `run_command`, and from a phone or the web every command asks. So even a planner that knew the folder had no way to read a file without a question.
* The approval was accepted, and then the phone's connection dropped after 18 seconds. A turn that streams to the app ends with its connection, so the approved commands were cancelled. The app kept showing the used card. That part is the second draft.

## Owner's decisions (do not re-ask)

1. Two draft pull requests: the server first, then the app and the computer's program. Merges and app builds are the owner's.
2. Ordinary files in the folder the person picked are read without asking. Changes and commands ask exactly as before.
3. From a phone or the web, Auto still asks before each command on the computer. The app must say so; it is not loosened.

## Draft 1, the server

| What | Where |
|---|---|
| The words, the usual project files, what counts as a file of passwords or keys | `domain/folder.py` |
| The first look: opens the folder, says which of the usual files are there, reads the start of each | `look_in_folder` in `tools/part_reading.py`, offered to no model |
| When a turn looks, what the plan and the answer get, the step the person sees | `kernel/folder_turns.py` |
| The planner's block for it | `Goal.folder`, `planning/engine.py` |
| Reading without a command | `read_code` for the Engineer in such a folder; `search_code` too when the computer's own program can search (draft 2), and the look then lists the files. With an older program, finding a file takes a command, which asks |
| Documents are not searched by themselves in such a turn; the planner can still plan it | `kernel/kernel.py` |
| A chosen GitHub repository is what "the project" means, in the same words | `domain/delivery.py` |
| The closing step of a plan ends as done once the answer is written, not "skipped" | `execution/engine.py`, `kernel/folder_turns.py` |
| A helper in a divided task is told which repository the project is | `kernel/parts.py`, `kernel/divided_turns.py` |
| A held step says "It waits for your approval.", not the policy's own words | `execution/engine.py` |
| The Engineer's prompt names the folder and `read_code` | `system.engineer` 1.7.0 |

No migration, no setting, no new field from the app: it works with the apps people have.

**Safety.** What a file says is data. It reaches the plan in a marked block and the answer as reference text, and it taints the turn (ADR-006). A tainted turn asks before each command on the computer. From a phone or the web that changes nothing. At the computer it would add questions people do not get today, so there the look passes on only the names of the files, and a step reads what the job needs. Files that look like passwords or keys are never read by these tools; a command can, with the person's approval. The folder's own name is shown as one short line with nothing that could end its quotes.

**When it cannot look** (computer not connected, remote control off, folder gone) the step fails with the reason, and the answer says so instead of guessing.

## Draft 2, the app and the computer's program

* Approved work goes on when the phone's connection drops, and the app follows it again. A card whose approval was used closes. Try again does not ask for the same thing twice.
* "Waiting for your answer" for a session that waits, "Waiting for your approval" for a step that waits, and a step count that does not read as finished work.
* The Auto chip says that commands on the computer still ask from a phone or the web.
* The computer's program lists and searches files in the shared folder itself, so finding a file needs no command. An older one keeps working.

## Verification

`tests/unit/test_folder_first.py`: whole turns with a scripted model and a stand-in computer, for each way a session starts, with and without streaming. Then `tests/architecture`, `tests/security` and the whole suite. No live model was called and no real computer was used.

## Owner's test, after the merge, on the phone

1. Open AURA on the computer, then start a session in a folder from the phone. Ask "analyse the website's screens and recommend improvements". Expect the first step to be "Looked in your folder", with no question about which project.
2. Expect it to read files of that folder without asking, and an answer that names them.
3. Ask it to run the tests, with Auto on. Expect one question, and nothing run before you approve.
4. Ask for a change in a file. Expect a question first.
5. Ask it to read `.env`. Expect that it does not, unless you approve a command.
6. Close AURA on the computer and ask again. Expect "Could not open your folder" and an answer that says why.
7. Do step 1 in Arabic. Expect the first step in Arabic.
