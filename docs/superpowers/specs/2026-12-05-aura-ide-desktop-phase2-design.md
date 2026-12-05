# AURA IDE desktop, phase 2: session joining, reconnect, projects, output blocks

Date 2026-12-05. Branch `anas/aura-ide-desktop-phase2` (off `main` after #382/#383/#385). The user
approved this phase. Backend routes are owned by `anas/aura-ide-backend` and are read, not edited, here:
`2026-12-05-ide-backend-api-contract.md` (sections 2-5 are the ones used). Phone side: phone session.
Desktop phase 1: `2026-12-05-aura-ide-desktop-design.md`. Shared rules: `2026-12-05-ide-remote-shared-contract.md`.

## 1. Scope

1. **Session joining.** The IDE agent conversation is published to the phone and the phone's
   `message` / `stop` commands are executed in the IDE.
2. **Reconnect after idle disconnect, without re-pairing.** Links live on the server; the IDE
   resumes heartbeats on start, shows an idle link as idle, and the phone revives it
   (`POST /remote/desktops/{id}/reconnect`). The IDE never asks to pair again for an idle link.
   The idle timeout is set from Settings > Remote Control (`PATCH /remote/links/{id}`).
3. **Projects.** The open IDE folder is published as a project (`name`, `file_count`, `branch`).
4. **Structured output blocks.** `aura_hostd` `run` results carry `blocks` (a `command` block, plus
   a `test` block when the output is a recognised pytest / dart test / flutter test / npm test /
   cargo test / go test summary), in the backend contract's `OutputBlock` shape, so the IDE can
   publish them as `output` events.

Out of scope: any `aura_backend/` edit; the phone UI; push (backend + phone); a websocket (the
backend contract long-polls).

## 2. Assumptions

| # | Assumption |
|---|---|
| P1 | **Never auto-approved.** A phone `message` is sent into the IDE chat exactly as typed text; it carries no `approval_ids`. A held call shows its approval card in the IDE and appears in `GET /approvals` for the phone; the same card, the same bound approval. The publisher has no approve code path (pinned by a test). |
| P2 | One IDE conversation = one session (`session_id` = conversation id). A new conversation is a new session; the project is the open folder. |
| P3 | `project_id` is a stable hash of the folder path (`p` + first 16 hex of sha-256), so the same folder is the same project across restarts without exposing the path. |
| P4 | File count is a bounded walk (skips `.git`, `node_modules`, build dirs; capped at 50,000, reported as the cap when reached), on a background isolate, refreshed at most every 5 minutes. |
| P5 | Publishing is best effort. A failed call is retried with back-off and never blocks or breaks the chat; the IDE works identically with no phone linked. Nothing is published unless at least one phone is linked. |
| P6 | Message text longer than 8000 characters is cut (the contract's limit); secrets are not scrubbed client-side (the backend refuses `secret_file` content) so file contents are **not** published in this phase, only messages, steps and output blocks. |

## 3. Design

`remote_control_client.dart` gains the contract's calls (`heartbeat`, `patchIdleTimeout`, `putProject`,
`putSession`, `postEvents`, `commands`). `RemoteSessionPublisher` (pure Dart, injected client and
clock/timers) owns: a 30 s heartbeat per linked phone, the idle state it reads back, project and
session upserts, event batching (max 50, in order, never re-sending a message by id), and a command
long-poll loop with an `after` cursor. `RemoteSessionBridge` (a widget in the shell) connects it to
the app: workspace -> project, active conversation messages -> events, commands -> chat view model.
`aura_hostd/lib/src/output_blocks.dart` is a pure parser used by the `run` handler.

## 4. Errors

* 404 on a link (phone unlinked): the link disappears from the list; its loop stops; no error UI.
* `idle_disconnected` from a heartbeat: shown as "Idle - the phone will reconnect"; heartbeats
  continue (the contract says they do not revive it) at a slower 120 s cadence.
* 409 `desktop_offline` / 429 / network error: retry with back-off (5 s doubling to 120 s).
* Unknown event or command kinds are ignored (additive contract).

## 5. Tests

hostd: `output_blocks_test.dart`; run result carries `blocks`. Client: publisher unit tests with a fake
client (heartbeat cadence, idle cadence, event diffing, 50-event batching, command cursor, stop on 404,
no approve path), file-count walk, project id, dialog idle selector. `flutter analyze`, `flutter test`,
`dart test` quoted in the PR.

## 6. Exit ("proven")
Needs a real desktop + phone against the deployed backend: message typed on the phone appears in the
IDE; an IDE reply appears on the phone; a held command can be approved from either and never without a
tap; an idle link revives without re-pairing; the project and its file count appear on the phone.
Record in `docs/reports/`; until then this phase is built and unit-tested only.
