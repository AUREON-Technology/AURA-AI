# 01 As-is system map

## Detected stack and layers

| Layer | Path | Stack | Commands (from repo docs, **not run**) |
|---|---|---|---|
| Backend | `aura_backend/` | Python 3.11, FastAPI, Alembic, hexagonal layering | `pytest`, `pytest tests/architecture -q`, `TESTING=True python -m unittest discover -p "test_*.py"`, `alembic upgrade head` |
| Client | `aura_client/` | Flutter/Dart, Riverpod, go_router, Drift | `flutter analyze`, `flutter test` (no SDK installed here) |
| Sandbox broker | `aura_sandbox_broker/` | Node/TypeScript service wrapping Railway's SDK | not inspected beyond the plan |
| Host daemon | `aura_hostd/` | Dart | not involved in cloud sessions |
| Deploy | Railway (`control-plane-deploy.yml`) | no Docker daemon on the live target | CI unavailable (CB-44 in `CLAUDE.md`) |

## Evidence map

| Area | Evidence inspected | Confidence |
|---|---|---|
| Client | new_session_sheet, engineer_home_page, engineer_workspaces, github_integration_repository, remote_sessions_repository (via survey; sheet stub read directly) | High |
| Backend workspaces | `tools/workspaces.py`, `domain/engineering.py`, settings, routes (survey) | Medium-High |
| Session records | migration `0044`, `domain/remote.py` (read directly) | High |
| Authorization | `role_capabilities.py`, `engineer_granted` (survey), settings.py:3178 (read directly) | Medium |
| Runner on Railway | `adapters/railway_sandbox.py` header, plan doc, migration `0041` (read directly) | Medium |
| Tests | file names only; assertions read for the new-session sheet via survey | Low-Medium |
| Operations | status docs; **live state not checked** | Low |

## Verified directly (re-checked in code this run)

* No `execution_target`, `cloud_consent` or `sandbox_hours_exhausted` anywhere in `aura_core/` (grep: empty). The plan's "PR 3" is therefore not on this branch.
* `with_keepalive` still wraps the chat stream at `api/v3.py:158,1191`; the spec says a streamed turn is cancelled when its device disconnects.
* `kernel._hold_window` (`kernel.py:2938`) extends the hold only when `request.task_id` is set.
* `config/settings.py:3178-3183` refuses `AURA_ENGINEER_FOR_CUSTOMERS` with `sandbox.enabled`.
* `new_session_sheet.dart:123-127` wraps the Cloud choice in `AuraUnavailable` ("Cloud sessions are not built yet").

## Current flow (what a phone-started session does today)

`New session sheet` -> `NewSessionRequest{message, workspaceRoot}` (no repo/where field) -> `EngineerSessionPage._send` (Engineer consent gate) -> `POST /api/v3/chat/stream` with `workspace_root` -> a normal chat turn against a **paired computer's folder**, cancelled if the phone disconnects. Phone-side joined sessions (`/api/v3/remote/*`) are for sessions the **IDE published**; they have no `kind`/`cloud` field and no create-session call.

## Cloud pieces that exist but are not connected to each other

1. **Workspace manager** (`tools/workspaces.py`): hot/warm/expired, per (user, repo), TTL from `last_active_at` (72 h), `max_workspaces` 4, `max_running` 2, disk quota 2048 MiB. `POST /engineering/workspaces` opens a workspace and pauses it at once; it **does not clone** (`api/v3.py:2562`).
2. **Clone**: lazy inside agent tools (`tools/coding.py:1651-1697`, host-side `git clone`, token never enters the sandbox; cloud sandbox receives the checkout through `transfer.import_repository`). Repo binding for a turn lives in an in-memory map keyed by correlation id (`_WorkspaceResolver`, capped at 2048); with nothing bound it falls back to the user's most recent workspace, then `(scratch)`.
3. **Runners**: Docker (needs socket proxy + bind mount; absent on Railway) and Railway-broker (`railway_sandbox.py`, `aura_cloud_sandboxes` table; tested against a stand-in broker only).
4. **Client**: Cloud workspaces page (list/start/stop/restart/stats/delete), GitHub connect + `githubRepositoriesProvider` (only consumer today: the New project page).
5. **Session records**: `aura_remote_sessions` etc. (migration 0044): desktop-published only, no repo column, no encryption, no purge.

## Gating today

Engineer access is a capability granted by role (`AURA_ENGINEER_AGENT_ROLES`, empty by default) or, with `AURA_ENGINEER_FOR_CUSTOMERS`, by a plan that has `engineer`. "Operator" is not a concept. The client has no operator/customer check in `features/engineering`; its only gate is the `/agents` `engineer.usable/servable` entry. No endpoint exposes "cloud workspaces on" (`GET /engineering/workspaces` returns `enabled:false` when no manager exists).

## Not found (searched, absent)

Server-run turns; cloud session table; one-per-repo rule; workspace files/diff/content/undo routes (BACKEND_STATUS 2026-11-23: "no HTTP route reads, writes or runs anything on a user's files", ADR-006/011); session encryption/retention; cloud consent routes; hours metering; workspace save on turn end; production reaper (no Celery worker/beat on Railway); account-erasure of sandboxes/checkpoints.

## Not verified

Whether the broker is deployed; Railway's current `AURA_SANDBOX_*` values; whether an Engineer model slot exists live (status doc says none); CI state; behaviour of any of the above at runtime.
