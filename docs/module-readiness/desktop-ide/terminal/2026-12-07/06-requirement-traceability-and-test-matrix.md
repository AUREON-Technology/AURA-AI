# Terminal — requirement traceability (2026-12-07)

Requirement text is in `../2026-11-22/03-requirements-and-acceptance-criteria.md`. Status uses PASS / GAP / PARTIAL / UNVERIFIABLE; PASS needs a named, executed test or observation.

| Req | Expected (short) | Evidence | Status | Gap |
|---|---|---|---|---|
| FR-001 | Start only for granted+trusted root; session never outlives socket | `terminal_session_manager_test`: both refusals, socket-drop disposes PTY, `close` frame (run, Linux, fake PTY; CI green) | **PASS** | Real ConPTY teardown: one manual run only (V-1) |
| FR-002 | Exit code reaches UI; Restart | daemon test "reported with its exit code" (run); notifier restart tests (run) | **PARTIAL** | Banner text in `TerminalView` has no widget test |
| SEC-001 | Scrollback encrypted at rest; old plaintext wiped | notifier "sealed at rest" + `database_migration_test:261` (run) | **PASS** (local + CI-green) | Real upgraded DB not run |
| SEC-002 | Untrust does not end live terminals; panel does not imply it | daemon test "D-2" (run) | **PARTIAL** | Host-panel copy unchecked |
| FR-003 | Create / switch / close terminals | `terminal_tabs_test.dart` (strip: new, switch, close, empty state, no respawn, RTL strip + LTR grid); `terminal_notifier_test.dart` (close picks a neighbour, once-per-run auto-start) | **PASS headless** | Real-window check (WP-F) |
| FR-004 | Closing a workspace ends its shells (Q-2: on removal only) | `terminal_notifier_test.dart` (removal ends only that workspace's shells and rows; switching does not); `workspace_removal_event_test.dart` | **PASS headless** | Real-window check (WP-F) |
| FR-005 | Daemon cap per workspace (8, approved A-2) | `terminal_session_manager_test.dart` (9th refused, connection stays open, close/drop/failed start free a slot, per-root) ; `hostd_error_codes_test.dart` (message, en + ar) | **PASS headless** | Not run against a real PTY (WP-F) |
| FR-006 | Streaming decode; no `�` | `terminal_notifier_test`: split Arabic letter intact on start and after restart (written first, failed, pass; run) | **PASS** (headless) | Real-machine row 3 |
| FR-007 | PTY size matches view after start | client wire tests: early resize sent right after `start`, latest wins, none repeated (run); daemon test: resize after `start` reaches PTY (run) | **PARTIAL** | Whether the real xterm layout produces the early resize, on a real window (WP-F row 1) |
| DATA-001 | Cap on a line boundary, no split surrogate/escape | `capScrollback (DATA-001)` tests (run) | **PASS** | — |
| NFR-001 | Bulk output does not freeze UI | headless benchmark (opt-in): 1.2–1.8 ms/frame notifier work, 2–3 MB/s sustained, RSS +55 MB for 50 MB (run 2026-12-08). No frame-time evidence | **PARTIAL** | Real-window check (WP-F row 9); target still to be agreed |
| UX-001 | A11y exclusion disclosed | code shows exclusion; disclosure not found/checked | **GAP** | G-10 |
| UX-002 | LTR terminal, localized chrome under Arabic | `desktop_shell_smoke_test` RTL+LTR, Windows+Linux forced (run, 216 total) | **PASS** (headless) | No real RTL/IME run |
| QA-001 | Every requirement has a CI-run test; real-machine checklist for ConPTY/Linux | CI runs the existing suites (green); no checklist | **PARTIAL** | WP7 |

## Test inventory (this session)

| Suite | Count | Where it runs |
|---|---|---|
| `aura_hostd/test/terminal_session_manager_test.dart` | 14 (all pass) | Linux local; Host Daemon CI (Linux + Windows jobs) |
| `aura_hostd/test/posix_pty_session_test.dart` | pass (real PTY) | Linux local; CI |
| `aura_hostd` whole suite | 726 pass / 2 environmental fails | Linux local |
| `aura_client/test/desktop/terminal_notifier_test.dart` | 20 (all pass) | local; Client CI |
| Client subset (notifier, daemon-client wire, DB migration, bottom panel, shell smoke) | 216 pass | local |
| Real ConPTY, real Linux desktop | **none** | — |
