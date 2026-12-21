# Plan: desktop app stays signed in between launches

Designs: "AURA desktop auto sign-in" page (English and Arabic), 2026-12-21. Read at main dd60054.

## Finding
Sign-in was already saved: the refresh token (rotated on every use, reuse revokes the family, retry
key persisted) and the profile live in `auraSecureStorage` (Windows credential store, macOS
Keychain, Linux Secret Service). The launch resume on the login page asked `local_auth` for
`biometricOnly: true` whenever a biometric was "enrolled". `local_auth_windows` throws
`UnsupportedError("Windows doesn't support the biometricOnly parameter.")` for that, the error was
caught silently, and every PC with Windows Hello landed on the sign-in page at each launch.

## User decisions (2026-12-21, do not re-ask)
1. Desktop apps (Windows, Linux, macOS) resume straight away with no prompt; phones keep the
   fingerprint/face check. The computer's own account lock is the gate.
2. "Keep me signed in on this computer" on the Windows/Linux sign-in page, ticked by default.
   Unticked: the session is kept in memory only and nothing is resumed at the next launch.
3. Only the refresh token is saved; a fresh 15-minute access token is fetched at launch.
4. Session length stays the server's rule: 30 days from last use, renewed on every refresh.
5. No "sign out of all devices" for now; Settings > Desktop devices signs devices out one by one.

## Built (client only: no backend, database or Railway change)
- `login_page.dart`: `biometricUnlockOffered` (phones only), `keepSignedInOffered` (Windows,
  Linux), "Signing you back in as {name}" view with "Use another account", the checkbox, and a
  banner for a saved session refused at launch.
- `auth_provider.dart`: on the desktop app a saved session is renewed in `signInCached`; refused
  -> tokens cleared, login page says why (plan, or `savedSessionRefusedProvider`); no answer ->
  opens on the saved profile. `keepSignedInProvider`, `cachedIdentity()`, and a
  `desktop_keep_signed_in = off` marker that stops a resume.
- `token_manager.dart`: `setKeepSignedIn(false)` keeps the refresh token (and retry key) out of the
  store; `lastRenewalEndedForPlan`.
- Strings in `app_en.arb` / `app_ar.arb`.
- Tests: `test/auth/desktop_stay_signed_in_test.dart`, one more in
  `test/auth/desktop_browser_sign_in_test.dart`. A test guards `CompanyName`/`ProductName` in
  `windows/runner/Runner.rc` and the installer AppId: the stored session is tied to them, so a
  rename would sign every user out at the next update (including the GitHub Releases auto-update).

## Host daemon
Unchanged: it has its own 30-day paired token.

## Manual check (Windows, with Windows Hello set up)
1. Sign in with "Keep me signed in" ticked, close AURA, reopen: "Signing you back in", then the IDE.
2. Settings > Desktop devices on another device: revoke this PC, reopen AURA here: sign-in page with
   "Your saved sign-in on this computer has ended…".
3. Sign in with the box unticked, close, reopen: sign-in page, no resume.
4. Reopen with the network off: opens on the saved profile with the offline banner.
5. Install a newer build over this one: still signed in.
6. Same checks in Arabic (right-to-left).
