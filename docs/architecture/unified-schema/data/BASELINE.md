# Baseline for the unified schema work

| Item | Value |
|---|---|
| Base branch | `origin/fares` |
| Base commit (full SHA) | `84ce058d4f43332d87a62f8fc406d32de8c7a712` (`KAN-88 prep: live migration verifier and evidence-record runbook`, 2026-12-06 18:42 UTC) |
| Task branch | `fares-unified-schema-merge` |
| Alembic head at base | `0045` (45 revision files, one head, verified with `alembic heads`) |
| Flutter Drift `schemaVersion` | `18` (`aura_client/lib/core/database/database.dart`), device-local, not part of the PostgreSQL counts |
| PostgreSQL used to build the catalog | 16.15, disposable, built with `alembic upgrade head` from this commit |
| `public` tables | 83 = **82 application tables** + `alembic_version` (Alembic metadata, excluded from every count) |
| Application columns | 770 |
| Constraints | 81 PRIMARY KEY, 36 FOREIGN KEY, 10 UNIQUE, 93 CHECK |
| Indexes | 180 (excluding `alembic_version`) |
| Triggers | 0 |

`baseline-0045.catalog.json` is the full inventory (every table, column, type, default, constraint,
foreign key with delete action, index) produced by `aura_backend/scripts/schema_catalog.py`.

**KAN-82 check.** `fb72f9e4` ("one path for client memory saves") is an ancestor of the base. Its diff
changes `aura_client/lib/features/chat/data/memory_repository.dart` so the encrypted `/sync` copy is
queued once, under the server's id, only after the server accepted the save; it adds
`aura_client/test/memory_single_path_test.dart` (7 tests) and updates `memory_repository_test.dart`.
The tests were read, not run, at the time of the check (no Flutter SDK in the first environment).
