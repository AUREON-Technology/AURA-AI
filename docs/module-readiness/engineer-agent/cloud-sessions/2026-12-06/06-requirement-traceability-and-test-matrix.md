# 06 Requirement traceability and test matrix

Status key: PASS / GAP / PARTIAL / UNVERIFIABLE / NOT APPLICABLE. **No requirement is PASS**: nothing was executed, and the feature is not built. Test names are existing tests that touch the area; none of them tests a cloud session.

| Req | Expected | Current implementation evidence | Status | Gap | Existing related tests |
|---|---|---|---|---|---|
| BR-001 | Session bound to one repo | no session-repo binding; in-memory resolver | GAP | G-02 | `test_workspace_tools`, `test_open_workspace_tools` (tools only) |
| BR-002 | One open session per repo | none | GAP | G-02 | none |
| BR-003 | Staff + Pro/Team | role capability + plan check exist for Engineer; not for cloud | PARTIAL | G-03 | `test_engineer_role_grants`, `test_require_engineer` |
| BR-004 | Distinct refusal codes | codes planned, absent | GAP | G-03, G-11, G-13 | none |
| BR-005 | No silent move desktop/cloud | no cloud path exists | UNVERIFIABLE | G-02 | none |
| BR-006 | Hours allowance + cap | absent | GAP | G-13 | none |
| FR-001 | Turn survives disconnect | `with_keepalive` cancels | GAP | G-01 | none |
| FR-002 | One turn at a time, busy refused | not for cloud | GAP | G-01 | none |
| FR-003 | Save on turn end, release | runner can pause/save; nothing calls it at turn end | PARTIAL | G-10 | `test_railway_sandbox`, `test_cloud_sandbox_store` (stand-in broker) |
| FR-004 | 24 h hold for Engineer sessions | 1 h for chat, 24 h for tasks only | GAP | G-06 | confirmations tests (unread) |
| FR-005 | Restore on approve, exact call | none | GAP | G-06 | none |
| FR-006 | Files/diff/undo from workspace | `api/cloud_session_files.py`, `undo_file_change` | BUILT (WP-08), not proven | G-07 | `tests/unit/test_cloud_session_files.py` (client: WP-09) |
| FR-007 | Repo picker + states in sheet | picker exists elsewhere; sheet greyed | GAP | G-09 | `new_session_sheet_test` (pins "not available") |
| FR-008 | Availability signal | none | GAP | G-09 | none |
| FR-009 | Cloud consent | none | GAP | G-11 | none |
| FR-010 | Alerts to all phones | built in phase 6 for existing kinds | UNVERIFIABLE | none for cloud; no live check | `engineer_notifications_test` |
| FR-011 | Stop from any device, no orphans | none for cloud | GAP | G-16 | none |
| DATA-001 | Encrypted at rest | none | GAP | G-08 | none |
| DATA-002 | 30-day purge + erasure | none | GAP | G-08 | none |
| DATA-003 | Migration + downgrade | n/a until a migration exists | NOT APPLICABLE (yet) | | `tests/load/test_migration_roundtrip_postgres.py` |
| DATA-004 | 72 h workspace expiry | implemented (TTL 72 h) | PARTIAL | reaper not run in production (G-10) | `test_workspace_manager`, `test_agent_workspaces` |
| SEC-001 | Owner scoping | workspace routes owner-scoped (survey); cloud routes absent | PARTIAL | G-03 | `test_workspace_isolation`, `test_idor` |
| SEC-002 | Per-caller gate | startup refusal only | GAP | G-03 | `test_engineer_for_customers_config`, `tests/security/test_engineer_for_customers` |
| SEC-003 | Token never in sandbox | ADR-013 design; tests exist | PARTIAL (design + local tests) | not shown live | `test_host_git`, `test_cloud_git_transfer` |
| SEC-004 | Egress allowlist in sandbox | spike 87/87 per plan; SDK unproven | UNVERIFIABLE | G-04 | `test_sandbox_broker_policy` |
| SEC-005 | Confirmation gates unchanged | ADR-006/014 in place | PARTIAL | must be re-run after kernel changes | architecture suite |
| SEC-006 | ADR for file route | ADR-072 decision 5 + "As built" | BUILT (WP-08), not proven | G-07 | `tests/unit/test_cloud_session_files.py`, `tests/architecture/test_workspace_local_tools.py` |
| SEC-007 | Push repo check | weak per plan | GAP | G-15 | none |
| NFR-001 | Reaper in production | none on Railway | GAP | G-10 | none |
| NFR-002 | Per-person capacity | global policy | GAP | G-10 | none |
| NFR-003 | Large repo handling | timeout-bound | GAP | G-14 | none |
| NFR-004 | Metrics/alerts | none for cloud | GAP | G-16 | none |
| INT-001 | Broker deployed privately | not found | GAP | G-04 | `test_sandbox_runner_contract` (stand-in) |
| INT-002 | Engineer model slot live | status doc says none | GAP | G-05 | none |
| UX-001 | en/ar strings, RTL | none for cloud | GAP | G-09 | l10n tests (existing) |
| UX-002 | States in words | none for cloud | GAP | G-09 | none |
| UX-003 | Copilot unchanged | design rule | UNVERIFIABLE | | `engineer_home_page_test` (partial) |
| UX-004 | Web parity | n/a until built | NOT APPLICABLE (yet) | | |

## Verification still required (none run)

Backend: `pytest`, `pytest tests/architecture -q`, legacy `unittest`, real-Postgres migration round trip, a `-m load` test against a real broker, security and IDOR suites. Client: `flutter analyze`, `flutter test`, screens beside the design in light/dark and English/Arabic. Live: broker report, phone lock/approve/undo/alert check, written to `docs/reports/`. Environment limits: this container has no Flutter SDK and no Docker daemon; CI is unavailable per CLAUDE.md.
