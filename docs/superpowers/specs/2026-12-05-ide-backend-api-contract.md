# AURA IDE backend: API contract (desktop IDE <-> phone Engineer tab)

Status: **Proposed**, owned by the backend session (`anas/aura-ide-backend`). Built against
`origin/main` at `a6072319`. Nothing here is "proven" until the exit checks in section 9 run; until
then a route is "built, tested in-memory" at most. Inputs: `2026-12-04-aura-ide-designs-findings.md`
and the desktop session's `2026-12-05-ide-remote-shared-contract.md` (branch `anas/aura-ide-desktop`).
This file **adopts that file's pairing routes and field names unchanged** and only adds to them.

All routes are under `/api/v3`, bearer auth, owner-scoped. A service key gets 404. Another person's
id answers exactly as a missing one (404). Additive changes only; clients ignore unknown fields.

## 0. What main already has (verified by reading code, 2026-12-05)

| Need | Already on main | Evidence |
|---|---|---|
| Approve / reject a held call from any device | `GET /approvals`, `POST /approvals/{id}/reject`; approve = `POST /chat` with `approval_ids` | `aura_core/api/approvals.py` docstring |
| Push token registration | `POST /push/devices`, `DELETE /push/devices/{id}` (`delivering` says whether a sender exists) | `api/v3.py` ~2792 |
| Push on approval needed | `PushNotifier.notify_approval_needed`, fired from the kernel when a turn holds calls | `kernel.py::_push_approval_needed` |
| Push on Engineer task finished / plan ready | `Container._notify_task_update` | `container.py` ~2542 |
| Per-kind inbox toggles | `GET/PUT /me/notification-settings` (`disabled_kinds`) | `api/notifications.py` |
| Old pairing (daemon shows a code) | `/auth/desktop/pair/start|approve|poll`, `/auth/desktop/devices` | `api/v2/auth.py` |
| Per-computer live session lookup | `HostAgentRegistry.resolve(user, device_id)` (relay-aware) | `adapters/host_agent.py` |

What main **lacks** (this PR adds all of it): phone-created pairing keys; per-desktop online status and
inactivity disconnect; line counts and a path on Engineer runs; structured output blocks; a file/diff
read route; an observable IDE session; projects with file counts; quiet hours; a `chat_reply` kind;
**the push senders ignoring the person's notification settings** (they never read them today).

## 1. Decisions (all reconciled in favour of the desktop session's contract)

* **Pairing direction**: phone creates the key, the desktop redeems it. Old flow untouched.
* **Key format**: 6 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, shown `A7K-92X`, lifetime
  10 minutes, single use. The desktop mock's `XXXX-XXXX-XXXX` is a placeholder; `accept` normalises
  (upper-case, strips spaces and hyphens) so any spelling of the 6 characters works.
* **No auto-approve file edits.** Not built. The approval gate has no off switch: every
  side-effecting Engineer call is held and needs an explicit approval (`/approvals` + `POST /chat`),
  from the IDE or the phone. The daemon additionally requires `confirmed: true` for remote writes.
* **Account scope**: both sides must be the same signed-in account (a key never crosses accounts).
* **Push while locked (v1 required)**: the backend side is complete when the section 7 events fire,
  respect the person's settings and quiet hours, and `POST /push/devices` says `delivering: true`.
  The last is a deployment setting (`AURA_PUSH_*`), not code; see section 9.

## 2. Pairing and connected desktops

### Phone

`POST /remote/pair/keys` -> `201 { pairing_id, key: "A7K-92X", expires_in: 600, expires_at }`.
Creating a key cancels the user's older pending key. 10/hour/user (429 after).

`GET /remote/pair/keys/{pairing_id}` -> `{ status: "pending"|"linked"|"expired", desktop: DesktopLink|null }`.

`GET /remote/desktops` -> `{ desktops: [DesktopLink] }` (newest link first)

