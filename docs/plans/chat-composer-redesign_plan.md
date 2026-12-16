# Plan: chat box, repository choice and step messages

## Goal
The chat screen's message box takes the full width, the settings sit above it before the first
message and step out of the way after it, a chat can carry a GitHub repository for engineering
work, and AURA's work shows as one message per step, including the commands it runs and the files
it creates or edits.

## User decisions (do not re-ask)
Approved on the design canvas (Dec 16, 2026), then "Build it" as one draft PR. Merging is the user's.
- 2026-12-16: The settings buttons that sat inside the message row (Sources & tools, model) move
  above the box, and hide once the chat has started, so the box takes the full width.
- 2026-12-16: Attach image / add document become one "+" button on the left of the box; mic and
  Send/Stop sit on its right.
- 2026-12-16: A "Repository" button sits after the model ("Automatic") button, so the person can
  choose the repository for engineering work.
- 2026-12-16: The reply shows a message for each step AURA is doing now or has done.
- 2026-12-16: Those messages show the command being run / that ran, and the file being created /
  created / being edited / edited.
- From the canvas: after the chat starts, the same settings are reached from a new sliders button
  in the top bar ("Chat settings" sheet), with a dot when something differs from the defaults.
  Typing / in the box lists them too.
- From the canvas: when the answer is ready, finished steps fold into one line ("Worked through
  N steps in X s"); tapping it opens them again. Failed steps always stay visible.
- From the canvas: a command shows in monospace with a "$", never its output. A file step shows
  its path and the lines added and removed; tapping a finished edit opens the change.
- The Code (Engineer) screens keep their own composer; this change is for the chat screen.

### Polish, second round (do not re-ask)
After #577 merged, the user asked to "Improve the design more". Six proposals went on the design
canvas and the user picked all six on 2026-12-16 ("One button on the right / Model and repo in
top bar / Compact steps / Jump to latest / Change shown in the step / Files changed card"). Built
in a second draft PR on `claude/chat-design-polish`; client only, no contract change.
- 2026-12-16: One button on the right of the box: the mic while the box is empty, Send once there
  is text (or images wait), Stop while AURA answers. The queue button still shows beside Stop when
  text is typed during an answer. The box grows to 6 lines with the buttons on its bottom edge.
- 2026-12-16: Once the chat has started, the top bar's second line names the model and the
  repository ("Automatic · aura-ai ›"); tapping it opens Chat settings. The sliders button stays.
  On a desktop it takes the place of the live router status line in a started chat.
- 2026-12-16: Compact steps: all steps in one card, one line each, joined by a thin line; the
  running step counts its seconds. After folding, failed, blocked or partly done steps stay in
  their own card headed "N steps need a look".
- 2026-12-16: A "Latest" pill with a down arrow floats above the box when the reader scrolls up
  while AURA answers; tapping it goes back down and follows the answer again.
- 2026-12-16: A finished file step shows its first changed lines inline (line numbers, +/- tints,
  at most four changed lines) above "Open the change".
- 2026-12-16: After the answer, a "Files changed" card lists each file the Engineer changed (New
  badge for a created file, +added/−removed), the totals, and "Open changes" for every diff.
- The answer's own action row (rate, copy, retry, listen) stays as it is.

## Client (`aura_client`)
- `core/ai/chat_repo_choice.dart` (new): per-conversation repository choice on this device, like
  the plan and model choices (`chat.repo_choice.<id>`), never synced. Adds `repo` to the
  `/chat/stream` body only when chosen.
- `features/chat/presentation/widgets/chat_composer.dart`: one rounded box at every width:
  [+][field][mic][queue while streaming][Send/Stop]. Before the first message a chip row above it:
  Sources & tools, model, Repository (scrolls sideways when narrow). Slash menu gains Model,
  Sources & tools and Repository.
- `chat_add_menu.dart` (new): the "+" button: Attach image, Add a document to Knowledge.
- `chat_repo_picker.dart` (new): Repository chip and the "Choose a repository" sheet (No
  repository + the GitHub list from `CloudRepoPicker`).
- `chat_settings_sheet.dart` (new) and `chat_header.dart`: sliders button with a dot; the sheet
  holds Knowledge, Memory, Tools, Model, Plan and Repository, and says changes apply from the next
  message.
- `step_messages.dart` (new) and `message_bubble.dart`: in the chat layout, steps show above the
  answer as one card each; running spinner, done tick and time, failed red with its reason;
  commands and files as above; fold when the turn ends. The tool chips stay as the fallback for a
  reply with no steps. The Engineer layout is unchanged.
- `data/turn_meta.dart`: a step keeps its command, path, counts and change (diff) from an earlier
  frame of the same step when a later frame lacks them, so a failed command still shows what ran.
- Strings in `app_en.arb` and `app_ar.arb`; RTL: commands and paths stay left-to-right.

## Server (`aura_backend`), additive only
- `api/v3.py` `ChatRequest.repo`: optional `owner/name` (same pattern as task delivery). Older
  clients send nothing and see no change.
- `kernel/kernel.py`: `TurnRequest.chat_repo` goes into the tool context as `chat_repo`; the
  Engineer's plan gets one line naming it, unless the turn already has a delivery target.
- `tools/coding.py`: GitHub tools use, in order, the delivery target, the repo the call names,
  the chat's repo, then the server default.
- `execution/engine.py`: a running step's frame also carries the command it is running or the file
  it is writing (`command`, `path`), so the message can say it before the step ends.

## Contract
- New optional request field `repo` on `POST /api/v3/chat/stream`.
- Step frames: `command` / `path` may now also appear on `running` frames. Older clients ignore
  them.

## Verification
- Client: `flutter analyze`, `flutter test`; new widget tests for the composer, the + menu, the
  settings sheet, the repository picker and the step messages.
- Server: `pytest` for the `repo` field, the tool fallback order and the running frame.
- Manual test checklist in the PR.

## Out of scope
- The Engineer/Code screens' composer and step rows.
- Syncing the repository choice across devices.
