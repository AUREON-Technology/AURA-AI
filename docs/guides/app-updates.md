# App updates

How AURA's installed apps update: the desktop app (Windows, Linux), the Android app and the host
daemon (`aura_hostd`). The web app is not here: it updates itself with every merge
(`web-app-main-channel.yml`). Plan and decisions: `docs/plans/auto-update-on-merge_plan.md`.
Designs: the "AURA auto-update on every merge" canvas.

**Built, not proven.** Written and tested locally on 2026-12-21 (client and daemon test suites,
actionlint on the workflows). Nothing below has run on GitHub Actions or on a real phone or PC
yet, and nothing updates until the owner setup at the end of this page is done.

## The release train

```
merge to main -> CI -> Railway deploys the backend -> Railway reports "success" to GitHub
  -> release-train.yml: builds the apps the merge changed -> GitHub prerelease build-<N>
  -> channel-preview release: signed manifests point at build-<N> -> preview installs update
release-promote.yml (owner, reviewed) -> channel-stable release -> stable installs update
                                       -> website installer (desktop-main-channel.yml)
```

- **Trigger.** `release-train.yml` runs on GitHub's `deployment_status` event, when Railway's
  production deploy of the commit at the head of `main` succeeds. App builds therefore never hold
  up Railway's "Wait for CI", and an app build never reaches people before the backend it was
  built against is live. Railway reports one success per service, so the train builds each commit
  once and skips a commit that is no longer `main`'s head. Manual run: Actions › Release Train ›
  Run workflow (builds every app).
- **What gets built.** Only the apps the merge changed since the last build: `aura_client/` → the
  desktop app and the Android app (desktop-only folders → desktop only), `aura_hostd/` → the daemon
  on its own and, bundled, the desktop app.
- **Build number.** One counter for every app: `1000 + the train's run number`. It is the Android
  `versionCode`, the desktop and daemon build, and what updates compare. `pubspec.yaml`'s version
  stays the marketing version, bumped by hand.
- **Where files go.** Each build is a GitHub prerelease `build-<N>` on this (public) repository
  with the installers, the APK, the daemon binaries and one signed manifest per app:
  `desktop-update.json`, `android-update.json`, `hostd-update.json`, each with a `.sig`
  (Ed25519, `scripts/desktop_update_manifest.py`). Two fixed prereleases, `channel-preview` and
  `channel-stable`, hold the manifests the apps read. Never delete them.
- **Pause.** Repository variable `AURA_AUTO_RELEASE=off` stops the train; delete it to resume.

## Promote and roll back

- **Promote:** Actions › Release Promote › build `N`. Behind the `release` environment (give it a
  required reviewer). Stable installs then update to build N, and the website's install page serves
  its Windows installer.
- **Roll back:** the same with an older `N` and *rollback* ticked. Installed newer builds offer to
  go back to N. Android cannot install an older `versionCode` over a newer one, so an Android
  rollback is a new build with the fix (revert and merge).

## How the apps update

- **Desktop (Windows).** Checks its channel at launch, downloads a newer build in the background
  (Settings › Updates › Download updates automatically), checks the manifest signature and the
  SHA-256, then the status bar says **Update ready · restart**. *Install and restart* installs now
  and reopens AURA with unsaved files restored; *When I quit* installs as AURA closes and leaves it
  closed. The daemon is bundled and replaced with the app; Settings › Updates shows its build and
  offers *Restart daemon* when an older one is still running.
- **Desktop (Linux).** The same check; the update opens the `.tar.gz` download in the browser.
- **Android.** Checks its channel, downloads and checks the APK, then shows **AURA x is ready** with
  *Install update*. Android's own installer asks to confirm; the first time, it asks the person to
  allow AURA to install apps. Android refuses an APK signed with a different key, so every build
  must use the same upload keystore (the train skips Android while the keystore secrets are missing).
  This uses `REQUEST_INSTALL_PACKAGES`, which Google Play does not allow for self-updates: remove
  it (and `AppUpdatePlugin.kt`) when the app ships through Play.
- **Daemon on its own** (a machine without the desktop app): `aura_hostd update [--channel
  stable|preview] [--check] [--rollback]`, plus a daily log line when a newer build exists. It keeps
  the previous binary as `aura_hostd.old`; `--rollback` swaps it back. See `aura_hostd/README.md`.
- **Channel.** Settings › Updates: *Stable* (default) or *Preview* (every merge). Kept per device.
- **Source builds** (`flutter run`, `dart run`) have no build number or feed and never update.

## Owner setup

Nothing publishes until these exist (repository Settings):

1. **Update signing key.** Generate once, offline:
   `python3 -c "import base64,os; print(base64.b64encode(os.urandom(32)).decode())"`.
   Store it as the secret `DESKTOP_UPDATE_SIGNING_KEY` in two environments: `release-train` (new;
   no reviewers, so preview publishes by itself) and `release` (give it a required reviewer).
   Put its public half (`DESKTOP_UPDATE_SIGNING_KEY=... python3 scripts/desktop_update_manifest.py
   public-key`) in the repository **variable** `DESKTOP_UPDATE_PUBLIC_KEY`. Every build bakes that
   key in. Without it a deploy's train is skipped with a notice, and a manual run fails.