```json
DesktopLink = {
  "link_id": "...", "device_name": "ANAS-PC", "platform": "windows|macos|linux|null",
  "linked_at": "ISO", "online": true,
  "daemon_connected": true, "remote_control": true | null,
  "last_active_at": "ISO|null",
  "status": "active" | "idle_disconnected",
  "idle_timeout_minutes": 30 | null
}
```

* `online` is **per desktop**: the IDE heartbeated within 90 s **or** its daemon is connected.
  `daemon_connected` is that desktop's own daemon (`daemon_device_id` given at accept; without it,
  the account's most recent daemon, which is the desktop contract's "account-level" fallback).
  `remote_control` is that daemon's switch, `null` when the daemon is not connected.
* `status = idle_disconnected` when the **phone** has not touched the link for `idle_timeout_minutes`.
  An idle link refuses phone commands with `409 {"error":"link_idle"}` until
  `POST /remote/desktops/{link_id}/reconnect` (phone, signed in) -> `{ status: "active" }`.
  `idle_timeout_minutes: null` means never.

`DELETE /remote/desktops/{link_id}` -> `{ removed: true }` (idempotent): **revoke**. Also deletes the
link's session history. Either side may unlink.

### Desktop

`POST /remote/pair/accept` body `{ key, device_name, platform, daemon_device_id?: string, idle_timeout_minutes?: int|null }`
-> `200 { link_id, phone_name: null }`. Wrong, expired, used or foreign key: `400 "Key is invalid,
expired, or already used."` (never says which). More than 5 failures per user in 10 minutes -> `429`.
(`phone_name` is `null` until the phone sends a name; the phone may pass `phone_name` when creating
the key.)

`GET /remote/phones` -> `{ phones: [{ link_id, phone_name, linked_at, last_seen_at, status, idle_timeout_minutes }] }`
`DELETE /remote/phones/{link_id}` -> `{ removed: true }`

### Either side

`PATCH /remote/links/{link_id}` body `{ idle_timeout_minutes: int|null }` (1..1440 or null)
-> the link as `DesktopLink`.

`POST /remote/links/{link_id}/heartbeat` body `{ side: "desktop"|"phone" }` -> `{ status, idle_timeout_minutes }`.
The IDE should send `desktop` every 30 s while open; the phone sends `phone` when the Engineer tab is
in the foreground (any phone command also counts). A heartbeat on an `idle_disconnected` link does
not revive it (use `reconnect`).

## 3. Projects and code sessions (the IDE publishes, the phone reads)

The server cannot see inside a desktop, so the IDE reports what it has. `project_id` is unique per link and `session_id` unique per **account** (use a uuid), both
**client-chosen** strings (1..64 chars `[A-Za-z0-9._-]`).

IDE: `PUT /remote/links/{link_id}/projects/{project_id}` body
`{ name, file_count: int|null, branch?: string|null }` -> the project. Idempotent upsert.

Phone and IDE: `GET /remote/projects` -> `{ projects: [Project] }`

```json
Project = { "project_id": "...", "link_id": "...", "desktop_name": "ANAS-PC", "name": "aura-ai",
            "file_count": 1423, "branch": "main", "session_count": 4,
            "last_activity_at": "ISO|null", "online": true }
```

`GET /remote/projects/{link_id}/{project_id}/sessions` -> `{ sessions: [Session] }`.

IDE: `PUT /remote/links/{link_id}/sessions/{session_id}` body
`{ project_id, title, status: "running"|"waiting_approval"|"done"|"failed" }` -> the session.

```json
Session = { "session_id": "...", "link_id": "...", "project_id": "...", "title": "...",
            "status": "...", "created_at": "ISO", "updated_at": "ISO", "last_seq": 17,
            "files_changed": 3, "added": 41, "removed": 7 }
```

`GET /remote/sessions?link_id=&project_id=&status=` -> `{ sessions: [Session] }` (newest activity first, max 100).

## 4. Phone observes and talks to an IDE agent session

