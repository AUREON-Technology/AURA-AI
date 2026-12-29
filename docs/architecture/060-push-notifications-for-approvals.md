# ADR-060: push notification when an agent run waits for approval

Status: Proposed (server and Android app built and tested with a recording sender; **no real push has
been sent**; amended 2026-12-29)

## Problem
An Engineer run that holds a call for approval (ADR-006/040) waits silently until the person opens
the app. On a phone that means a run can sit for hours.

## Decision
- A device registers its push token: `POST /api/v3/push/devices`, `DELETE /api/v3/push/devices/{id}`
  (owner-scoped, service keys refused). Table `aura_push_devices` (migration 0042). A token identifies
  one install: registering it under another account moves it, so a phone that changed hands never
  notifies the old account. At most 10 devices per user, newest kept.
- `PushNotifier` (`aura_core/push/`) sends one nudge per user per 20 s when `_hold_for_confirmation`
  holds a call (fire-and-forget; a failure never reaches the turn). Dead tokens (`UNREGISTERED`) are
  forgotten; other errors keep the token.
- **The message is generic** ("A step is waiting for your approval.") with ids only in the data
  payload. Tool arguments, paths and commands are never sent. `AURA_PUSH_INCLUDE_DETAIL=true` adds the
  one-line headline, off by default because it shows on a lock screen and passes through Google.
- Sending needs `AURA_PUSH_ENABLED=true` **and** `AURA_PUSH_FCM_CREDENTIALS_FILE` (a path to a Firebase
  service-account file; the key is never a setting). `firebase_admin` is imported lazily in
  `adapters/fcm_push.py`. Without both, devices still register and `delivering: false` says so.

## Language (KAN-335)
- Every push has `ar` and `en` words in `aura_core/push/copy.py`. The routing fields (`type`,
  `session_kind`, `link_id`, ids) do not depend on the language.
- **Which language** (first match wins): the `language` the caller passes (an approval push uses the
  turn's own, `reply_language(message, preferred_language)`); else the person's **last-seen
  `X-Client-Language`**; else **English**. Anything that is not `ar`/`en` (including a junk header or
  an unreadable cache) counts as absent, so a bad value never drops a push.
- **Where the last-seen language lives:** the shared cache, key `push:lang:<user>`, 90-day TTL,
  refreshed by every chat turn that carries the header (`PushNotifier.remember_language`, called from
  `to_turn` in `api/v3.py`; unchanged values are not rewritten, service keys never write). **No
  database change.** A cache that is cleared or evicted simply means English until the next request.
- `users.language` (migration 0022, written by the v2 auth and insights routes) also exists, but
  `aura_core` may not import the legacy `infrastructure` package (ADR-002), so the notifier does not
  read it. Reading it through a probe attached by `aura_service`, as `redis_eviction_probe` does, is
  the follow-up if a durable value is wanted.
- `include_detail` text is the held action's own headline and is never translated; it stays refused
  in staging and production.

## Amendment 2026-12-29: alerts that arrive ([plan](../plans/phone-alerts_plan.md))
Production had registered no phone in 30 days and sent nothing, because the only accepted key was a file and
Railway holds the key as a variable. This changes the decision above where it says so.
- **The key** may also be the service-account JSON in the environment: `AURA_PUSH_FCM_CREDENTIALS_JSON`, else
  `FIREBASE_CREDENTIALS_JSON`, which sign-in already uses. A file still wins. The value is still not a setting:
  `PushSettings.credentials_info` reads it when it is needed, and it is never logged. `AURA_PUSH_ENABLED=true` is
  still required, so a merge sends nothing by itself. Push on with no usable key logs a warning at start.
- **One nudge per 20 s is per session (or task, or run)**, no longer per user: a second session's approval was
  dropped in silence. The collapse key follows it.
- **An approval alert expires with the approval** (an hour for a chat turn, the hold's window otherwise).
- **One more try** for a passing failure, 3 s later and in the background; each attempt is cut off at 10 s;
  `aura_push_sends_total{kind,outcome}` counts them. The tag makes a repeat replace the alert already showing.
- `SENDER_ID_MISMATCH` is recognised as the SDK reports it (`SenderIdMismatchError`), so a token from another
  Firebase project is forgotten too.
- **Cloud sessions**: a turn that ends one `done` or `failed` is announced with `session_kind: cloud`.
- `POST /api/v3/push/devices/{id}/test` sends one alert to that device of the caller. It skips the person's
  switches and quiet hours, because they asked for it while looking at the phone.
- The Android app has the channel `aura_alerts`, an icon and a colour, and shows alerts that arrive while it is open.

## Not built (stated, not hidden)
- **No real FCM delivery has been seen.** The message and the errors are checked against the SDK's own types, not
  against Google.
- **iPhone.** It needs Apple's push key and a Firebase iOS file in the app.
- The retry lives in memory: a server that stops within those 3 s loses it. The inbox still has the row.
