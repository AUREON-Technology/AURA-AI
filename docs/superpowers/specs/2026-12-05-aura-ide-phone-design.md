# AURA phone app: Engineer tab, remote control and push (spec)

**Date:** 2026-12-05 · **Status:** draft for the owner · **Branch:** `anas/aura-ide-phone` ·
**Scope:** the Engineer tab of `aura_client/` and the `aura_backend/` work it needs. Copilot and
You stay as they are. The desktop IDE and `aura_hostd/` are not touched.

Facts about today's code were read on 2026-12-05 at `origin/main` `f523b975`. Nothing here is
proven until the evidence in section 8 exists.

## 1. How this relates to what is already on `main`

This work started from `2026-12-04-aura-ide-designs-findings.md`, written before the owner approved
two specs that now sit on `main`:

- `2026-12-04-aura-engineer-phone-redesign-design.md` (the "phone spec", approved)
- `2026-12-04-aura-desktop-ide-redesign-design.md` section 4 (the "shared contract", approved)

and before the phone's phase 1 (Engineer home, session page, new-session sheet, the Engineer
palette) was merged. So this document **does not redo them**. It specifies the part of the phone
spec that is still unbuilt and that the task named: Remote Control status, notification settings,
push, and the backend gaps. Phone spec section 9 calls these phases 2, 3 and 6.

The sibling branch `anas/aura-ide-desktop` did not exist on the remote when this was written
(`git ls-remote`, 2026-12-05), so there was no newer contract to fetch. The approved section 4 is
the contract used. **Re-check that branch before merging** (section 9).

## 2. Assumptions (the task's defaults, and what changed)

| # | Default in the task | What this spec does | Why |
|---|---|---|---|
| a | No "auto-approve file edits"; approvals always confirm | **Kept.** The switch is not built. The approval card stays `EngineerConfirmationCard`. | Matches phone spec 4.4's "greyed until desktop phase 6". Nothing looks live and does nothing. |
| b | Phone shows a key, 10 minutes, "Connected desktops" with online status | **Partly.** "Connected desktops" with online status is built. The phone-shows-a-key direction is **not built**: the key is redeemed by the computer's own `aura_hostd`, which is the desktop session's area, and nothing on the server can redeem one yet. Pairing a computer keeps today's direction (the computer shows its code, the phone approves it) and is reachable from the new page. | A screen that shows a key nobody can redeem is an anti-goal of the phone spec. |
| c | Navy `#0C1220`/`#121A2D` with `#6EA8FC` | **Not used.** The Engineer palette on `main` (grey with `#3170DC`, light and dark) stays. | The owner chose it in the approved shared contract (4.1) and it is merged. The default applies only where the owner had not decided. |
| d | Keep cloud workspaces and GitHub tasks | **Kept.** | Phone spec 12.1. |

## 3. Goals and non-goals

**Goals**

1. The phone receives push alerts when a session needs approval, finishes, or fails, with the phone
   locked (required for v1).
2. A Notifications page with toggles and quiet hours, replacing the greyed row in the Engineer menu.
3. A Remote Control page listing "Connected desktops" with online or last seen, replacing the
   greyed row.
4. Backend: line counts and the path on every file change, a route to read one file's diff, a
   per-device online flag, and a "chat reply" notification kind.

**Non-goals (in this change)**

- Server-run live sessions, joining a session started at the desk, cloud sessions, projects and
  builds-in-projects (phone spec phases 4 and 5).
- Pairing by a key shown on the phone, and any `aura_hostd` or desktop change.
- Auto-approve of file edits; approving from a notification.
- Undo of a change; reading a file that was not changed by a run.

## 4. Backend (moved out of this branch)

**Scope change from the owner, relayed 2026-12-05:** a backend session (`anas/aura-ide-backend`) owns
all `aura_backend/` work. This branch therefore carries no backend edits. What this session built
and tested for it (migrations `0044` and `0045`, line counts, the file route, quiet hours with
`push_enabled`, the push gate, session alerts, `GET /host/devices`, with 15 real-Postgres checks) is
preserved unchanged on branch `anas/aura-ide-phone-backend` for that session to take or drop. The
text below describes that work and the shapes the client codes against; the authority is the
backend contract `2026-12-05-ide-backend-api-contract.md` on `anas/aura-ide-backend`. The client
**needs** from it: `/engineering/runs` rows with `path/added/removed/diff`, `/engineering/runs/{id}/file`,
`quiet_hours {enabled,start,end,timezone}` on `/me/notification-settings`, and kinds
`session_finished`/`session_failed`. It also calls `GET /host/devices` (per-computer online), which
the contract does not list; on a server without it the page says it cannot list computers.
Until those land on `main` the Notifications quiet hours and the diff view do nothing on a live server.