Events (IDE appends, phone reads). `POST /remote/links/{link_id}/sessions/{session_id}/events`
body `{ events: [Event] }` (max 50 per call) -> `{ last_seq }`:

```json
Event = { "kind": "message" | "step" | "output" | "file_change" | "status",
          "role": "user"|"assistant"|null,   // message only
          "text": "...",                      // message / step; <= 8000 chars
          "blocks": [OutputBlock],            // output, see section 5
          "file": FileChange | null,          // file_change
          "step_id": "..." | null,            // step only, optional: same id = same step, updated in place
          "status": "running"|"succeeded"|"failed"|"skipped"|"blocked"|null }  // step only, optional
```

A `step` event's `step_id` and `status` are stored as one `{"type": "step_state", ...}` block (any
other blocks sent with a step are dropped), and the phone's event feed returns them at the top level.
A step sent without them is shown as a plain line, as before (added 2026-12-12).

`GET /remote/sessions/{session_id}` -> one `Session`.
`GET /remote/sessions/{session_id}/events?after=<seq>&limit=100&wait_s=0..25` -> `{ events: [{ seq, at, ...Event }], last_seq }`.
`wait_s > 0` long-polls until an event past `after` exists or the time is up (no websocket needed).

Phone -> IDE commands. `POST /remote/sessions/{session_id}/commands` body
`{ kind: "message"|"stop", text?: string }` -> `201 { command_id, seq }` (refused `409 link_idle`;
`409 desktop_offline` when the desktop is not online; a `message`, never a `stop`, is refused
`409 remote_control_disabled` unless that computer's daemon reports its Remote Control switch on,
which fails closed when there is no daemon or its switch can't be read). The IDE relays a message
as `POST /chat` with `remote_link_id: <link_id>`, which gives the turn the remote origin (the
phone's policy hold, the daemon's Remote Control and terminal switches and its approvals); it
also re-checks the daemon's switch itself and drops the message when it is off. The IDE reads
`GET /remote/links/{link_id}/sessions/{session_id}/commands?after=<seq>&wait_s=0..25` ->
`{ commands: [{ seq, command_id, kind, text, at }] }` and acknowledges nothing: it advances `after`.
A phone `message` is shown in the IDE as a user message. **Approving is not a command**: it goes
through `/approvals` + `POST /chat` as today, so it has exactly the guarantees (bound to the exact
call, one time) already tested there. The IDE's own agent turns must run through `/chat` as the same
account for the phone to see their held calls in `GET /approvals`.

Files and diffs (route 4). The IDE reports each changed file as an event with
`file: { path, added, removed, diff, content? }` (`diff` unified, <= 64 KB; `content` <= 256 KB; larger
is cut and `truncated: true`).
`GET /remote/sessions/{session_id}/files` -> `{ files: [{ path, added, removed, changed_at }] }` (latest per path).
`GET /remote/sessions/{session_id}/files/content?path=...` ->
`{ path, added, removed, diff, content: string|null, truncated: bool }`; 404 when the IDE never reported it.

## 5. Engineer runs: line counts, path, output blocks

`GET /engineering/runs` rows gain (all nullable, additive):

```json
{ "path": "src/app.py", "added": 12, "removed": 3, "diff": "@@ ... (<= 16 KB)", "blocks": [OutputBlock] }
OutputBlock = { "type": "command", "command": "pytest -q", "exit_code": 1, "stdout": "...", "stderr": "...", "truncated": false }
            | { "type": "test", "command": "...", "exit_code": 1, "passed": 41, "failed": 2, "summary": "2 failed, 41 passed" }
            | { "type": "diff", "path": "...", "added": 1, "removed": 1, "diff": "..." }
```

* `path/added/removed/diff` are set for `edit_file`, `write_file`, `write_files` (the first changed
  path for a multi-file call; `blocks` lists one `diff` block per file). `edit_file`'s tool result now
  reads `Edited <path> (1 replacement) (+A -R)` and `write_file`'s `Wrote N bytes to <path> (+A -R)`
  (the trailer is omitted when the old file could not be read, e.g. a new file: then `added` is the
  new line count and `removed` is `null`, which the phone should show as 0). Old prefixes unchanged.
* `blocks` are set for `run_command` (a `command` block, plus a `test` block when the output is a
  recognised pytest / `dart test` / `flutter test` / `npm test` / `cargo test` / `go test` summary)
  and `git_diff`. `sandbox_transcript` is unchanged.
* **Live step events**: a `succeeded` `step` frame on `/chat/stream` and the tasks stream now carries
  `blocks` (same shape, each stream cut to 4 KB) and, for edit tools, `path`, `added`, `removed`;
  these keys are **absent** on steps of other tools. Previously a successful step carried no output at all.
* `GET /engineering/runs/{run_id}` -> one row (same shape). `GET /engineering/runs/{run_id}/file` ->
  `{ path, added, removed, diff, content: null }`. **Limitation:** a run's full file content is not
  stored (only the change), so `content` is always `null` here; the phone shows the diff. An IDE
  session's `files/content` (section 4) has the content because the IDE reports it.

## 6. Notification settings, quiet hours, `chat_reply`

`GET /me/notification-settings` response (additive; `kinds` unchanged):

```json
{ "kinds": { "approval_pending": true, "task_finished": true, "chat_reply": true, "...": true },
  "push_enabled": true,
  "quiet_hours": { "enabled": false, "start": "22:00", "end": "07:00", "timezone": "Africa/Cairo" },
  "updated_at": "ISO|null" }
```

`PUT /me/notification-settings` body (all optional; **omitted = unchanged**, except `disabled_kinds`
keeps its existing replace semantics when present; an entirely **empty body** still means "turn every
kind on", as before):
`{ disabled_kinds?: [..], push_enabled?: bool, quiet_hours?: { enabled, start: "HH:MM", end: "HH:MM", timezone: IANA } }`.
A window may cross midnight. Unknown timezone -> 422.

* New kind **`chat_reply`** (params `session_id`, `link_id|null`): created when an assistant message
  arrives in a phone-linked IDE session (section 4) or a background chat finishes. It is **not**
  created for interactive `/chat` the caller is waiting on.
* **Kinds**: a kind switched off is neither stored nor pushed. `push_enabled: false` stops every push
  and keeps the inbox. **Quiet hours** suppress pushes only; the inbox still records them. Quiet
  hours do not hold back an approval, they delay its push: nothing is queued, the inbox row remains
  and `GET /approvals` is the source of truth when the person opens the app.
* Pushes already fired on main (`approval_pending`, `task_finished`, `plan_ready`) now go through
  these checks; before this change they ignored the settings entirely.
* Push stays generic (no file paths, commands or message text), as ADR-060 requires.

**Per-computer online** is `GET /remote/desktops` (there is no `/host/devices`). **Secret files**: a change to a path like `.env`, `*.pem`, `*secret*` keeps its counts but never its body; `/engineering/runs/{id}/file` and `/remote/sessions/{id}/files/content` answer `403 {details:{reason:"secret_file"}}`.

## 7. Push events the phone can rely on

| Event | `data.type` | Fired when |
|---|---|---|
| Approval needed | `approval_needed` | a turn holds side-effecting calls (any surface, IDE or phone) |
| Task finished | `task_finished` | an Engineer task ends (succeeded/failed/cancelled) |
| Plan ready | `plan_ready` | an analyst plan waits for review |
| Chat reply | `chat_reply` | section 6 |
| Session finished / failed | `session_finished` / `session_failed` | the IDE reports a session `status` event of `done` / `failed` (once per outcome); also notification kinds of the same names |

`data` carries ids only (`turn_id`, `session_id`, `task_id`, `link_id`). Throttle: one approval push per
user per 20 s (existing).

## 8. Things the designs need that are still missing (not built here)

| Gap | Evidence | Who |
|---|---|---|
| A run's full file content on the phone | runs store the change only (section 5) | IDE sessions cover it (section 4) |
| Push **delivery** | `push_notifier.delivering` is false without a sender; sender wiring is deployment configuration | owner: set the FCM sender env, then `GET`/`POST /push/devices` shows `delivering: true` |
| Auto-approve file edits | deliberately refused (section 1) | n/a |
| Websocket/SSE for the phone | long-poll (`wait_s`) is what v1 offers | later, additive |
| Desktop daemon file counts | the IDE reports `file_count` itself; the daemon has no count call | IDE |
| Cross-device ordering of sessions on several workers | events live in Postgres, so any worker serves them; the in-memory adapter is single-process | n/a |

## 9. Exit checks (what would make this "proven")

Built and tested in-memory by `pytest` (counts in the PR). **Not proven** until: migration `0044`
round-trips on real Postgres (`tests/load/test_migration_roundtrip_postgres.py`, runs in CI), an
FCM sender is configured and a locked phone receives an `approval_needed` push, and a phone paired
with a real IDE shows the session. None of these ran here.

## 10. Addendum (2026-12-05, later phases): route index and guarantees

All four later-phase items are **already built on this branch**; the shapes are in the sections
named below, unchanged. This index is what the phone and desktop sessions code against.

| Item | Routes (all `/api/v3`) | Shapes |
|---|---|---|
| 1. Structured command/test output | `GET /engineering/runs`, `GET /engineering/runs/{id}` (`blocks`); live: `succeeded` `step` frames on `/chat/stream` and the task stream carry `blocks` (+ `path/added/removed` for edit tools) | section 5 |
| 2. Reconnect after idle | `GET /remote/desktops` (`status: "idle_disconnected"`), `POST /remote/desktops/{link_id}/reconnect` -> `{status:"active"}`, `PATCH /remote/links/{link_id}` `{idle_timeout_minutes}` | section 2 |
| 3. Join/observe an IDE session | IDE: `PUT /remote/links/{link_id}/sessions/{session_id}`, `POST .../events`, `GET .../commands`. Phone: `GET /remote/sessions`, `GET /remote/sessions/{id}`, `GET /remote/sessions/{id}/events?after&wait_s`, `POST /remote/sessions/{id}/commands` `{kind: message\|stop, text}`, `GET /remote/sessions/{id}/files[/content]` | sections 3-4 |
| 4. Projects with file counts | IDE: `PUT /remote/links/{link_id}/projects/{project_id}`; phone: `GET /remote/projects`, `GET /remote/projects/{link_id}/{project_id}/sessions` | section 3 |

Guarantees (each has a test):

* **Reconnect needs no re-pairing** and is owner-checked: another account's `link_id` is a 404, and a
  phone heartbeat never revives an idle link; only `reconnect` does. While idle, phone commands are
  `409 {"error":"link_idle"}`; with the desktop offline, `409 {"error":"desktop_offline"}`.
* **Approvals are never a `/remote` command.** `kind` accepts only `message` and `stop`; anything else
  (including `approve`) is 422. A held call is released only by `POST /chat` with its `approval_ids`
  (bound to that call, one time), after `GET /approvals` lists it. Rejecting is `POST /approvals/{id}/reject`.
  There is no auto-approve setting anywhere.
* **Ownership**: every route above is covered in `tests/security/test_idor.py` (user B gets 404/403 and
  sees no content).
* **Secret files** keep counts but never a body (section 6 note).
* **Notifications** `chat_reply`, `session_finished`, `session_failed` are created and pushed when the IDE
  posts an assistant message or a `status` event of `done` / `failed`.

Not covered by tests that run here: delivery to a real locked phone (needs the FCM service-account key
on the deployment) and a real IDE paired with a real phone. The default pytest run has
`skipped` tests that pre-date this work (the legacy unittest suite reports 45 skipped); none were added
or disabled by this branch.
