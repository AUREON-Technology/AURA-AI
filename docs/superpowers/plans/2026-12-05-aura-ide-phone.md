# Phone Engineer tab: notifications, push and remote-control status. Implementation Plan

**Spec:** `docs/superpowers/specs/2026-12-05-aura-ide-phone-design.md`. Commands run from
`aura_backend/` or `aura_client/`. No test is skipped or disabled. Each task ends with its tests
green and one commit.

## Order and why

Backend first (the client reads what it adds), each task independent of the next except where
stated. Client tasks consume the backend's response shapes from the spec.

### Backend

- [x] **B1 Change summaries.** New `aura_core/domain/change_summary.py` (stdlib only): `line_counts(old, new)`,
  `format_counts(added, removed)`, `parse_counts(text)`, `unified_diff(path, old, new, cap)`,
  `is_secret_path(path)`. Tests: `tests/unit/test_change_summary.py`.
- [x] **B2 Tools report counts.** `edit_file`, `write_file`, `write_files`, `delete_file`
  append ` (+A -R)`. Existing tests still pass unchanged (prefixes kept). Tests in
  `tests/unit/test_tool_change_counts.py`.
- [x] **B3 EngineerRun path and counts.** Domain fields, in-memory and Postgres adapters, migration
  `0044` with downgrade, kernel recording (one row per file for `write_files`),
  `GET /engineering/runs` fields. Tests: `tests/unit/test_engineer_run_changes.py`; the roundtrip
  test (`tests/load`) covers the migration.
- [x] **B4 Diff route.** `GET /engineering/runs/{run_id}/diff`. Tests: owner only, secret path 403, cap.
- [x] **B5 Notification settings.** Kinds `session_finished`, `session_failed`, `chat_reply`;
  `QuietHours` value object; stores (in-memory, Postgres); migration `0045` with downgrade; route
  accepts and returns `quiet_hours`, keeps it when omitted. Tests: `tests/unit/test_notification_quiet_hours.py`
  plus the existing `test_notifications.py` updated for the new kinds.
- [x] **B6 Push gate.** `PushNotifier` takes a settings reader and a clock; `notify_session_event`;
  quiet hours and switched-off kinds send nothing; held-turn push goes through the same gate;
  container wires it; the kernel and the build-update call sites report the Engineer-session events.
  Tests: `tests/unit/test_push_gate.py`.
- [x] **B7 Computers online.** `GET /host/devices`. Tests with the in-memory registry.

### Client

- [x] **C1 Notification settings client and page.** Repository on `/me/notification-settings` that
  merges, page with toggles and quiet hours, wired into the Engineer menu. Tests.
- [x] **C2 Push registrar.** `firebase_messaging` behind `PushTokenSource`; register, refresh,
  unregister on sign-out, permission asked on the first session start, tap opens the session. Tests
  with fakes.
- [x] **C3 Remote Control page.** `/host/devices` client, page, wired into the Engineer menu and one
  row under You > Settings. Tests. (No Pair button: see the spec.)
- [x] **C4 Changes.** Counts and the diff view on the Activity list (session transcript rows are not mapped to runs; see the spec). Tests.

### Finish

- [ ] Status doc entry, `flutter analyze`, `flutter test`, `pytest`, legacy `unittest`.
- [ ] Push `anas/aura-ide-phone`, open a draft PR, subscribe, fix CI until green.
