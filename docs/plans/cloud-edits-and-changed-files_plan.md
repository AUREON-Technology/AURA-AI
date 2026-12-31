# Cloud sessions: edits that land, and Changed files that are there

Owner report 2026-12-31: in a cloud session on a phone, every edit failed with a search's whole output as the file name, the page said "Finished", and Changed files said the workspace was asleep (also reported on 2026-12-29).

## Causes

* A step's result was handed to the next step as it was: exit code, headings and error text became a file name. In a command, each further line of it ran as a command of its own.
* The plan was made before anything in the repository was seen, so it named a folder that was not there.
* A search that found nothing, and a command that failed, were shown with a tick.
* A step's own seconds ran while the workspace was still starting (about 30 s; an edit has 15).
* After a new plan, steps took numbers that earlier steps had used, so an approval was compared with another call.
* The fallback plan's only step was titled with the text written for the model.
* A run whose last plan only answered counted as finished.
* One failed planning call ended the work, and the log did not say why.
* A file name in a question or an example was marked "Unverified".
* The changed files were read only from an awake workspace, and it sleeps seconds after each message.

## Owner's decisions (do not re-ask)

1. Two draft pull requests, the server first. Merges and app builds are the owner's.
2. AURA may copy the repository picked for a session into its workspace without asking.
3. The changed files are kept as long as the workspace is (3 days), without what files of passwords or keys hold.

## Draft 1, the server

| What | Where |
|---|---|
| One checked file name for a path, one quoted word in a command, or the step does not run and says why | `domain/step_values.py`, `execution/engine.py` |
| The look before the plan: folders, where the names of the request are, the project's notes | `domain/repository_look.py`, `tools/repository_look.py`, `kernel/repository_turns.py` |
| Cloud turns read and search files without a command | `kernel/folder_turns.py::_folder_tools_kept_back` |
| "Found nothing" and "ended with an error" on the step; the next plan reads the same | `domain/step_values.py`, `execution/engine.py`, `planning/engine.py` |
| The workspace is awake before a tool's time starts | `ToolSpec.warm_up`, `tools/registry.py`, `wake_workspace` in `adapters/railway_sandbox.py` |
| No step number is used twice | `planning/engine.py::replan` |
| "Stopped early" when a change was given up or the rest could not be planned | `LoopReport.undone`, `execution/agentic_loop.py` |
| A coding plan is asked for once more, the reasons are logged, a backup model at work is named | `planning/engine.py`, `domain/errors.py::attempt_label`, `llm/router.py::_stands_in` |
| Names in a question or an example are not claims | `execution/critic.py` |

No migration, no setting, no app change.

## Draft 2, Changed files and the screens

| What | Where |
|---|---|
| The list and the diffs are kept with the session, sealed, each time its workspace is put to sleep | `domain/saved_changes.py`, `tools/saved_changes.py`, `CloudSessionPayload.changes` |
| The two routes answer with them, and say when they were saved and until when they are kept | `api/cloud_session_files.py` (`saved`) |
| "Waking the workspace" as a step | `domain/folder.py::waking_step_frame`, `_SessionAdapter.wake` |
| The page: the saved list with its time, a Wake button for older sessions; "Approved" on a step; one plain sentence for a failed step with its output behind Details | `aura_client` |

Merge it after draft 1. It needs a new phone app and a new Windows app. An app from before it still opens the awake list as it did.

## Not covered

* A repository looked at for a word finds names and text only; it does not understand what the code does.
* Whether asking less often follows from these fixes was not measured (14 of 16 messages ended in a question that day).

## Test it (after both drafts, with a new phone app)

1. Start a cloud session and ask for a change to a feature that does not exist. Expected: one question and no changes.
2. Ask for a small change to a file you name, with "Shows a plan" on. Expected: real file names in the plan.
3. Approve it. Expected: "Waking the workspace", then the steps, and no question for a plain read.
4. Open Changed files while it works, and again a minute after it ends. Expected: the list both times.
5. Ask it to find a word that is not in the project. Expected: "Found nothing", not a green tick.
6. Ask for an edit that cannot work. Expected: "Stopped early" and one plain sentence.
7. Repeat step 2 in Arabic.
8. Open an older session's Changed files. Expected: the Wake button.
