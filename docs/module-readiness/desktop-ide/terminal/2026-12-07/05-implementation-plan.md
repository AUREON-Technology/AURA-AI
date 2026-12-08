# Desktop IDE Terminal — implementation plan (2026-12-07, PLAN mode)

## Implementation status (2026-12-08)

| WP | State | Commit | Verification |
|---|---|---|---|
| WP-A | **Done** | `ae2c2a08` | tests first, seen failing; client suite 2717 passed / 4 skipped / 0 failed; analyze clean |
| WP-B | **Done** | `2942b296` | tests first, seen failing; hostd 728 passed / 2 environmental failures; client 2718 passed / 4 skipped / 0 failed |
| WP-C | **Done in code** (Q-2 = on removal only; A-2 = 8) | _PR #481_ | tests first, seen failing; hostd cap tests; client notifier, tab-strip and removal-event tests; not run on a real machine |
| WP-D | **Measured; restructure deferred** (see G-05) | _this PR_ | opt-in benchmark `terminal_bulk_output_bench_test.dart`; default suite skips it |
| WP-E | Partly done (smoke script removed, accessibility disclosure added; status rows wait for WP-F) | _PR #481_ | `TerminalStarted.command` kept: it is persisted session state |
| WP-F | Not started | — | needs a person on real Windows 11 and Linux |

Deviation from the text below: in WP-A the early resize is sent **right after the `start` frame**, not "on the `started` frame". The daemon handles a connection's frames strictly in order, so it lands on the session the `start` created, and the client does not have to wait for a reply.

_Original plan follows._

**Nothing here is implemented.** Decisions it rests on: D-1…D-4 (`../2026-11-22/02-…`), **D-5 Windows + Linux** (`02-…`). Files are named from code read at `822c9f90`; a name marked *(verify)* is an inference to confirm when the work starts. Requirement IDs are in `../2026-11-22/03-…`; findings in `04-…`.

## Two gates before WP-C can start

| Gate | Question | Why it blocks | Status |
|---|---|---|---|
| **Q-2** | What does "closing a workspace" mean for FR-004 (end its shells)? The app has **no close action**: `WorkspaceNotifier.setActiveWorkspace` only switches (`state_notifiers.dart:68`), `removeWorkspace` (`:76`) deletes the record and publishes nothing, and the events `WorkspaceClosed` / `WorkspaceRemoved` (`ide_event.dart:23,34`) are **never published by anyone**. | Without a definition FR-004 has no testable trigger. | **OPEN — asked in the conversation** |
| **A-2** | Per-workspace session cap (agent recommendation 8). | The daemon code and the UI message need a number. | RECOMMENDATION, not approved |

WP-A, WP-B, WP-D, WP-E and WP-F do not depend on either.

## Work packages

### WP-A — Stream decode and size handshake (G-01, G-06; FR-006, FR-007) — client only
- `aura_client/lib/desktop/state/state_notifiers.dart`: `start()` (`~:908`) and `restart()` (`~:949`) duplicate the same four-line client wiring. Extract one `_attachClient(sessionId, client)` that owns **one chunked `Utf8Decoder(allowMalformed: true)` per attached client** (so a character split across frames is held until complete; flushed on `exited`). The same helper disposes the previous client in `restart` (G-09), which fixes the leak for free.
- `aura_client/lib/core/hostd/hostd_terminal_client_io.dart`: remember the latest `cols/rows` (also when `_channel` is still null, `resize` currently drops it), and on the `started` frame send an ordinary `resize` frame with them. No new frame type, so an older daemon is unaffected.
- **Tests (red first):** notifier test with the fake client emitting the two halves of an Arabic letter as separate chunks → neither `output` nor the emulator contains U+FFFD; a client wire test (`test/core/hostd/hostd_terminal_client_io_test.dart`) that a `resize` made before `connect`/`started` reaches the socket right after `started`; restart disposes the old fake client.
- **Done when:** both tests fail on today's code and pass after; `flutter analyze` clean.
- Blocks release: **GA**. Compatibility: none needed.

