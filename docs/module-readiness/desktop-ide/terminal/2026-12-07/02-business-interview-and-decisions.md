# Terminal — decisions, assumptions, open question (2026-12-07)

Decisions D-1…D-4 from `../2026-11-22/02-business-interview-and-decisions.md` are unchanged and still binding (D-1 encryption — now implemented; D-2 revoke does not end live terminals; D-3 multi-terminal + close + per-workspace cap; D-4 Windows shell stays `powershell.exe`, deferred).

| ID | Item | Status |
|---|---|---|
| A-1 | Scope is the integrated terminal (hostd PTY). The phone's "terminal commands" switch, `run_command`, `SandboxTerminalView` and the debug console are out of scope. | ASSUMPTION (carried from D-0, still unconfirmed) |
| A-2 | The per-workspace terminal cap of 8 (FR-005). | USER ("cap of 8", 2026-12-08) — CONFIRMED |
| A-3 | Lowering the 500 000-character scrollback cap (open sub-question of D-1) is undecided; it should wait for the G-05 measurement. | OPEN, non-blocking |
| D-5 | The terminal must be ready on **Windows and Linux** for this release; macOS stays out (D-08). | USER (chose the recommendation, 2026-12-07) — CONFIRMED. Makes WP7 a release condition on both OSes and N-1 (`perl`) a release item. |

## Q-1 — platform target (answered: D-5, option (a))

- **What I found:** Linux became a launch platform (D-08b) after the November pilot was defined as Windows-only; macOS is out (D-08). Linux's terminal has only automated evidence and needs `perl` installed (N-1); Windows' ConPTY has one manual run and no CI test.
- **Why it matters:** it fixes which real-machine checklist (WP7) is a release condition and whether N-1 is a blocker.
- **Options:** (a) Windows + Linux; (b) Windows only, Linux "preview"; (c) Linux only.
- **Recommendation:** (a), because both are already shipped as IDE targets and a terminal that works on one only would be the surprising behaviour; cost is one extra real-machine run and one doc/error-message fix.

## Q-2 — what "closing a workspace" means (FR-004) — ANSWERED 2026-12-08: option (a)

**Decision (user, 2026-12-08):** a workspace's shells end only when the workspace is **removed**; switching away keeps them running. Implemented in WP-C. The original analysis follows.

- **What I found:** the app has no close-workspace action. Switching (`setActiveWorkspace`) keeps every earlier workspace's shells alive until app exit; `removeWorkspace` deletes the record without publishing an event; `WorkspaceClosed`/`WorkspaceRemoved` events exist but nobody publishes them.
- **Why it matters:** D-3 says shells end "when the workspace closes", but that trigger does not exist yet, so WP-C cannot be built or tested until it is defined.
- **Options:** (a) end a workspace's shells only when it is **removed** from the IDE; (b) also end them when you **switch** to another workspace; (c) removal plus an explicit "Close workspace" action.
- **Recommendation:** (a). Switching away should not kill a running dev server; removal is the one unambiguous "this workspace is gone" moment, and the daemon already ends every shell when the app quits.
