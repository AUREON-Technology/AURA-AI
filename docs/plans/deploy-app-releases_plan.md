# Plan: deploy_app publishes both apps, and installed apps update themselves

Status: built on branch `claude/deploy-app-updates` (2026-12-29), draft PR, not proven on a real phone or PC.
Guide: `docs/guides/app-updates.md`. Follows `auto-update-on-merge_plan.md`, whose apps and signed manifests it
keeps and whose trigger and channels it replaces.

## User decisions (do not re-ask)

- 2026-12-29: the phone and desktop apps update themselves in the background for each release the owner
  publishes. This replaces "every merge triggers an update" (2026-12-21).
- 2026-12-29: `deploy_app` fetches and pulls origin main and publishes both releases. Bussma's `build_apk`
  script is the reference for how it works.
- 2026-12-29 ("Build with your picks"): the apps are built on the owner's PC, so the keys never leave it; only
  published releases reach people, so the automatic build after every merge and the Preview choice in the apps
  go; one release holds both apps, all or nothing, with one version; phones download by themselves only on
  Wi-Fi.
- 2026-12-21, still standing: GitHub Releases is the channel for now; Google Play and the App Store come later.

## What was built

- **Script:** `deploy_app.ps1` (root), `scripts/deploy_app.ps1` (options), `scripts/deploy_app_lib.ps1`
  (everything else), `scripts/tests/deploy_app.tests.ps1`, and `deploy-app-ci.yml`, which runs those tests in
  Windows PowerShell 5.1.
- **Workflows:** `release-train.yml` is manual only and shares the script's build numbers. It cannot leave a
  failed run on the live commit any more, which once made Railway skip restarts for changed settings.
- **Apps:** one switch, *Update automatically*, in place of the channel and download choices (same stored key,
  so a person who had turned downloads off stays off); checks every 4 hours; a finished download is reused
  after a restart; a withdrawn one is dropped.
- **Android:** `UpdateInstallJob.kt` installs without a prompt on Android 12 and later, 15 minutes or more after
  the person leaves; the one-time permission sheet; downloads only on an unmetered connection. The APK now
  goes to the cache folder the installer reads; before, it went to another one and would have been refused.
- **Windows:** installs on close with no window; the installer stops the installed daemon; `/status` gained
  `running_commands` so that an update never ends the agent's work.

## Rollout order

1. Merge. This publishes nothing.
2. Owner setup in the guide: tools, `-Setup`, backup, Firebase fingerprints.
3. First release, then one install by hand on each device.
4. A second release proves the update.

## Manual test checklist

1. `.\deploy_app.ps1 -PreflightOnly`: names what is missing, or says the PC is ready. Nothing changes.
2. `.\deploy_app.ps1 -NoRelease`: both apps build; GitHub shows no new release.
3. `.\deploy_app.ps1`: the release `build-2000` has the APK, the installer and signed manifests, and the script
   ends with "Published".
4. Phone: install `aura-android.apk`, sign in with Google. *Let AURA update itself* shows once. Open the setting,
   allow, come back. Settings › Updates says "Up to date · checked just now".
5. Windows: install `aura-desktop-setup.exe`. Settings › Updates shows the version and one switch.
6. Publish a second release. On Wi-Fi, open AURA on the phone, wait for "is ready. It installs after you leave
   AURA", leave it for half an hour, open it: the new version, and the same chats.
7. The same with text typed but not sent, or on mobile data: it does not install, or does not download.
8. Windows: wait for **Update ready · restart**, close AURA, open it a minute later: the new version.
9. The same with remote control on: closing does not install; **Update ready · restart** still does.
10. Settings › Updates and the permission sheet in Arabic: right to left, nothing cut off.
11. Turn *Update automatically* off and publish: AURA only says that a version is available.
12. `.\deploy_app.ps1 -Rollback N`: the desktop app goes back.

## Not done / out of scope

- iPhone, Linux and macOS releases from the script; Google Play and the App Store.
- Signing the Windows installer with a certificate (none has been bought).
- Not run: the Android and Windows builds on the owner's PC, a real silent install on any phone, a real
  update of an installed Windows copy.
