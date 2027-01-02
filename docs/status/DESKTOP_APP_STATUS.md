# Desktop app status

**As of 2026-10-28 (evening), `main` at `2337577`.** Covers the Flutter client `aura_client/` on
Windows, Linux and macOS, plus `aura_hostd/` (the local daemon that lets the Engineer agent work
on the user's real files and terminal, ADR-011). Evidence scale and refresh steps:
[README.md](README.md). **Last updated 2027-01-02** (any file type in chat, the Library and builds, see MOBILE_APP_STATUS.md; Changed files and clearer steps in a cloud session; committing your own changes from a chat; faults of the desktop test; file access that starts with AURA; updates that install themselves; maths formulas; a new chat on every start).

**Re-read against commit:** `b2e14c4` (2026-11-08) for every row dated 2026-11-07 or later (their live checks came first; the re-read confirmed that tree holds what they describe); older rows carry the commit they were checked at. Refresh this line whenever a row is re-verified (audit FSA-120).

## Summary

**Update 2026-12-31, Changed files and clearer steps in a cloud session (branch `claude/changed-files-saved`, draft PR; plan [`cloud-edits-and-changed-files_plan.md`](../plans/cloud-edits-and-changed-files_plan.md), draft 2; BUILT, TESTED locally on Linux, not run on Windows).** The same screens as on the phone, see [`MOBILE_APP_STATUS.md`](MOBILE_APP_STATUS.md). `aura_hostd` is unchanged.

**Update 2026-12-30, committing your own changes from a chat (branch `claude/commit-from-chat-app`, draft PR; plan [`commit-from-chat_plan.md`](../plans/commit-from-chat_plan.md), second draft; [ADR-092](../architecture/092-commit-from-the-persons-folder.md); BUILT, TESTED locally on Linux, not run on Windows).** One card shows the files, the message (which can be reworded), the branch and the repository, with "Commit and push", "Commit only" and "Not now". `aura_hostd` reads the folder and commits by itself (`folder_changes`, `commit_changes`) with one consent, checked again after it. The app answers that question when it is, in every part, the commit just approved on the card. A chat's copy that is still being made is waited for, and one that stopped halfway is made again. A computer that did not answer gets a card with "Try again" and "Open file access". Tests: `aura_hostd/test/folder_commit_test.dart`, `aura_client/test/folder_commit_card_test.dart`.

**Update 2026-12-30, search in files and tidying, second draft (branch `claude/desktop-search-and-tidy`, draft PR; plan [`desktop-app-fixes_plan.md`](../plans/desktop-app-fixes_plan.md); BUILT, TESTED locally on Linux, not run on Windows).** Ctrl+Shift+F searches the open folder (`GET /search`). A folder inside a shared one opens without a question, with that folder's trust. `aura_hostd` removes a chat's copy of a project once it has not been used for a day and holds nothing of its own. With an older daemon, search says to restart it and Open Folder asks as before.

**Update 2026-12-30, faults of the desktop test, first draft (branch `claude/desktop-app-fixes`, draft PR; plan [`desktop-app-fixes_plan.md`](../plans/desktop-app-fixes_plan.md); BUILT, TESTED locally on Linux, not run on Windows).** Pages show an error at once instead of after 38 seconds, and a refusal is not asked again. "Back to IDE" is on every full page. Approvals, the bell and the Agent panel say what an action does instead of the tool's name; runs are named by when they ran. A channel with no release yet is no longer an alert. "Open the web app" opens the page it names. A part that fails to draw says so in words.

**Update 2026-12-30, the computer finds files itself (branch `claude/folder-first-app`, draft PR; plan `docs/plans/folder-first-sessions_plan.md`, second draft; BUILT, TESTED locally on Linux, not run on Windows).** `aura_hostd` answers a read-only `search` call: the files of a shared folder, or the lines that hold a text. It runs no program, follows no link, never leaves the folder, shows no line of a file of passwords or keys, and stops once remote control is off. A server that does not know it works as before, and so does an older daemon with a newer server.

**Update 2026-12-30, file access that starts with AURA (branch `claude/computer-one-status`, draft PR; BUILT, TESTED locally with a stand-in daemon, not run on Windows; `aura_hostd` unchanged).** People now see the host daemon as "File access". The first Start asks once whether it starts when AURA opens; Stop keeps it off until Start. Settings > Remote Control and the pairing dialog list the three things a phone needs. How it last ended is kept and shown, and a saved path to another copy of the daemon can be swapped for the one that came with the app. Plan: [`computer-sessions_plan.md`](../plans/computer-sessions_plan.md).

**Update 2026-12-29, updates that install themselves (branch `claude/deploy-app-updates`, draft PR; BUILT, TESTED locally, not run on Windows).** New versions come from the releases the owner publishes with `deploy_app.ps1`. A downloaded update installs, with no window, when AURA closes, unless this computer can be controlled from a phone or the agent is running commands. One switch in Settings › Updates, *Update automatically*. The daemon's `/status` gained `running_commands`. Plan: [`deploy-app-releases_plan.md`](../plans/deploy-app-releases_plan.md).

**Update 2026-12-24, maths formulas (branch `claude/maths-formulas`, draft PR; BUILT, TESTED locally, not run on a desktop).** Answers in the chat panel and agent task results draw LaTeX as maths, and the note under a picked model's answer names that model. Plan: [`maths-formulas_plan.md`](../plans/maths-formulas_plan.md).

**Update 2026-12-24, a new chat on every start (branch `claude/new-chat-on-open`, draft PR; BUILT, TESTED locally, not run on a desktop).** The IDE's chat panel starts on a new chat instead of the fixed "Default Workspace"; history holds the earlier ones. A new chat nobody used is opened again next time, so a linked phone lists no empty sessions, and "Install and restart" comes back to the open chat. A linked phone reaches the chat that is open on the computer, as before. Plan: [`new-chat-on-open_plan.md`](../plans/new-chat-on-open_plan.md).

**Update 2026-12-20, context meter (branch `context-meter-daily-limits`, draft PR; BUILT, TESTED locally, not CI-run).** The chat's top bar shows the context meter beside the settings button; the same sheet and 80% warning as the phone. See [MOBILE_APP_STATUS.md](MOBILE_APP_STATUS.md).

**Update 2026-12-16 (chat design polish, branch `claude/chat-design-polish`, draft PR; not run on a desktop).** The desktop chat gets the same polish as the phone (see MOBILE_APP_STATUS.md): one button on the right of the box, the model and repository under the title in a started chat (in place of the live router status line), compact steps, the Latest button, changed lines inside file steps and the Files changed card. The IDE's Agent panel shares the box, so it gets the one button too.

**Update 2026-12-16 (chat box and step messages, branch `claude/chat-box-steps`, draft PR; not run on a desktop).** The desktop chat gets the same box and step messages as the phone (see MOBILE_APP_STATUS.md). The IDE's Agent panel has no chat header, so its settings row (Sources & tools, Model, Repository) stays above the box after the chat starts.

**Update 2026-12-14, automatic agent routing (branch `claude/auto-agent-routing`; plan [`auto-agent-routing_plan.md`](../plans/auto-agent-routing_plan.md), [ADR-079](../architecture/079-automatic-agent-routing.md)).** The chat's wide header no longer has a persona picker; chat messages go as `agent: "auto"` and replies name who answered and who helped. The Agent panel and Build screens still pin the Engineer.

**Update 2026-12-13 (simpler IDE layout, branch `claude/simpler-ide-layout`, draft PR; tests
written but not run when this was written):** the rail is Explorer, Source Control and Agent (the
five greyed items are gone); one Agent panel with Chats, Tasks (the daemon's task branches included)
and Approvals; the bell moved to the title bar as the inbox; Settings lists only its live
categories, with Connections under Account; menus list only what runs. Plan and manual checklist:
[`docs/plans/simpler-ide-layout_plan.md`](../plans/simpler-ide-layout_plan.md).

**Update 2026-12-13 (launch-gap fixes, branch `claude/ide-launch-gaps`; written for the docs PR
that merges after it; evidence is in that PR, nothing re-run for this note, not run on Windows or
seen live).** IDE-6 a monospace font family instead of `'Courier'`; IDE-7 the chat draft is kept per
conversation; IDE-8 the bottom panel is clamped to keep a 120 px editor; IDE-4 Ctrl/Cmd+P completes
by keyboard; IDE-3 the IDE chat shows the full Engineer approval card; IDE-15 distinct Remote
Control errors and an Unlink confirmation. **Still open:** the required Assurance suite
`desktop-journeys` has never run; macOS and Linux packages, IDE-5 (explorer keyboard tree) and
IDE-12 (terminal screen-reader output) are out of scope.

**Update 2026-11-08 (`main` at `772f9ef`):** production-readiness assessment in
[`docs/reports/desktop-ide-production-readiness-2026-11-08.md`](../reports/desktop-ide-production-readiness-2026-11-08.md).
Verdict: not production-ready. Runners are assigned again (Repo Hygiene and Admin CI ran on
11-06/07), but Client CI and Host Daemon CI have had no trigger since 2026-10-31, so no desktop
suite has run in CI since `dc87beb`. Run locally on Linux with the CI pins:
- client: analyze clean, 549 passed, 4 skipped (at `6bc04b6`, with the new shell test; 563
  passed, 3 skipped after the scrim fix);
- hostd: analyze clean, 258 passed (at `6bc04b6`), and the suite exits in 16 s (the PTY hang
  no longer reproduces);
- PR #185's fixes are on `main`.

A new test pumps the real IDE shell, so it renders at all three breakpoints in LTR and RTL. It
found one low-severity defect, since fixed: the floating-panel scrim covered the activity bar, so
reaching another destination took two clicks. Client suite after the fix: 563 passed, 3 skipped.
The assessment also
flagged the per-process `HostAgentRegistry` under the default 4 workers as a functional blocker
for the Engineer agent, not only a security remainder. A cross-worker relay over Redis now
addresses it (ADR-011 amendment, 2026-11-08). It is built and tested against a real Redis,
not seen live.

There is a lot of desktop code, and none of it is proven end to end. GAP-026 is
`built_not_proven`, and there is no desktop or hostd end-to-end report in `docs/reports/`.

On 2026-10-28, desktop code ran in CI for the first time since 2026-09-11:
- **Linux:** the client analyzes clean, passes 381 tests and builds a release bundle.
- **Windows:** red.
- **hostd on Linux:** passes 220 tests, then hangs.

Since then #185 merged fixes for all three red jobs (Windows 8.3-path canonicalization
`bbc028a`; hostd drive-root denylist and Windows failures `130b58f`; POSIX PTY reader isolate
stopped on dispose `4b1968e`; `rpc_client` connect wait `e512b4e`). **None of them has run in CI**:
Actions stopped assigning runners around 19:50 UTC (CB-44), so the CI rows below still describe
`dc87beb`.

Open PRs #78 (Linux/Windows loopback login) and #88 (D8 per-task worktrees) were closed as
superseded: `main` already carries both, reworked (Unit 7 `desktop_oauth_client_io.dart`; D8/D9
`isolated_task_registry.dart` with the Agent Review panel, which keeps the worktree on disk as the
durable record instead of #88's backend `HostTaskStore` + `reopen_task` RPC).

The live backend's database was migrated to `0016` on 2026-10-30 (CB-43 resolved; see the Backend
file), so the schema no longer blocks desktop sign-in. No real sign-in has been probed since.

Nothing is packaged, signed or released for any desktop platform, and macOS is not built in CI at
all.

ADR-032 (2026-10-31; built and tested locally, not deployed or CI-run) applies to the desktop app
too, because the code is shared. On its next sync after upgrading, the app fetches the account
data key, moves local data off the per-device key, and then shares that key with the user's other
devices. This fixes the multi-device key-loss wipe. It also means the server can read the synced
personal-OS fields, which are no longer zero-knowledge. Production needs migration `0019` before
any of this works.

**Update 2026-11-22 (web app, PR #288):** the install page's service (`AURA-Web`) now also serves the
web app at `/app/`, and `/` redirects there; the installer stays at `/desktop-ide/install` (with a
new "Open the web app" link). `desktop-main-channel.yml`'s deploy job now also builds the web app
(`scripts/build-web-app.sh`) and shares the concurrency group `web-service-deploy` with the new web
workflow, because `railway up` replaces the whole image and each deploy would otherwise erase the
other's half. BUILT and parsed by actionlint locally; **no run has executed** (CB-44), so the
handover (the web workflow restoring the live installer, checked against its SHA-256) is unproven.

**Update 2026-12-05 (IDE redesign, phase 1 of 6; branch `Anas/aura-ide-phase1`, not merged):**
BUILT, not proven. Nothing in this update describes `main`. Spec:
[`2026-12-04-aura-desktop-ide-redesign-design.md`](../superpowers/specs/2026-12-04-aura-desktop-ide-redesign-design.md);
client and docs only (no `aura_hostd` or `aura_backend` change).

In the branch: the grey and blue "Engineer" theme for the desktop app; an IDE title bar with menus
(it replaces the system title bar on Windows only, with the new `window_manager` 0.5.2 package;
Linux keeps the system bar); a new rail, status bar and bottom panel with unbuilt features greyed;
a Settings tab with an Account category; Agent tasks inside Source Control; and the design screens
in `docs/design/aura-ide/` (19 of 20).

Checked locally on Windows at `1bff1853` with Flutter 3.44.6, not CI:

- `flutter analyze`: no issues.
- `flutter test --concurrency=4`: 1991 passed, 5 skipped, 0 failed (before the phase, at
  `8a79e26a`: 1761 passed, 5 skipped).
- RTL layout, hardcoded text, localization and icon tooltip tests: 33 passed.
- `flutter build windows --release` and `flutter build web`: both succeeded (build only; neither
  output was opened).

Not verified, so the evidence the spec asks of this phase (section 10) is not met. A review of the
whole branch had also not run when this was written.

- The app was not run. The only real-window check was a probe of the window-closing and
  title-bar-hiding code on its own (at `4f610a70`, before the IDE title bar existed).
- No screenshots were compared with the design (light and dark, English and Arabic, wide and
  compact).
- Not tried by hand: closing right after typing and reopening; dragging, maximising, restoring,
  snapping and resizing the window; the new window buttons; menu keyboard use; screen readers;
  real fonts.
- Linux was not built or run (no Linux machine). macOS was not built.
- No CI run.

Known gaps noted while building (not fixed):

- Confirming "share this folder" closes with the page's context (`desktop/workspace/open_folder.dart`,
  with a copy in the workspace manager page). It was reported during the phase's build that under
  the IDE's router this closes the wrong page and never grants the folder. It predates the phase and
  was not reproduced for this update.
- Find and Toggle Line Comment are greyed in the menus although Ctrl+F and Ctrl+/ work.
- The rail badge and "Problems (n)" can show the previous folder's count, and the Problems tab says
  "No problems" after a killed or crashed check.
- Spec section 6 draws a branch picker, a tab settings popover, an AURA account menu and a "Spaces"
  readout; phase 1 does not have them.

## Capabilities

| Area | Status | Evidence |
| --- | --- | --- |
| Linux client build | TESTED (build only) | Client CI 40719101490: `build-linux` produced `build/linux/x64/release/bundle/aura_client`; not packaged |
| Windows client build | TESTED (CI, gating) | Green on 2026-11-08: tests and the release bundle on #213 (Client CI run 177), #214 and #215. `continue-on-error` removed (M8), so a red Windows job now fails the run. It blocks a merge only once branch protection requires it (N1, owner). |
| macOS build | BUILT, unverified | No CI job. `macos/Runner/Release.entitlements` turns on the app sandbox without `com.apple.security.network.client`, so a sandboxed build likely cannot reach the backend (code-read). |
| Desktop login (Windows/Linux) | BUILT; unit-TESTED | Loopback PKCE (`core/auth/desktop_oauth_client_io.dart`) plus `POST /api/v3/auth/desktop/login`. Since 2026-11-16 (F-09, owner decision; TESTED locally) only Developer and above may sign in, and a non-operator's existing desktop session ends at its next refresh (ADR-011 amendment). One recorded live run failed with `client_secret is missing` (ADR-011); `34f0fc4` changed that since, but it is unproven end to end. macOS uses `google_sign_in`. |
| Sign-out wipe and revoke | TESTED | `5153394` (F-05), `test/sign_out_wipe_test.dart`. Desktop-only `Desktop*` tables are not wiped. |
| Desktop IDE (explorer, editor, git, debug, diagnostics, palette) | BUILT | Enabled on Windows only (`core/platform/aura_platform.dart:14`). Widget tests run on Linux CI. Phase-0 audit rows are code-read only. Since 2026-11-08, `test/desktop/desktop_shell_smoke_test.dart` renders the whole shell (forced Windows, 3 sizes, LTR/RTL); passes locally, not CI-run. Client modules `agent`, `control_center`, `debug`, `git`, `host`, `output`, `terminal` have no tests. 2026-11-17 (Arabic plan stage 2, unmerged): every IDE string is localized (Egyptian Arabic), and the terminal, editor, output, debug console and diffs stay left-to-right under an Arabic UI; tested headless only. |
| Engineer agent panel / host panel / pairing approval | BUILT | `lib/desktop/agent/agent_panel.dart`, `lib/desktop/host/host_panel.dart`, `host_daemon_page.dart:147` |
| hostd: pairing, RPC, approval queue, consent tiers, DAP debug | TESTED (Linux) | Host Daemon CI 40719101516, Linux: 220 passed |
| hostd: containment / command policy | TESTED on Linux; failing on Windows | `627a03d` (F-01 daemon half). On Windows, "rejects the filesystem root" fails because the denylist names only `C:\` and the runner's root is `D:\` (`containment.dart:27-44`). |
| hostd: git and per-task worktrees (D8) | TESTED on Linux (CI, `dc87beb`); TESTED locally on Windows 2026-11-19 | The Windows failures noted at `dc87beb` (8.3 paths, errno 32 in the fetch-timeout test) are fixed on `main` (#185) but not CI-run. Locally on Windows 2026-11-19: `dart test` 535 passed, 1 failed (`error_codes_test`, which matches `\n` against a CRLF checkout, unrelated to git). |
| Git panel: fetch, pull, push, Publish branch | BUILT; TESTED locally, uncommitted | 2026-11-19, from `docs/module-readiness/git-module/push-pull-fetch/2026-11-19/`: fetch uses `--all` (it failed in a repo with two remotes); remote operations run for up to 300 s, in English, with URL credentials masked; a refused sign-in is `auth_failed`; a new "Publish branch" action sets an upstream; panel messages no longer get wiped by the refresh that follows. Tests: hostd git service 48, route tests 6, client notifier 15 and panel 5; client suite 1319 passed, 5 skipped. **Not run on a real Windows desktop against a real remote** (checklist `07-windows-real-machine-checklist.md`), so Git Credential Manager behaviour and localized git are unverified. Not CI-run. |
| hostd: PTY (ConPTY, POSIX) | BUILT | The POSIX reader-isolate hang is fixed on `main` (`4b1968e`): the Linux suite exits in 20 s locally (2026-11-08). Not CI-run; ConPTY unverified. |
| hostd: supervisor / restart-on-crash | BUILT; TESTED locally (M8.8, part) | `core/hostd/hostd_supervisor_io.dart` restarts a crashed daemon with exponential backoff (1 s up to 30 s), never after exit 0 (deliberate shutdown), gives up on exit 64 or after 5 crashes in a row, and the IDE host panel shows "restarting" or "stopped after repeated crashes". `test/core/hostd/hostd_supervisor_io_test.dart` includes a real process killed with SIGKILL and restarted (POSIX). Hot exit (the rest of M8.8) is in its own row below. |
| Editor hot exit / unsaved-buffer recovery | BUILT; TESTED locally (M8.8) | A dirty buffer is backed up about 1 s after the last edit to the local `DesktopUnsavedBuffers` table (schema 14), encrypted with `EncryptionService`, and never stored in the clear. It is dropped on save or discard, and restored dirty when the workspace reopens. The editor says so, and warns when the file changed on disk since. Wiped at sign-out. `test/desktop/hot_exit_test.dart` covers the kill-app case. Not run on a real Windows desktop. |
| Packaging / installer / signing / updater | BUILT, not yet run in CI (M8.10, part) | `.github/workflows/desktop-package.yml` builds a per-user Inno Setup installer for Windows (`aura_client/windows/installer/aura.iss`) and a Linux tar.gz. Each has `aura_hostd` compiled and bundled next to the app, and a `.sha256` file. Signing runs only if the `AURA_WINDOWS_SIGNING_CERT` and `AURA_WINDOWS_SIGNING_PASSWORD` secrets exist; there is no certificate yet, so builds are unsigned. The app now finds its bundled daemon by default (`core/hostd/hostd_bundled_path_io.dart`), and a path saved in Settings still wins. The Linux job's steps ran locally; the Windows job has only run in CI. Updates: a `desktop-v*` tag publishes a GitHub Release with a `desktop-update.json` manifest. The IDE offers newer versions, downloads them checksum-verified, and reinstalls silently; rollback is a manual dispatch (`docs/guides/desktop-releases.md`). The update logic is unit-tested; the publish and rollback jobs have not run yet (no tag), and no installed copy has updated itself. Still open: AppImage/deb. |
| Desktop IDE on Linux (WP7, D-08b) | BUILT; TESTED locally, not CI-run | `isDesktopIde` covers Linux; the IDE shell smoke test runs with Windows and with Linux forced; the terminal emulator mode, `cd` quoting and Reveal follow the platform. macOS, web and mobile show "not available yet" instead of a blank `/ide`. No real Ubuntu desktop has run it. |
| Remote control from phone and web (WP8, D-10) | BUILT; TESTED locally, not CI-run | Off until switched on at the computer (`POST /remote_control`, the daemon page or the Host panel). Remote turns are held for approval on the phone, and the daemon runs only confirmed writes and commands. The phone and web chat get a folder picker from `/api/v3/host/folders`. ADR-011 amendment 2026-11-17. Never exercised between a real phone and a real computer. |
| Desktop Engineer end to end | OPEN | GAP-026; M9 needs a committed real-machine report |

## Build, release and verification

- **Client CI** (`client-ci.yml`, Flutter 3.44.6): all four jobs were green on 2026-11-08
  (#213, #214, #215), Windows and Android included. `build-windows` now gates the run.
- **Host Daemon CI** (`hostd-ci.yml`): no green run since 2026-09-11. Pinned to Dart 3.12.2 on
  2026-10-30 (was 3.11.4), the SDK Flutter 3.44.6 ships, so daemon and client share a toolchain.
  Locally on 3.12.2: `dart analyze --fatal-infos` clean; `dart test` 231 passed, 1 failed (the
  debugpy case, because debugpy was not installed locally; CI installs it). Not CI-run (CB-44).
  - Linux: tests pass, then the PTY isolate hangs until the 15-minute timeout.
  - Windows (`continue-on-error`): 212 passed, 5 failed.
- **Releases:** none for desktop. `release-apk.yml` is Android only.
- **Repository hygiene:** untracked on 2026-10-30 (F-37/F-29, CB-13): `aura_hostd/aura_hostd` (a
  7.3 MB Windows executable with no extension), `aura_hostd/build/aura_hostd.log{,.err}` and
  `aura_client/scratch_test_*.tmp`. They stay in history. `scripts/check_tracked_artifacts.py`
  (run by `repo-hygiene.yml` on every PR and by `tests/unit/test_repo_hygiene.py`) now fails if
  any binary, log or file over 5 MB is tracked again.
- **Stale docs:** `aura_hostd/README.md` (says there is no PTY and no pairing), and
  `aura_client/README.md` (still the Flutter template).

## Open issues (most severe first)

1. **F-01 part 2 / CB-05 and F-21: built and tested locally, not CI-run.**
   - **F-01 part 2:** a host-routed `workspace_local` side effect in a tainted turn now needs
     confirmation, and hostd refuses writes under `.git/hooks/` and to `.git/config` (ADR-014
     amendment).
   - **F-21:** non-streaming `run` now waits for the `result` frame past the `stream` frames.
2. *(see 1)*
3. **F-09 / AR-15: mostly built and tested locally, not CI-run.**
   - Pairing now issues a token scoped to the host-agent socket, and every HTTP route refuses it.
   - The host and voice sockets re-check their token every 60 s, so expiry, device revocation or
     a lost `engineer_agent` closes them with 4401.
   - On 4401, hostd stops and asks to be paired again.
   - Still open:
     - ~~the desktop app's own sign-in token is still a full 30-day session~~: FSA-004 (`ba17ad4`)
       now issues a 15-minute access token plus a device-bound refresh token, with in-app device
       revoke. Tested in its authoring session; not CI-run or seen live;
     - ~~the session registry is still per process while `AURA_WORKERS=4`~~: the host-agent
       relay (`adapters/host_agent_relay.py`) reaches a session from any worker when
       `AURA_REDIS_URL` is set. Built and tested (unit and real-Redis `-m load`); not seen live.
       Railway needs its Redis plugin's URL for this, which has not been checked.
4. **Windows defects found by CI (new).**
   - Drive roots other than `C:\` can be granted as workspace roots.
   - 8.3 short-name path mismatches, in the client and in hostd.
   - The hostd Linux PTY test hang.
5. **macOS (new, code-read).** The network entitlement is missing.
6. **Others.**
   - F-36 (2026-10-30, TESTED locally on Linux, not run on Windows): the IDE's explorer indent,
     tab-bar and debug-console padding, git panel and floating shell panels now use directional
     (start/end) layout, so an RTL locale mirrors the IDE. The hostd page's Browse and Save
     icon buttons have tooltips. No one has looked at the IDE under RTL, because no widget
     test pumps the IDE shell that way.
   - F-26: built (see 3); backoff now resets only after a connection that stayed up 30 s.
   - UX-09 / UX-17: `/ide` renders nothing off Windows. The forced `/today` → `/ide` redirect
     is fixed on 2026-10-30 (F-34, TESTED locally, not run on Windows): the IDE preference only
     picks the landing screen after sign-in, the IDE palette has "Leave IDE (Open Today)", and
     the Home palette has "Open Desktop IDE".
   - F-29 / GAP-010: tracked binaries.
   - CB-26: no signed bundle, no installer. Restart-on-crash is built (see the capability table).
7. **Stale PRs #78 and #88.** Open drafts last touched in 2026-09, with no merge base with `main`.
   Their features already landed by other routes. Close them as superseded.
8. **Still open after 2026-12-13:** the `desktop-journeys` Assurance suite has never run; macOS and
   Linux packages, IDE-5 and IDE-12 were left out of the launch-gap work.

## Fixed on PR #185 (merged; not CI-run)

- **Client, Windows:** `path_containment.dart` canonicalizes the root like the candidate, so 8.3
  short paths match. Client CI run 145 was fully green, including Windows tests and the Windows
  release bundle (the first time that step was reached).
- **hostd:** the POSIX PTY reader isolate is woken through a pipe on dispose, so the Linux suite
  exits (229 passed in 28 s locally); every drive root is denied as a workspace root; git worktree
  paths are canonical; a timed-out command kills its whole tree (`taskkill /T`). Host Daemon CI
  has not run on these commits yet.

## Changed since 2026-10-15

- `627a03d`: hostd untrusted tier hardening (allowlist, path containment, config files written
  `0600`).
- `5153394`: sign-out revokes the refresh token and wipes local data.
- 2026-12-13, `claude/ide-launch-gaps`: IDE-3, IDE-4, IDE-6, IDE-7, IDE-8, IDE-15 (see the
  2026-12-13 update in Summary).

## Next steps

1. ~~Fix the `PosixPtySession._readLoop` hang~~ (fixed in `4b1968e`, passes locally). Once CI runs again, get Host Daemon CI green on Linux and Windows (M8.0).
2. Fix F-21: accumulate `stream` frames until `result`. Add a backend test with a fake daemon.
3. Finish F-01: a routing-aware `workspace_local` exemption and a `.git/hooks` / `.git/config`
   write denylist, plus an amendment to ADR-014.
4. Fix the Windows failures (deny every drive root, canonicalize 8.3 paths), then make the Windows
   jobs gating.
5. F-09 remainder: both halves now built (FSA-004 token; the host-agent relay). Prove them
   live: a paired daemon against a deployment running more than one worker.
6. Build hostd in CI with a checksum (the tracked binaries are gone as of 2026-10-30). Add the
   macOS entitlement, or declare macOS unsupported.
7. Record the GAP-026 end-to-end session on real Windows and Linux machines, then close #78 and
   #88.

## Unverified

- Desktop login end to end on a real machine.
- Interactive terminals (ConPTY or POSIX).
- Terminal accessibility (2026-12-08, module-readiness UX-001): the terminal is drawn by the
  `xterm` widget, which has no screen-reader support in this app. Nothing in `test/` checks
  screen-reader output for it, and no real screen reader has been run against it. Do not describe
  the terminal as accessible to screen-reader users until that has been tried on a real machine.
- Whether a Windows release bundle builds; that step was never reached.
- Anything on macOS.
- Rendering, accessibility and performance.
- IDE redesign phase 1 (unmerged branch) in a real window on Windows or Linux; see the 2026-12-05
  update above.