### WP-B — Linux `perl` dependency (N-1; D-5) — daemon + client + docs
Verified first: `terminal_start_failed` is already localized as a wrapper (`hostdCodeTerminalStartFailed`: "Couldn't start the terminal: {detail}", Arabic exists); only the quoted detail `failed to spawn pty helper process (is perl on PATH?)` is English and technical. So the fix is a precise code, not a new screen.
1. `aura_hostd/lib/src/posix_pty_session.dart:277`: add a constructor seam `perlExecutable` (default `'perl'`) and throw a typed `PtyHelperMissing` when spawning it fails with "not found".
2. `terminal_session_manager.dart`: map that exception to a **new code `terminal_helper_missing`**; `error_codes.dart` (constant + the `all` set); `error_codes_test.dart`.
3. Client, all five places that must stay in sync: `lib/core/hostd/hostd_error_codes.dart` (switch), `lib/l10n/app_en.arb` + `app_ar.arb` ("Install perl (package `perl`) and restart the terminal"), regenerated `lib/l10n/generated/*` (tracked; run `flutter gen-l10n`), and `test/core/hostd/hostd_error_codes_test.dart` `_daemonErrorCodes`.
4. Docs: state the requirement in the Linux install instructions *(verify location — none found in `docs/deployment/` or `docs/guides/`)*.
- **Tests:** `posix_pty_session_test.dart` with `perlExecutable: 'definitely-not-perl'` → `PtyHelperMissing`; manager test with a fake factory that throws it → `error` frame with the new code; client mapping test (en + ar).
- **Done when:** the Linux terminal on a machine without perl shows the translated, actionable message.
- Blocks release: **pilot (docs step) and GA (all steps)**. Compatibility: an older app shows the English `message` text it already receives.

### WP-C — Multiple terminals, close, cap, shells end with the workspace (G-03; FR-003/004/005; D-3) — **needs Q-2 and A-2**
Daemon:
- `terminal_session_manager.dart`: track the root of each session; add `maxSessionsPerRoot` (default = A-2) to the constructor (the existing test seam style); a `start` over the cap gets `error` code **`terminal_limit_reached`** and the connection stays open (same shape as the start-failure path). `error_codes.dart`, `error_codes_test.dart`.
Client:
- `terminal_view.dart`: the view currently shows `sessions.where(workspace).firstOrNull` (`:103`); render the **active** session of the workspace, add a tab strip (`Terminal 1…n`), a "+" button and a per-tab close button (tooltips; the strip is real chrome, only the grid stays `ExcludeSemantics`; strip follows RTL, grid stays LTR).
- Auto-start rule: today `_maybeAutoStart` can respawn after the last tab is closed if the widget rebuilds. Proposed (agent recommendation): auto-start only the **first** shell per workspace per app run, tracked in the notifier, and closing the last tab shows an empty state with **New terminal**.
- `state_notifiers.dart`: wire `closeSession` (`:960`, today no caller; it already sends `close`, drops the emulator and rewrites/deletes the persisted row); handle the "daemon refused: limit" frame as a localized message; for FR-004 per **Q-2**, publish the workspace event from `WorkspaceNotifier` and have `TerminalNotifier` end that workspace's sessions and delete its row.
- New strings (en + ar + regenerate): new/close terminal, tab label, limit reached.
- **Tests:** daemon cap test (9th start refused, 8 live, a closed one frees a slot); notifier tests (close ends the client and the persisted entry; workspace event ends its sessions only); widget test for the strip (add/switch/close, RTL + LTR); the shell smoke test must still pass; error-code sync tests.
- Blocks release: **GA**. Compatibility: new app + old daemon = no cap, otherwise works; old app + new daemon = English cap message.

### WP-D — Bulk output: measure first (G-05; NFR-001)
- Hypothesis from arithmetic, **not measured**: each ≈4 KB frame rebuilds a string of up to 500 000 chars (`capScrollback(session.output + text)`, `_appendOutput`), so a 50 MB stream is on the order of 10 GB of string copying on the UI isolate, plus a state copy and an event per chunk.
- Add an opt-in benchmark (`test/desktop/terminal_bulk_output_bench_test.dart`, skipped unless `AURA_BENCH=1`; the client has no `dart_test.yaml` tag config) that feeds 50 MB through `TerminalNotifier` with the fake client and records wall time and RSS. This measures the **notifier path only**; **frame time cannot be measured headless** and stays UNVERIFIABLE until WP-F.
- **Decision rule (set after the numbers, per NFR-001):** restructure to a bounded chunk list only if the measurement justifies it; otherwise record the figures and close G-05 as measured/acceptable. Run after WP-A (it changes the pipeline). Revisit A-3 (lower the 500 000 cap) with the same numbers.