2. **Android keystore** (for Android builds): the four secrets `AURA_RELEASE_STORE_FILE` (base64
   of the `.jks`), `AURA_RELEASE_STORE_PASSWORD`, `AURA_RELEASE_KEY_PASSWORD`,
   `AURA_RELEASE_KEY_ALIAS`. Keep a backup of the keystore: losing it means people must uninstall
   and reinstall to get updates.
3. **Windows code signing** (optional): `AURA_WINDOWS_SIGNING_CERT` (base64 `.pfx`) and
   `AURA_WINDOWS_SIGNING_PASSWORD`. Without them Windows shows an "unknown publisher" prompt.
4. **Website installer** (optional): `RAILWAY_WEB_TOKEN`, used when a promote redeploys the
   install page.
5. **First install.** Apps installed before the train (no build number) do not update themselves:
   install once from a `build-N` release or the install page, after which they follow their channel.

Costs: none beyond GitHub Actions minutes, which are free for standard runners on a public
repository. A code-signing certificate, if bought, has its own price.


## Minimum app build

Added 2026-12-21. The server can tell an installed app (Android, iOS, Windows, Linux, macOS) that it
is too old and must update before it is served. The owner sets the lowest build each platform may
use; nothing is blocked until a minimum is set.

**Built and tested locally (pytest, console lint/typecheck/build). Not live** until the change that
adds it is merged and deployed, and migration `0065` has run.

### What the app sends

Every request from an installed app may carry two headers:

| Header | Value |
| --- | --- |
| `X-AURA-Client-Platform` | `android`, `windows`, `linux`, `macos`, `ios` or `web` (case-insensitive) |
| `X-AURA-Client-Build` | the app's build number, a whole number from 1 to 2147483647 |

### Public policy endpoint

`GET /api/v3/client/update-policy` needs no sign-in and is answered with `Cache-Control: no-store`:

```json
{"platforms": {"android": {"min_build": 120}, "windows": {"min_build": null},
               "linux": {"min_build": null}, "macos": {"min_build": null}, "ios": {"min_build": 45}}}
```

`null` means no minimum. The web app is not listed: it always runs the build the server serves.

### 426 Upgrade Required

When both headers are present and valid, the platform has a minimum and the build is below it, the
gateway answers before any route runs (`aura_core/api/client_updates.py`, `ClientVersionMiddleware`):

```http
HTTP/1.1 426 Upgrade Required
Content-Type: application/json
Cache-Control: no-store

{"error": "client_update_required",
 "message": "this app (android build 119) is too old; update to build 120 or later",
 "retryable": false,
 "details": {"platform": "android", "build": 119, "min_build": 120},
 "platform": "android",
 "min_build": 120}
```

It is the gateway's usual error envelope (`error`, `message`, `retryable`, `details`), with
`platform` and `min_build` also at the top level. Never blocked:

- a request without both headers, or with a value that does not parse (unknown platform, not a whole
  number, 0 or less, too large);
- `web`;
- the policy endpoint itself, `/health/*`, `/metrics`, and the sign-in routes under `/api/v3/auth/`,
  so an old app can always read the policy and reach its update screen;
- WebSocket connections (the check looks at HTTP requests only);
- any request while the policy cannot be read (the check fails open and logs a warning).

### Where the figure comes from

1. The console: **Platform > App versions** (`/platform/app-versions`, Super Admin only). One box per
   platform; empty means no minimum. Save asks for the word `update` and lists the changes.
   Stored in `aura_client_min_builds` (migration `0065`), audited as `client.min_build`.
2. Otherwise `AURA_CLIENT_MIN_BUILD_<PLATFORM>` (e.g. `AURA_CLIENT_MIN_BUILD_ANDROID=120`) on the
   gateway. Unset or `0` means no minimum. The console's figure wins when both are set; clearing the
   console's box falls back to the variable.

Each gateway worker keeps the figures for 30 seconds, so a change reaches every worker within that
time (the worker that took the change applies it at once).

### Admin API

Super Admin only, like the plan limits routes:

- `GET /api/v3/admin/client/update-policy`
- `PUT /api/v3/admin/client/update-policy` with `{"platforms": {"android": 120, "ios": null}}`.
  Only the platforms named change; `null` (or `0`) removes the console's figure. An unknown platform
  (including `web`), a negative or too-large number, an empty object or any other field is a 422.

Both answer:

```json
{"cache_seconds": 30,
 "platforms": [{"platform": "android", "min_build": 120, "source": "console",
                "console_min_build": 120, "environment_min_build": null,
                "updated_at": "2026-12-21T09:00:00+00:00", "updated_by": "owner@example.com"}, ...]}
```

`source` is `console`, `environment` or `none`. Platforms always come in the order android, windows,
linux, macos, ios.
