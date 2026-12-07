# AURA IDE remote control: shared contract (desktop IDE <-> phone Engineer tab)

Status: **Proposed**, owned by the desktop IDE session (`anas/aura-ide-desktop`). The phone
session reads this and builds against it; change it only through that session. Inputs:
`2026-12-04-aura-ide-designs-findings.md`. Nothing here is "proven" until the exit checks in
`2026-12-05-aura-ide-desktop-design.md` §9 run.

## 1. Decisions and assumptions

| # | Decision | Source |
|---|---|---|
| D1 | Phone design covers the **Engineer tab only**; Copilot and You are unchanged. | user |
| D2 | Push alerts while the phone is locked are **required for v1**; the phone builds them. | user |
| A1 | **No "auto-approve file edits."** The daemon requires `confirmed: true` for every remote `run`, `write_file`, `write_files` (`aura_hostd/lib/src/task_handler.dart`, `_requireRemoteConfirmation`). The phone's "Ask before running commands" is always on; the toggle is not built. | assumption |
| A2 | **Pairing direction follows the designs**: the phone shows a key, the IDE accepts it. The old flow (`/auth/desktop/pair/start|approve|poll`, daemon shows a code, signed-in app approves) stays and is untouched; it pairs the *daemon*. The new flow links a *phone to a signed-in IDE*. | assumption |
| A3 | Names: **Remote Control** on desktop, **Connected desktops** on phone. | assumption |
| A4 | **Both sides must be signed in to the same account.** A key never grants access to another account; accepting a key under a different account answers as an unknown key. | assumption |
| A5 | ~~Key format: 6 characters ... shown `A7K-92X`. (The desktop mock's `XXXX-XXXX-XXXX` was a placeholder.)~~ **Reversed 2026-12-06 by decision D2:** the key is 12 characters from `ABCDEFGHJKMNPQRSTUVWXYZ23456789`, shown `XXXX-XXXX-XXXX`. The IDE field accepts any case and any hyphen or space placement. Lifetime 10 minutes, single use, 5 wrong tries per 10 minutes per account. See ADR-073. | decided (D2) |
| A6 | Palette: the IDE look (`#181818`/`#1E1E1E`, blue `#3170DC`) is scoped to the desktop IDE through a theme extension. The phone's navy/accent theme is the phone session's call. The 2026-11-17 app-wide brand is unchanged. | assumption |
| A7 | Linking a phone does not by itself let it run anything. Running things still needs the daemon's own "allow control from other devices" switch (`remote_control` in `GET /host/folders`) and per-call confirmation on the phone (A1). | existing behaviour |

## 2. Routes (all under `/api/v3`, bearer auth, owner-scoped; a service key gets 404)

A route answers another person's id exactly as a missing one (404).

### Phone side

`POST /remote/pair/keys` -> `201`
```json
{ "pairing_id": "uuid", "key": "A7K-92X", "expires_in": 600, "expires_at": "2026-12-05T10:10:00Z" }
```
Creating a key cancels any older pending key of the same user. Rate limit: 10 per hour per user.

`GET /remote/pair/keys/{pairing_id}` -> poll every 3 s
```json
{ "status": "pending" | "linked" | "expired",
  "desktop": { "link_id": "...", "device_name": "ANAS-PC", "platform": "windows" } | null }
```
`desktop` is set when `status = linked`.

`GET /remote/desktops` -> `{ "desktops": [ DesktopLink ] }`

```json
DesktopLink = {
  "link_id": "...", "device_name": "ANAS-PC", "platform": "windows|macos|linux",
  "linked_at": "ISO-8601", "online": true,
  "remote_control": true | null
}
```
`online`: the account's daemon is connected right now (`/runtime/status.connected`). In v1 this is
account-level, not per desktop (one daemon per account is the supported setup; the findings list
"no per-device online flag" as a gap). `remote_control`: the daemon's switch, or `null` when offline.

`DELETE /remote/desktops/{link_id}` -> `{ "removed": true }` (idempotent). The phone can no
longer list it; the IDE sees it vanish from `GET /remote/phones`.

### Desktop side

`POST /remote/pair/accept`
```json
{ "key": "A7K-92X", "device_name": "ANAS-PC", "platform": "windows" }
```
-> `200 { "link_id": "...", "phone_name": "..."|null }`. A wrong, expired, used or foreign key is
`400 {"detail": "Key is invalid, expired, or already used."}` (never says which). More than 5
failures per user in 10 minutes -> `429`.

`GET /remote/phones` -> `{ "phones": [ { "link_id", "phone_name", "linked_at", "last_seen_at": ISO|null } ] }`

`DELETE /remote/phones/{link_id}` -> `{ "removed": true }` (the same record as the phone's
`DELETE /remote/desktops/{link_id}`; either side may unlink).

### Existing routes the phone reuses (no change)

| Need | Route |
|---|---|
| Which folders the desktop allows, `remote_control` flag | `GET /host/folders` |
| Is a daemon connected | `GET /runtime/status` |
| Run an Engineer turn against the desktop | `POST /chat` (Engineer persona) |
| See and approve a held call | `GET /approvals`; approve = `POST /chat` with `approval_ids` |
| Stop everything | `POST /agents/stop-all` |
| Push token registration | `POST /push/devices`, `DELETE /push/devices/{id}` |
| Notification kinds | `GET/PUT /me/notification-settings` |

## 3. What the phone must not assume

* No route yet gives the phone a file's content or diff, nor added/removed line counts. The phone
  file view reads `EngineerRun.sandbox_transcript` from `GET /engineering/runs`. (Backend gap;
  not in this slice.)
* No quiet hours and no "chat replies" notification kind exist server-side.
* A linked desktop that is offline answers `online: false`; do not offer to start a turn on it.

## 4. Approval ownership

| Origin of the call | Who approves | Where |
|---|---|---|
| Typed in the IDE agent panel | the person at the IDE | IDE approval card (deferred, desktop spec §5.3) |
| Started from the phone | the person on the phone | `EngineerConfirmationCard`; daemon refuses without `confirmed: true` |

The IDE never auto-approves a phone-started call, and the phone never approves an IDE-started one.

## 5. Versioning

Additive changes only. The phone should ignore unknown JSON fields. This file is the contract:
a route or field not listed here may change without notice.
