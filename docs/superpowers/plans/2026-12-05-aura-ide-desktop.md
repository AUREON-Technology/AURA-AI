# AURA IDE desktop: implementation plan (first slice)

Spec: `../specs/2026-12-05-aura-ide-desktop-design.md`. Contract: `../specs/2026-12-05-ide-remote-shared-contract.md`.

Order, each a commit; every step ends with its tests green.

1. **Contract** (done, pushed first so the phone session can read it).
2. **Backend pairing**: `aura_core/api/remote_control.py`, registered in `v3.py`; unit tests; triage
   entry + regenerate `docs/guides/api-reachability.md`. Gate: `pytest tests/unit/test_remote_control.py
   tests/architecture tests/security/test_route_auth.py`.
3. **Git graph data**: hostd `log(all:)` + `parents`/`refs`, control server `?all=1`, client
   `GitCommit` fields, `gitLog(all:)`. Gate: `dart test test/git_service_test.dart`, `dart analyze --fatal-infos`.
4. **Git graph UI**: `git_graph_layout.dart` (+ tests), `git_graph_view.dart`, wire into `git_panel.dart`.
5. **IDE theme**: `aura_ide_theme.dart` (+ contrast tests), applied in `desktop_shell.dart`.
6. **Remote Control**: `remote_control_client.dart`, dialog, account menu, l10n (en + ar).
7. **Panels**: Connectors, Test & Debug, two `PrimarySidebarPanel` values, activity bar (scrollable,
   disabled Search/Remote Explorer/Extensions).
8. **Verify**: `flutter analyze`, full `flutter test` (quote counts), hostd analyze+test, backend suites.
9. **Ship**: push, draft PR, subscribe, fix CI until green. Never skip or disable a test.

Deferred (spec §1): search, Remote Explorer, Extensions, test discovery, composer upgrades, IDE
approval card, title/menu bar.
