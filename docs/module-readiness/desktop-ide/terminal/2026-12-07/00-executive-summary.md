# Desktop IDE Terminal — module readiness, re-run (2026-12-07)

**Mode:** DISCOVER (no application code changed). **Commit:** `822c9f90` (on `origin/main`), branch `anas/optimistic-hamilton-5pl2li`.
**Supersedes the status in** `../2026-11-22/` (that folder is unchanged; its requirements `03-...` still stand and are not repeated).

## Verdict

**CONDITIONALLY READY for a trusted pilot. NO-SHIP for general availability.** No P0 or P1 is open.

The two P1s from 2026-11-22 are closed with evidence:

| 2026-11-22 | Now | Evidence |
|---|---|---|
| G-02 (P1) scrollback stored unencrypted | **Closed** | Sealed at rest, fail-closed, plaintext rows refused, schema-16 wipe. `terminal_notifier_test.dart` (20/20 here) and `database_migration_test.dart` now covers the wipe (`:261`). Landed in `df23aa1a`. |
| G-07 (P1) no terminal tests | **Mostly closed** | 14 daemon protocol tests + POSIX PTY tests (pass here, Linux); 20 client notifier tests. **CI has run them**: Host Daemon CI green on `main` 2026-12-06 incl. a Windows job; Client CI green 2026-12-07. |

What still holds GA back (all P2/P3, none touched since November — WP2, WP4–WP7 were never started):

1. **G-01 (P2)** multi-byte output split across frames shows as `�` (`state_notifiers.dart:908,949`). Matters most for the Arabic-UI users this app targets.
2. **G-03 (P2)** only one terminal per workspace, `closeSession` still has no caller, daemon has no session cap — the owner confirmed multi-terminal (D-3) but it is unbuilt.
3. **G-06 (P2, unverified)** initial PTY size may stay 80×24.
4. **No real-machine evidence this session.** Real ConPTY is still not covered by CI (`PtySession` has no test; the CI Windows job runs the fake-PTY tests). No Linux desktop has run the terminal by a person.

## What changed since 2026-11-22 (scope facts)

- **Linux is now a launch platform** for the IDE (D-08b); **macOS is out** (D-08). The November "Windows-only pilot" and "macOS checklist" are stale. The terminal's POSIX backend is therefore in scope, and it needs `perl` on the machine (N-1).
- A new, separate **"Allow terminal commands from phone"** switch exists (WP-02, Remote Control). It gates the phone's `run` task, not the interactive PTY. Its floor is tested (`task_handler_test.dart:1702-1756`, `daemon_wiring_test.dart:347`). Treated as **out of scope** here (assumption A-1).
- `docs/status/DESKTOP_APP_STATUS.md` row 126 still says the terminal module "has no tests" and the IDE is "Windows only"; both are now wrong (N-3).

## Evidence gathered this session

Toolchain: Flutter 3.44.6 / Dart 3.12.2 (the CI pin), fetched into the scratchpad; Linux container, no display, no real Windows.

| Check | Result |
|---|---|
| `aura_hostd`: `dart analyze --fatal-infos` | No issues |
| `aura_hostd`: `dart test` (whole suite) | **726 passed, 2 failed — both environmental, see below** |
| `aura_hostd`: `terminal_session_manager_test` + `posix_pty_session_test` | All passed (real PTY on Linux) |
| `aura_client`: `build_runner` + `flutter analyze` | Clean (0 issues); tree unchanged by codegen |
| `aura_client`: terminal notifier, daemon-client wire, DB migration, bottom panel, whole-IDE shell smoke (Windows + Linux forced, LTR/RTL, 1.5× text) | **216 passed** |
| GitHub Actions on `main` | Host Daemon CI success 2026-12-06 (`analyze-and-test` + `analyze-and-test-windows`); Client CI success 2026-12-07 (analyze/test, Android, Windows, web, Linux builds) |

The 2 failing daemon tests, and why they are not terminal defects:
- `control_server_test … debug console … spawns a real debugpy` — `debugpy` is not installed in this container.
- `platform_parity_test … POSIX strategy kills a backgrounded grandchild too` — I replayed it: after `kill()` the grandchild is in state `Z` (dead, not reaped) because PID 1 here is `process_api`, which does not reap orphans; `kill(pid, SIGCONT)` succeeds on a zombie, so the assertion is fooled. Environment artifact. It passes in CI (green run above).

**Not run:** a real app window, real ConPTY, a real Linux desktop, macOS (out of scope), the 50 MB bulk-output measurement, a screen reader.

## Decision made this run (D-5): Windows + Linux

The owner chose Windows + Linux as the release target. Consequences:

- A dated real-machine run on **both** is a release condition (WP7); macOS is not.
- **N-1 is now P2 and a release item:** document that the Linux terminal needs `perl`, give the failure a localized message, add a missing-`perl` test.
- Pilot gate becomes: no open P0/P1 (met) **plus** the Windows and Linux real-machine runs.
- GA gate: pilot gate **plus** G-01 (WP2), G-03 (WP4, needs the session cap approved — A-2) and the G-05 measurement.

Still open and non-blocking for the pilot: A-1 (scope assumption), A-2 (cap of 8 not approved), A-3 (scrollback cap), D-4 (Windows shell).

Suggested order: WP2 (stream decode + size handshake) → N-1 fix → WP7 on both OSes → WP4 → WP5 (only if the measurement justifies it). Say "PLAN" or "IMPLEMENT" to take it further; I have not changed any application code.

Plan (PLAN mode, awaiting approval): `05-implementation-plan.md`. Details: `01-as-is-system-map.md`, `04-gap-and-risk-register.md`, `06-requirement-traceability-and-test-matrix.md`.
