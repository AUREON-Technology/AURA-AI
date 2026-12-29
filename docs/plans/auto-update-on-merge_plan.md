# Plan: auto-update AURA's apps on every merge to main

Status: built on branch `claude/auto-update-releases` (2026-12-21), not merged, not proven.
Guide: `docs/guides/app-updates.md`. Designs: canvas "AURA auto-update on every merge".

> **Superseded in part on 2026-12-29** by `deploy-app-releases_plan.md`: updates come from the releases the owner
> publishes with `deploy_app.ps1`, not from every merge, and the apps no longer offer the Preview channel.

## User decisions (do not re-ask)

- 2026-12-21: every push/merge to main triggers updates for the mobile app, the desktop app and the
  host daemon build.
- 2026-12-21: "Apply the updates using the GitHub releases for now": GitHub Releases is the update
  channel for every app; Google Play / App Store come later.
- 2026-12-21 (picks accepted with the plan): a Preview channel gets every merge, Stable gets a build
  when the owner promotes it; builds start after Railway's production deploy succeeds; desktop
  downloads in the background and installs on restart or quit; the daemon updates with the desktop
  app and a standalone daemon updates itself from a signed feed; the server can require a minimum
  build per platform, set in the console; iPhone waits for an Apple developer account.

## What was built

- **CI:** `release-train.yml` (deployment_status trigger, per-app change detection, build number
  `1000 + run_number`, Windows/Linux desktop, daemon for Windows/Linux/macOS, signed APK, prerelease
  `build-N`, `channel-preview` manifests), `release-promote.yml` (reviewed `release` environment,
  `channel-stable`, rollback, website installer), `desktop-main-channel.yml` no longer runs on push
  (it held Railway's Wait for CI) and can serve a promoted build, `desktop-package.yml` bakes the
  public key. `scripts/desktop_update_manifest.py` gains `train` and `promote` (schema 2).
- **Backend + console:** `GET /api/v3/client/update-policy`, 426 `client_update_required` for
  outdated builds, migration `0065`, console Platform › App versions.
- **Daemon:** version/build in the hello frame and `/status`, `aura_hostd version`,
  `aura_hostd update` with signature + SHA-256 checks and `.old` rollback.
- **Client:** channels (Settings › Updates, IDE Settings › Updates), schema-2 manifests compared by
  build, background download, "When I quit" (`/NORELAUNCH=1`, aura.iss), daemon build row, Android
  APK updater (`AppUpdatePlugin.kt`, `REQUEST_INSTALL_PACKAGES`, FileProvider), Update required
  screen, phone update sheet, build headers on every API call; EN + AR strings.

## Rollout order

1. Merge (owner). Railway runs migration 0065.
2. Owner setup in the guide (signing key in two environments + public key variable; Android
   keystore; optional Windows certificate).
3. The next merge that touches an app builds `build-N` and fills `channel-preview`. Install that
   build once on each device (earlier installs have no build number).
4. Promote a build to stable when it has been tried.

## Not done / out of scope

- Google Play and App Store tracks, iPhone builds.
- Release notes in the update sheet (the manifest has none yet; "What changed" opens the releases page).
- Download on Wi-Fi only (no connectivity package in the app; the switch is "Download updates
  automatically").
- Automatic revert of a standalone daemon that fails after an update (manual `--rollback`).
- Nothing here has run on Actions, Windows, macOS, Android or a real phone.
