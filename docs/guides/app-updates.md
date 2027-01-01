# App updates

How AURA's installed apps get new versions: the owner runs `deploy_app.ps1`, and every installed phone
(Android) and Windows app updates itself. The web app is not here: it updates with every merge
(`web-app-main-channel.yml`). Plan and decisions: `docs/plans/deploy-app-releases_plan.md`; the first
version of this system: `docs/plans/auto-update-on-merge_plan.md`.

**Built, not proven.** Written and tested locally on 2026-12-29 (the script on a practice repository
with stand-ins for the real builds; the apps with their test suites). No release has been published yet,
and nothing here has run on the owner's PC or updated a real phone or computer.

```
deploy_app.ps1 on the owner's PC
  pull origin main -> check the live server -> build phone + desktop -> check + sign
  -> GitHub release build-<N> -> channel-stable: signed manifests point at build-<N>
       -> installed apps find it within 4 hours, download it, install it
       -> website installer (desktop-main-channel.yml)
```

## Publishing a release

```powershell
.\deploy_app.ps1
```

1. **Checks the PC.** Tools, free disk space, GitHub sign-in, and that both keys match the last release.
2. **Pulls origin main** and moves the local `main` forward. It stops on uncommitted changes, on another
   branch, or on local commits that are not on GitHub.
3. **Checks the live server** (`/health/version`): it must already run main's newest server code, so an
   app never arrives before what it needs. `-SkipServerCheck` publishes anyway.
4. **Builds both apps** from that commit: one APK for every phone, and the Windows installer with
   `aura_hostd` inside. Both go out or neither does.
5. **Checks and signs** the files: freshness, size, the phone app's certificate, a SHA-256 for each, and
   an Ed25519 signature over each manifest (`scripts/desktop_update_manifest.py`).
6. **Publishes.** The files go up as a draft, the draft becomes release `build-<N>`, and only then do the
   manifests on `channel-stable` change. It reads the result back over the internet, as an app would, and
   asks the website for the same installer.

Until step 6 nobody receives anything. No file in the project changes: the version and build number are
given to the build.

| Option | What it does |
| --- | --- |
| `-PreflightOnly` | Lists everything that is missing on this PC and changes nothing |
| `-NoRelease` | Builds and checks both apps, publishes nothing |
| `-Only phone` / `-Only desktop` | Publishes one app; the other keeps its version |
| `-Version 3.1.0`, `-Notes "..."` | Your own version or one-line notes (by default: the next one, and the titles of the merged pull requests) |
| `-Rollback 2003` | Puts the desktop app back to build 2003 |
| `Get-Help .\scripts\deploy_app.ps1 -Detailed` | Every option |

- **Build number.** One counter for both apps: the highest published `build-<N>` plus one, starting at 2000. It
  is the Android `versionCode` and what updates compare.
- **Version.** `pubspec.yaml`'s version when it is higher than the last release, otherwise the last
  release's plus one (3.0.2, then 3.0.3).
- **Releases.** `build-<N>` holds the files of one release. `channel-stable` holds the signed manifests the
  apps read, and the newest files under fixed names for first installs: `aura-android.apk` and
  `aura-desktop-setup.exe`. Never delete `channel-stable`.
- **The website's Android link.** `https://aura.aureon-ai.tech/android` sends a visitor to `channel-stable`'s
  `aura-android.apk`, so every phone release reaches it with no change to the site. The web app (under the
  sign-in card, and Settings › Help) and the policies page (`/us`) link to it. With no file there, the visitor
  lands on `/us` with a note instead of GitHub's error page (`aura_web/nginx/default.conf.template`).
  *Release Promote* moves only the manifests, not the fixed-name files: after it, this link still gives the
  last `deploy_app` release.

## Rolling back

- **Desktop:** `.\deploy_app.ps1 -Rollback N`. Installed newer builds go back to N the way they update.
- **Phone:** Android never installs an older build over a newer one. Revert the change, merge, and publish
  a new release.

## How the apps update