All additions are optional: an older client ignores them, and a phone with an older server keeps
today's behaviour and greys what the server cannot do.

### 4.1 Notification settings, kinds and quiet hours

- New kinds in `domain/notifications.py`: `session_finished` (an Engineer turn ended),
  `session_failed` (it ended failing, or its last command or test failed) and `chat_reply` (a chat
  reply arrived for a device that was not watching). `approval_pending` already exists and is the
  "needs approval" toggle.
- `NotificationSettings` gains `quiet_hours`: `enabled`, `start` and `end` (`"HH:MM"`, local), and
  `timezone` (an IANA name), and `push_enabled` (false stops every push and keeps the inbox). A
  window may cross midnight. These are the names the IDE backend contract
  (`anas/aura-ide-backend`, section 6) gives, adopted so the two do not fork.
- `GET /me/notification-settings` returns the kinds as today plus `quiet_hours`.
  `PUT /me/notification-settings` accepts `quiet_hours` and `push_enabled` **optionally**. A request without it leaves
  the stored value alone, so today's client, which sends only `disabled_kinds`, cannot clear it.
  An invalid time or time zone is a 422.
- Migration `0045` adds the five columns to `aura_notification_settings` (all with defaults, so
  existing rows read as "quiet hours off"). The downgrade drops them.

### 4.2 Push follows the settings

- `PushNotifier` asks the person's settings before sending. A switched-off kind sends nothing.
  Inside quiet hours **no push of any kind is sent**; the inbox item is still written. Outside them
  nothing changes.
- New `notify_session_event(user_id, kind, session_id)`: generic text, never a title, command, file
  name or the action's headline (phone spec 6.7). The data payload carries `type` and
  `session_id` so a tap can open the session.
- The existing held-turn push (`notify_approval_needed`) takes the same gate. Its text and its
  `AURA_PUSH_INCLUDE_DETAIL` switch are unchanged for Copilot; for an Engineer turn the headline is
  never added.
- The 20 second per-person limit stays, and now applies per kind.
- Nothing is sent when no sender is configured, as today. **Owner step:** `AURA_PUSH_ENABLED`, a
  Firebase service-account file, and for iOS an Apple push key; whether the live server has them
  was not checked.

### 4.3 Line counts and the path on a change

- `edit_file`, `write_file` and `write_files` end their result with ` (+A -R)` per file.
  `delete_file` and `rename_file` keep their exact text (`Deleted <path>`, which a test and the tool
  description promise) and are not counted. Existing prefixes are unchanged, so no caller
  or test that matches on the start of the text breaks.
- `EngineerRun` gains `path`, `lines_added`, `lines_removed` and `change_diff` (all optional). A
  `write_files` call is recorded as one row per file, with the call id suffixed `#<n>`.
- `GET /api/v3/engineering/runs` returns `path`, `added`, `removed` and `diff` (cut to 16 KB), as the
  IDE backend contract (section 5) names them. Migration `0044` adds the four columns (nullable);
  its downgrade drops them.
- Counts for a whole-file write are lines added against the previous content when the tool could
  read it, and all lines added when the file is new. `write_files` with `content` cannot read the
  old file; its removed count is reported as `null`, not zero.

### 4.4 Reading one file's diff

