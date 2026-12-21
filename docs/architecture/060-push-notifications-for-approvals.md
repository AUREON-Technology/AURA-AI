# ADR-060: push notification when an agent run waits for approval

Status: Proposed (server side built and tested with a recording sender; **no real push has been
sent**, and the app cannot yet obtain a token)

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

## Not built (stated, not hidden)
- **The app has no token source.** `lib/core/notifications/push_registration.dart` is the tested
  contract; obtaining an FCM token needs the `firebase_messaging` plugin plus a Firebase project's
  platform files and an iOS APNs key, which cannot be set up or checked from a headless build host.
- No real FCM delivery has been run: the sender is covered by a recording sender, and
  `FcmPushSender`'s error classification is untested against Google.
- Only "approval needed" is pushed; run-finished and run-failed are not.
- Tapping a notification does not yet deep-link to the held call.
