# Plan: profile page, the "can't verify this phone" notice, and how often the phone is checked

Status: **approved and built on 2026-12-29** (the owner said "Build draft PR" to items 2 to 12 of the design page).
Tested locally in English and Arabic; the checks on a real phone below are still open. Scope: `aura_client` only. The
server half is its own pull request, `claude/play-integrity-app-name`.

## Goal

A phone that Google can vouch for signs in without being asked to prove itself with every request. A phone the server
cannot verify says so plainly, on every screen, without telling the person to sign out. The profile page shows only
what a person can use, with nothing covering it.

## Decisions (do not re-ask), 2026-12-29

| Item | Decision |
|---|---|
| 1 | The owner switched on the Play Integrity API in Google Cloud. |
| 2 | Google is asked for a check at sign-in (`/token`) only. Every other call sends platform, language and time zone. |
| 3 | After a refusal the app waits 1, 2, 5, then 15 minutes before checking by itself. "Try again" does not wait, except for 15 seconds between two checks. |
| 4 | A 401 while the phone is unverified never says "sign in again": it cannot help, and signing out loses unsynced changes. |
| 5 | Ask Copilot shows on Inbox, Plan and the Settings menu only, each with free space under its last row. (Superseded 2026-12-30: the button is gone, see [`simpler-app-screens_plan.md`](simpler-app-screens_plan.md).) |
| 6 | The notice sits below the status bar, names what is off, and has "Try again" in place of "Dismiss". |
| 7 | The device attestation card is gone from the profile page. |
| 8 | The profile page's margin is inside its scroll view. |
| 9 | Filled buttons use the app's own font. |
| 10 | Without a photo, the first letter of the name is drawn in the app. No name goes to an image service. |
| 11 | No "Authorized User" badge and no "Session Operations"; Sign out is a full-width button. The page is "Profile and security", and the second Arabic card is "نسخة من بياناتك". |
| 12 | The server refuses a phone's "I have no token" marker without asking Google (the server pull request). |

**Not decided, unchanged here:** what to do with phones that cannot pass Google's check. They are refused, as before.

## Built

- `core/security/device_validation_service.dart`: `requestHeaders()` for every ordinary call; `getAttestationHeaders()`
  for `/token` only, always fresh. The attestation cache is gone. A test fails if another file asks for an attestation.
- `core/auth/token_manager.dart`: the waits, `retryDeviceCheck()`, and a dropped connection no longer hides a refusal.
- `core/network/aura_api_error.dart`: a 401 while the phone is unverified has the slug `device_unverified`.
- `features/auth/presentation/device_unverified_notice.dart`: the notice, above every screen, for signed-in people.
- `features/sync/signed_in_session.dart`: when a refused phone passes, alerts register, the team is checked, sync runs
  and the profile loads, with no new sign-in.
- `core/routing/router.dart`: `showsAskCopilot`, and `askCopilotClearance` on the three pages.
- `core/design_system/components/aura_banner.dart`: with text above 1.3 times, the button goes under the message.
  Beside it, at twice the size, the message was taller than the phone.

App versions already installed keep working with the changed server, and this version works with the server as it is.

## Real phone checklist (needs a new app build and the server fix live)

1. Sign in on Android. Chats, sync and the profile's details load, and no notice shows.
2. If the phone is refused: the notice is fully below the status bar and the camera cut-out.
3. Press Try again: it reads "Checking…", then the notice stays or goes.
4. Open Profile and security in English and in Arabic. Sign out is whole, at the bottom, with nothing over it.
5. Scroll Inbox, Plan and Settings to the end: the last row clears the Ask Copilot button. (The button is gone since 2026-12-30.)
6. "Download my data" has the same typeface as the text around it.
7. After a refused phone passes, send a test alert from the Notifications page.