`GET /api/v3/engineering/runs/{run_id}/file` (the contract's route) returns the run's `path`,
`added`, `removed`, a unified `diff` capped at 64 KB (`truncated` says so; `basis` is
`tool_arguments`) and `content: null`: a run keeps the change, not the file. Only the owner's own runs; another person's id is a 404.
A secret file (`.env`, keys, credentials) answers 403 with `details.reason = secret_file` and no
content. The diff is built from what the call was *given* (an edit's find and replace, or a new
file's content) and kept with the run, so it works with the computer off; it is **not** the file's
real diff against disk, and the screen says so. It is **not** a
general file browser (shared contract 4.8).

### 4.5 Which computers are online

`GET /api/v3/host/devices` lists the caller's paired computers: `device_id`, `name`, `online`
(the live host-agent registry's answer), `last_seen` (a best-effort record in the shared cache,
written when the computer connects, while it stays and when it leaves; `null` when unknown),
`paired_at`, and `remote_control` as the computer itself reports it (`null` when offline, too old
to say, or slow to answer). `terminal` is **not** reported: the daemon does not declare it to the
server today. App sign-ins are not computers and are not listed. `supported: false` on a
deployment with no device registry. The route writes nothing and never starts a computer.

## 5. Client

All Engineer screens already use `EngineerTheme`. New text goes in `app_en.arb` and `app_ar.arb`.

- **Push (phone only).** A `PushRegistrar` gets the device's token from `firebase_messaging` behind a
  small interface (so tests use a fake) and registers it with `POST /api/v3/push/devices`. It asks
  for permission **when the first Engineer session is started**, not at launch. It unregisters on
  sign-out and re-registers when the token refreshes. A tap on an alert opens
  `/engineer-session/:id`. The web build does none of this and shows the row greyed with the reason.
- **Notifications page** (Engineer menu): three toggles (Needs approval, Session finished, Errors
  and failed tests), a quiet hours switch with start and end times, and a line saying alerts are off
  in the phone's settings when permission is refused. Saving sends the whole list of off kinds and
  the quiet hours, and never drops kinds the page does not show (billing and others): it merges into
  what the server returned.
- **Remote Control page** (Engineer menu, and one row under You > Settings on phone and web):
  "Connected desktops" with online or last seen and whether Remote Control is on; **Disconnect**
  (today's revoke, after a confirmation that says the computer must be paired again); the line that
  commands always ask. With none paired the page says how a computer gets paired (sign in on it).
  There is **no Pair button**: the phone cannot pair a computer today (the daemon is paired from
  the computer itself), and the phone-shows-a-key direction is not built (section 2b). "Auto-approve
  file edits" is shown greyed as "Not available yet".
- **Changes.** The Activity list shows `path  +A −R` on a file-change row, and its detail shows the
  diff with a copy button, a note when it was cut, and the note that it is built from what the
  Engineer was asked to change. Session tool rows do not show counts: a run row names a turn, not
  the conversation, so mapping it into a transcript is future work.

## 6. States the screens must say in words

Push permission refused; notifications off for a kind; quiet hours on; no computer paired; computer
offline (with last seen); server too old for the page (greyed with the reason); diff too large
(cut, with a note); secret file (not shown).

## 7. Cross-cutting

- Status is never shown by colour alone. The palette is the merged one, so no contrast change.
- Quiet hours are evaluated on the server in the person's stored time zone, so a phone in another
  time zone and a stale app cannot defeat them.
- Alert text names only the kind. Payloads carry ids, never content.
- Android first for push. iOS needs the owner's Apple key and a Firebase iOS file the repository
  does not have, so on iOS and the web the registrar does nothing and the Notifications page says
  alerts are not available on this device.
- Push text is fixed English: the server stores no language per person. The payload carries `type`
  and `session_id`, so the app can localise when it handles the message itself.

## 8. Evidence required

Built is not proven. For this change:

- `pytest` and the legacy `unittest` suite for the backend; `alembic` upgrade and downgrade of `0044`
  and `0045` against a real Postgres where one can be started.
- `flutter analyze` and `flutter test` counts quoted.
- Not shown without a device and a configured server: a real alert reaching a locked phone, quiet
  hours at the boundary on a real clock, the permission prompt on Android and iOS, the page beside
  the design, right-to-left layout by eye. A live check goes in `docs/reports/`; until it does,
  this is **built, not proven**.

## 9. Overlap with the sibling sessions

Two sibling branches published contracts while this was being built: `anas/aura-ide-desktop`
(`2026-12-05-ide-remote-shared-contract.md`, with `/remote/*` pairing routes) and
`anas/aura-ide-backend` (`2026-12-05-ide-backend-api-contract.md`). They overlap this change:

- **Names adopted from them:** quiet hours as `start`/`end` `"HH:MM"` plus `push_enabled`; run rows
  as `path`/`added`/`removed`/`diff`; the file route as `/engineering/runs/{id}/file`.
- **Not adopted, and why:** the contract's `edit_file` result text `(1 replacement, +A -R)` would
  break `test_open_workspace_tools.py`, which matches the start `Edited <path> (1 replacement)`;
  this change appends ` (+A -R)` instead. Whichever merges second must reconcile the parser
  (`domain/change_summary.py::parse_changes`).
- **Migrations:** this change uses `0044` (engineer run changes) and `0045` (quiet hours and
  `push_enabled`). The backend contract also names `0044`; the second to merge renumbers.
- **Remote Control page:** it lists `GET /host/devices` (paired daemons with a live per-computer
  `online`). The contract's `GET /remote/desktops` (phone-to-IDE links, with the phone-shows-key
  pairing) is not on `main`, so the page does not call it yet; moving the list to it, and adding
  "pair a desktop" with a key, is the follow-up once that lands.

## 10. Open items for the owner

1. Re-read `anas/aura-ide-desktop` and `anas/aura-ide-backend` before merging (section 9).
2. Phone-shows-a-key pairing needs the server to issue and redeem a key and `aura_hostd` to ask for
   it. Decide who builds the server half (the desktop session owns the contract).
3. Whether the live server has push configured.
4. `chat_reply` is added as a kind and a setting; nothing sends it yet, because chat replies are not
   delivered to a closed app today. The phone spec lists it as not built; the task asked for the
   kind.
