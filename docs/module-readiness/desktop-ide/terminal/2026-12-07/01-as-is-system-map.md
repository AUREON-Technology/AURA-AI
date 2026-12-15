# Desktop IDE Terminal — as-is system map (2026-12-07)

Every line below was read in the code at `822c9f90`; "run" means executed this session.

## Detected stack and layer map

| Layer | Path | Stack | Own commands (run this session?) |
|---|---|---|---|
| Terminal UI | `aura_client/lib/desktop/terminal/terminal_view.dart` (196 lines), mounted by `desktop/shell/bottom_panel.dart` | Flutter, `xterm` | `flutter analyze` (run), `flutter test` (run, subset) |
| Terminal state | `TerminalNotifier` in `desktop/state/state_notifiers.dart` (~l.700–1000) | Riverpod `StateNotifier`, Drift | same |
| Daemon client | `aura_client/lib/core/hostd/hostd_terminal_client_io.dart` | `web_socket_channel` | `hostd_terminal_client_io_test` (run) |
| Daemon route | `aura_hostd/lib/src/control_server.dart` `GET /terminal` → `terminal_session_manager.dart` (200 lines) | pure Dart | `dart analyze --fatal-infos`, `dart test` (run) |
| PTY backends | `pty_session.dart` (Win32 ConPTY), `posix_pty_session.dart` (libc FFI + a `perl` helper) | Dart FFI | POSIX tests run; ConPTY not run |
| Persistence | `DesktopTerminalState` table, `core/database/database.dart` (schema 18; v16 wipes terminal rows) | Drift/SQLite | `database_migration_test` (run) |
| Backend (`aura_backend`) | — | — | **Not involved**: the terminal never touches the gateway. |

## Flow

User keystroke → `xterm.TerminalView` → `TerminalNotifier` → `HostdTerminalClient.sendInput` (`input` frame, base64) → loopback WebSocket `GET /terminal?root=` (bearer token + loopback-Host check before upgrade) → `TerminalSessionManager`: root must be **granted and trusted** (re-read from disk each connection) → PTY spawn in the root → `started` / `output` (base64) / `exited` / `error` frames; client sends `resize` and `close`. A session cannot outlive its socket (`teardown` in `finally`).

Client side: one auto-started session per trusted workspace (`terminal_view.dart:78`, `_maybeAutoStart`), the first session for the workspace is the one shown (`:103`), scrollback sealed and saved (debounced) and replayed on next open as an ended session with Restart. Chrome localized EN/AR; grid forced LTR (`LtrContent`) and excluded from semantics.

## Platform reality

| Platform | IDE enabled | Terminal backend | Real-machine evidence |
|---|---|---|---|
| Windows | yes (D-08) | ConPTY, shell `powershell.exe` | one interactive run 2026-11-22 (exit code, close kills child); none since |
| Linux | yes (D-08b) | POSIX PTY via `perl` helper | automated only (this session + CI); never run on a real desktop |
| macOS | **no** (D-08) | POSIX code exists, "unverified" | n/a |

## Adjacent surfaces (not part of this scope, recorded so they are not lost)

- **Phone → computer terminal commands** (`remote_terminal`): `task_handler.dart:942` refuses a remote `run` while "Allow terminal commands from phone" is off, before the phone's confirmation is even read; the switch is changed only by the loopback control server (`control_server.dart:371`), default off, tested.
- Agent `run_command` (ADR-011, `minimalEnvironment`), chat `SandboxTerminalView` (display only), Docker sandbox, debug console.

## Evidence map

| Area | Evidence inspected | Confidence |
|---|---|---|
| Client UI/state | code read; 20 notifier tests, shell smoke run | High |
| Daemon route/manager | code read; 14 protocol tests run (fake PTY) | High |
| POSIX PTY | code + real-PTY tests run on Linux | High (Linux), none (macOS) |
| ConPTY | code read only; one manual run in November | Low |
| Persistence/encryption | code, notifier + migration tests | High (logic), Medium (real upgraded DB: not run) |
| Authorization | code read of the trust gate + tests | High |
| Operations/deploy | Host Daemon CI + Client CI status read from GitHub | Medium (read job names/conclusions, not logs) |