They look at launch, every 4 hours, and on coming back to an app that was away longer than that. A failed
check is tried again within 30 minutes. The manifest's signature and the file's SHA-256 are checked before
anything installs. Settings › Updates has one switch, **Update automatically** (on by default, kept on each
device). Off, AURA only says that a version is available.

- **Android 12 and later.** Downloads on Wi-Fi or another unmetered connection. Installs once AURA has been
  out of sight for 15 minutes or a little more, if nothing was unfinished when the person left: a reply
  being written, a voice call, unsent text or pictures, a file being read, an action waiting for them.
  Coming back calls it off until the next time. This needs *Allow from this source*, which AURA asks for
  once, after sign-in (**Let AURA update itself**). When Android refuses a quiet install, AURA offers that
  build with **Install update** at the next opening.
- **Android 11 and earlier.** Downloads the same way. Android has the person confirm every install.
- **Windows.** Downloads while AURA is open and installs, with no window, when it closes. The daemon is
  stopped and replaced with it. It does not install on close while this computer can be controlled from a
  phone or the web, while the agent is running commands, or when the daemon does not say: replacing it
  would end those. The status bar shows **Update ready · restart** meanwhile: *Install and restart*
  installs now and brings unsaved files back; *When I quit* installs on close even then.
- **Linux.** Not part of `deploy_app` releases (Windows cannot build it).
- **iPhone.** Not published. Apple updates apps only through the App Store or TestFlight.
- **Daemon on its own** (a machine without the desktop app): `aura_hostd update`; see `aura_hostd/README.md`.
  `deploy_app` does not publish the standalone daemon; the manual Release Train does.
- **Source builds** (`flutter run`, `dart run`) have no build number or feed and never update.

The Android part uses `REQUEST_INSTALL_PACKAGES` and `UPDATE_PACKAGES_WITHOUT_USER_ACTION`, which Google Play
does not allow for self-updates. When the app ships through Play, remove both with `AppUpdatePlugin.kt`,
`UpdateInstallJob.kt` and their manifest entries.

## Owner setup, once

On the Windows PC that publishes, in the project folder:

1. `.\deploy_app.ps1 -PreflightOnly` names each missing tool and the command that installs it.
2. `.\deploy_app.ps1 -Setup` creates two keys in `%USERPROFILE%\.aura-release`, outside the project: the phone
   app's signing key (`aura-upload.jks`) and the update signing key (`update-signing-key.txt`). It asks for a
   password and never replaces keys that exist. To use an existing keystore:
   `-Setup -Keystore path\to\file.jks -KeyAlias name`.
3. **Back up that folder and the password.** Without them every person has to uninstall and reinstall. Never
   put them in the project, on GitHub or in a chat.
4. Add the two fingerprints that `-Setup` prints to the Android app `com.auraai.aura_client` in the Firebase
   console (Project settings). Without them Google sign-in fails in the published phone app.
5. `.\deploy_app.ps1`, for the first release.
6. **Install once by hand on each device** from the `channel-stable` release: earlier copies have no build
   number and do not update themselves. A phone copy signed with another key has to be uninstalled first.

Optional: the repository secret `RAILWAY_WEB_TOKEN` lets the website serve the new installer. A Windows
code-signing certificate would remove the "unknown publisher" prompt on first installs; the script does not
sign with one yet.

## The two manual workflows

Nothing publishes by itself: these run only when started from the Actions page, and need GitHub copies of the
**same** keys as `deploy_app` (an app refuses a manifest signed with another).

- **Release Train** builds on GitHub's machines, adds Linux and the standalone daemon, and publishes to the
  `channel-preview` release, which no phone or desktop app reads. Its keys: the environment `release-train`
  with the secret `DESKTOP_UPDATE_SIGNING_KEY`, the repository variable `DESKTOP_UPDATE_PUBLIC_KEY`, and for
  Android the four `AURA_RELEASE_*` secrets. Without the public key a run ends with a notice.
- **Release Promote** puts one of those builds on `channel-stable`, or rolls it back, behind the reviewed
  `release` environment.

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
