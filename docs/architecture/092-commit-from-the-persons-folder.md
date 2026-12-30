# ADR-092: The person's own changes are committed in their own folder (amends ADR-085)

Status: Accepted by the owner on 2026-12-30 ("Build both drafts": the commit card may push to `main`).
Plan and screens: `docs/plans/commit-from-chat_plan.md`.

## Context

Each Engineer chat on the person's computer works in its own copy of the project, a git worktree made from the
last commit. The person's uncommitted files are never in it, so "commit and push my changes" could not work in a
chat. `git_commit` and `git_push` also refuse the default branch, which is where the owner's changes were.

## Decision

1. **One tool acts on the folder itself**: `commit_folder_changes`. It commits files the person changed, and
   pushes the branch they have open when they ask. Every other tool that changes something keeps working in the
   chat's own copy.
2. **It always asks.** It is on the always-asks list (`permission_lock: outside`), so no mode, saved rule or
   approved plan covers it.
3. **The server writes the question.** Before the person is asked, `ToolSpec.prepare` reads git's state and fills
   in the files, the branch, the repository and how many earlier commits a push would send too. The approval is
   bound to that call. If any of it is no longer true when the approval arrives, nothing is committed or pushed.
   A file that changed later is left out. What is *inside* a listed file is committed as it is at that moment.
4. **It may push the default branch**, `main` included, and it is the only tool that may. The card says that the
   change goes there straight away. Only to one github.com repository, never by force, never past a pull that is
   still needed.
5. **The person may change two things on the card** (`approval_edits`): the message, and leaving out the push.
   Nothing can be added there. A change that is not allowed is a 409 and spends nothing.
6. **Reading needs no copy.** Until a chat has a copy, its looks and reads use the folder. The copy is made by
   the first step that changes something.

## Consequences

- Reads before the copy exists show the person's uncommitted text, which the copy does not have. An edit that
  relies on such text fails with "read the file again", and the next read is of the copy.
- The computer keeps its own consent (D-07, OD-4). An older program there is asked about each command; the one
  that has `commit_changes` asks once for the whole act, checks the folder again after the answer, and does all
  of it itself. From the phone or the web that call needs `confirmed: true`, as every remote action does.
- **One press at the desk.** The IDE answers the computer's question for the person when it is, in every part
  (folder, files, message, branch, repository, earlier commits), the commit they approved on the chat's card in
  that same app in the last two minutes, and only once. Any difference is shown to them. The server cannot give
  that answer: it lives in the app's memory and is set only by a press on the card.
- **The project's own checks** (git hooks) run as in the person's own git, in a folder they trust. A hook is a
  program a chat could have written, so from the phone it runs only where "Allow terminal commands from phone"
  is on. Checks that did not run are named in the answer.