### WP-E — Documentation and hygiene (G-09, G-10, G-04, N-3; UX-001, SEC-002)
- Delete `aura_hostd/bin/pty_smoke_test.dart` (its own header says to; referenced only by old reports) — **verify** nothing imports it first.
- `start(command:)` in `TerminalNotifier` is never passed by any caller (only caller: `terminal_view.dart:78`): remove it and `TerminalStarted.command`, or document it — *(verify `TerminalStarted` consumers first)*.
- Host panel: confirm the copy does not imply revoking trust closes live terminals (D-2) — *(locate the string)*.
- Accessibility disclosure (UX-001): add to `docs/status/DESKTOP_APP_STATUS.md`; the end-user guide is an artifact outside the repo, so that text is a **handoff to the owner**.
- Refresh `docs/status/DESKTOP_APP_STATUS.md` rows 126 and 136 and the "Unverified: Interactive terminals" line **only after WP-F has evidence**. Separately, `CLAUDE.md`'s statement that no suite has run in CI is out of date; propose the edit to the owner rather than making it.

### WP-F — Real-machine verification on Windows 11 and Linux (V-1, V-3, QA-001; D-5) — **the only thing that can prove the phase**
Run on a build containing WP-A…C, by a person, on a clean machine each; commit the result as `docs/reports/desktop-ide-terminal-real-machine-<date>.md` (OS, version, commit, who, pass/fail per row; no edits to old reports).

| # | Check | Covers |
|---|---|---|
| 1 | Open a trusted folder → shell starts in it; width matches the panel after resizing the window | FR-007 |
| 2 | `exit 7` shows "Session ended (exit code 7)"; Restart works | FR-002 |
| 3 | Print Arabic and mixed Unicode (large output so frames split); paste Arabic; type Arabic with an IME | FR-006, UX-002 |
| 4 | `vim`, `git commit` (editor), Ctrl+C on a foreground job, copy/paste | V-3 |
| 5 | Close a terminal / quit the app with a background child running → no orphan afterwards | FR-001 |
| 6 | Print a unique marker, restart the app: screen restored; **search the app's database file for the marker → not found** | SEC-001 |
| 7 | New/switch/close terminals; the (cap+1)th is refused with a readable message | FR-003/005 |
| 8 | Revoke trust: open terminals stay (D-2) and the panel does not say otherwise | SEC-002 |
| 9 | `cat` of a ~50 MB file: note whether the UI freezes and for how long | NFR-001 |
| 10 | **Linux only:** run without `perl` → the translated message from WP-B | N-1 |

## Sequence and dependencies

`WP-A` → `WP-B` (independent of A; can run in parallel) → `WP-D` (after A) → **Q-2/A-2 answered** → `WP-C` → `WP-E` → `WP-F` last, then the status-doc refresh. Each WP is its own reviewable commit/PR.

## Validation (the project's own commands)

```bash
cd aura_hostd && dart pub get && dart analyze --fatal-infos && dart test
cd aura_client && flutter pub get && dart run build_runner build --delete-conflicting-outputs \
  && flutter gen-l10n && flutter analyze && flutter test
```
Run locally and quote counts; Host Daemon CI (Linux + Windows jobs) and Client CI also run these on the PR. Local baseline on this commit: hostd 726/728 (2 environmental), client terminal/IDE subset 216/216. After WP-B/C any new hostd test must not need `debugpy` or a reaping init.

## Release gates (consistent with D-5)

- **Pilot (trusted users, Windows + Linux):** no open P0/P1 (met today) + WP-B step 4 (perl documented) + WP-F on both OSes with no failing row.
- **GA:** pilot gate + WP-A, WP-B complete, WP-C, the WP-D measurement recorded, WP-E done; every FR/SEC row in `06-…` PASS with a named test, CI green on the merge commit.

## Risks

- Generated l10n is committed: forgetting `flutter gen-l10n` leaves the app compiling against stale strings (analyze catches a missing getter).
- A new daemon code must land in five places (§WP-B.3); the client sync test iterates a hand-copied list (`_daemonErrorCodes`), so it only catches a missing mapping if the new code is also added to that list: do both in the same commit.
- No DB schema change in any package (scrollback storage is untouched), so no migration risk.
- Real ConPTY stays untestable in CI (non-interactive token); WP-F is the mitigation, not a test.
- Multi-terminal raises concurrent PTYs: the cap bounds it per workspace, not globally across workspaces (not planned; raise if WP-F row 7/9 shows trouble).
- Cancelling or superseding assurance runs on this docs PR is unrelated to these packages.
