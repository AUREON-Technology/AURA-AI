# Phone alerts that arrive, open the right screen and tell the truth

Owner request 2026-12-29: "also check the notification system and the firebase configration", then "All ten alert
fixes" on the findings page (private page in the owner's Claude account, with the screens and the flow before and
after). Builds on ADR-060, ADR-065 and KAN-335.

## User decisions (do not re-ask)

1. Build all ten fixes, in one draft pull request.
2. Fixes 7 and 8 stay out of the files the code sessions work is changing.
3. The owner merges, sets `AURA_PUSH_ENABLED=true` on the `AURA-AI` service, builds the Android app and tests on a phone.

## What was wrong

No phone has registered in 30 days and nothing has been sent. The server could not send even with a phone: push read
its Firebase key only from a file, while production has the key as `FIREBASE_CREDENTIALS_JSON` for sign-in, and the
switch is named `AURA_PUSH_ENABLED`.

## Server (`aura_backend/aura_core`)

1. **Sending.** `PushSettings.credentials_env`: `AURA_PUSH_FCM_CREDENTIALS_JSON`, else `FIREBASE_CREDENTIALS_JSON`. Only
   the *name* is a setting; the value is read when the first alert is sent and is never logged. A file still wins. An
   unreadable key leaves push off and says so in the log. `AURA_PUSH_ENABLED` stays the only switch.
2. **Reliability** (fix 10). One retry for a temporary failure, in the background; a 10 s limit per attempt;
   `aura_push_sends_total{kind,outcome}`; the 20 s limit is per person *and* session or build; an approval alert expires
   with the approval; a token from another Firebase project is forgotten.
3. **Session details** (fix 7). `approval_pending` inbox rows carry `session_kind`, `link_id` and `task_id`.
4. **Cloud endings** (fix 8). `AnnouncedTurnStatus` (`tools/cloud_session_alerts.py`), around the turn hooks the code
   sessions work is changing, tells the container when a turn ends a session `done` or `failed`; the inbox row and the alert carry `session_kind: cloud`. A turn the person stopped, or one that waits for
   approval, is not announced as finished.
5. **Test alert** (fix 4). `POST /api/v3/push/devices/{device_id}/test` sends one alert to that device of the caller and
   nobody else, at most one per 10 s.

## App (`aura_client`)

1. Registers again after every sign-in (fix 2).
2. An alert tapped while signed out waits, and opens after sign-in (fix 3). Dropped after 15 minutes or a sign-out.
3. The Notifications page says what is true (fix 4): off with "Turn on alerts", on with "Send a test alert", waiting on
   AURA's side, or not registered with "Try again".
4. An alert that arrives while the app is open shows as a message with "Open" and refreshes the inbox; not when its own
   page is already open (fix 5). Android gets an "AURA alerts" channel, a status bar icon and a colour.
5. Words for `chat_reply`, `session_finished`, `session_failed`, `membership_ended` and a paused agent (fix 6).
6. Every inbox row and alert opens the page it is about (fix 7).
7. Switches for Replies and for all alerts on the phone (fix 9).

## Contract (additive)

- `POST /push/devices/{id}/test` answers `{"status": "sent" | "off" | "not_registered" | "too_soon" | "failed"}`.
- New alert `type` `test`. Session alerts may say `session_kind: cloud`. `approval_pending` has the three new params.
- An app without the channel still shows alerts (Android falls back to its default channel).

## Rollout

Server first or app first, both are safe. Nothing is sent until the owner sets `AURA_PUSH_ENABLED=true`. iPhone is not
part of this: it needs Apple's push key.

Owner steps, in order: merge; set `AURA_PUSH_ENABLED=true` on the `AURA-AI` service (`FIREBASE_CREDENTIALS_JSON` is
already there); build and install the Android app; run the test below. The unprefixed `PUSH_ENABLED` does nothing and
can be removed.

## What the tests here cannot show

Google accepting the key and delivering to a real phone, the Android channel and icon on a device, and the Android
build (no Android SDK here; CI builds it).

## Manual test (a real Android phone, after merge, the setting and a new build)

1. Sign in, open Engineer > Notifications. Expected: "Alerts are off on this phone" with **Turn on alerts**.
2. Tap it and allow. Expected: "Alerts are on for this phone" with **Send a test alert**.
3. Tap **Send a test alert** with the app open. Expected: a message at the bottom of the app.
4. Tap it again and lock the phone at once. Expected: an alert with the AURA icon, in the "AURA alerts" channel.
5. Close the app fully, tap that alert, sign in if asked. Expected: the Notifications page opens.
6. Sign out, sign in without closing the app, send a test. Expected: it arrives.
7. Start a cloud session, leave the app, wait for it to end. Expected: "A code session has finished", opening that session.
8. Have a cloud session ask for approval. Expected: the alert and the inbox row both open that session.
9. Turn off **All alerts on your phones**. Expected: the page says so; a finished session sends none, and the inbox
   still lists it.
10. Switch the app to Arabic and open the inbox. Expected: every row in Arabic, none reads "Update the app".
