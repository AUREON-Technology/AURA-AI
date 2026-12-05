# Phone Engineer tab, later phases: output blocks, reconnect, joining IDE sessions, projects (spec)

**Date:** 2026-12-05 · **Status:** approved by the owner (relayed 2026-12-05) · **Branch:**
`anas/aura-ide-phone` · **Scope:** `aura_client/` only. No `aura_backend/` edits: the backend session
owns the server. Builds on `2026-12-05-aura-ide-phone-design.md` and codes against the backend
contract `2026-12-05-ide-backend-api-contract.md` (sections 2 to 5, on `anas/aura-ide-backend`).
Shapes below are that contract's as read on 2026-12-05; **re-check its addendum before merging**.

## 1. Goals

1. **Output blocks.** A command, a test summary and a diff from a run show as blocks in Activity.
2. **Reconnect.** A desktop link left idle past its limit says so and reconnects with one tap.
3. **Join an IDE session.** From the phone: watch an IDE agent session live, send a message, stop it,
   and approve its held calls with today's approval path.
4. **Projects.** The desktops' projects with file counts, and each project's code sessions.

**Non-goals:** the contract's server-run turns for sessions started on the phone; editing files;
live blocks inside the phone's own Engineer chat (the chat engine's step frames are not changed
here: blocks show in Activity and in joined sessions); phone-side idle timeout settings.

## 2. Behaviour

### 2.1 Output blocks
`EngineerRun.blocks` parses `command`, `test` and `diff` blocks; an unknown `type` is skipped, so a
newer server cannot break the list. `OutputBlocksView` shows, in the Activity detail sheet, a command
block (command, exit code in words, stdout and stderr in the terminal view, "cut" when truncated), a
test block (summary line, passed and failed counts, never colour alone) and a diff block (the
existing diff view). A row without blocks keeps today's transcript. A run's `diff`/`path` view stays.

### 2.2 Reconnect
`GET /remote/desktops` rows with `status = idle_disconnected` say "Disconnected after inactivity" and
show **Reconnect** (`POST /remote/desktops/{link_id}/reconnect`). A phone command answered
`409 link_idle` shows the same Reconnect in the joined-session page, then retries nothing by itself:
the person sends again. `409 desktop_offline` says the computer is offline and sends nothing.

### 2.3 Joined session page (`/engineer-remote-session/:id`)
Header: title, status in words, project and computer. Body: events oldest first from
`GET /remote/sessions/{id}/events` (`message`, `step`, `output` blocks, `file_change` with `+A −R`
opening the file's diff from `/remote/sessions/{id}/files/content`, `status`). It follows the session
by long-poll (`wait_s=20`, `after=last_seq`), pauses when the page is not on screen, and says "Lost
connection" with a retry after repeated failures. Composer: **Send** posts a `message` command,
**Stop** a `stop` command; both refused with a word-for-word reason (idle, offline). **Approvals** are
not commands: the existing `ServerApprovalsBanner` (`/approvals` filtered to this session, approve =
`POST /chat` with `approval_ids`, per-call, bound to the exact call) is shown unchanged, so the
approval rules of ADR-006 and the daemon's `confirmed: true` still apply. The phone never approves
an IDE call any other way, and shows no "approve all".

### 2.4 Projects
`/engineer-projects`: `GET /remote/projects`, a card per project (name, computer, branch, file count,
session count, last activity, an offline marker in words), search. A project opens its page:
`GET /remote/projects/{link_id}/{project_id}/sessions`, each session a row (title, status, `+A −R`)
that opens 2.3. The Engineer menu gets **Projects**. Projects are read-only on the phone: the IDE
publishes them, so there is no create button (a control that does nothing is an anti-goal).

## 3. Degrading
A 404 from any `/remote/*` route means an older gateway: the page says so and offers nothing it
cannot do. Failures keep the screen and say what failed.

## 4. Evidence
`flutter analyze` and `flutter test` counts in the PR. Widget tests per state above. **Not shown
without a real server and an IDE:** following a live session, an approval round trip, idle
disconnect on a real clock. Built, not proven, until a live check goes in `docs/reports/`.
