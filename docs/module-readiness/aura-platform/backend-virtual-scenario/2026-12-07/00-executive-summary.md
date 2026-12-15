# Backend virtual-scenario check — T01–T16 (2026-12-07)

**Mode:** DISCOVER (no application code changed). **Commit:** `822c9f90` (`main`).
**Verdict:** NO production verdict. This is local evidence only. Nothing here was run against Railway or any live target.

## What the "virtual scenario" was

- Full gateway (`aura_service:app`, the same `create_app()` Railway runs) under uvicorn on
  `127.0.0.1:8765`.
- **Real Postgres 16** (throwaway cluster), migrated with `alembic upgrade head` → `0049 (head)`.
  Migrations from empty DB applied without error.
- In-memory vectors and cache, no Redis.
- The LLM is the `echo` provider: there is **no real model**, so anything that needs a model to
  produce structured output cannot pass here.
- `DEBUG_MODE=true` and mock attestation (dev only).
- Four principals:
  - user A and user B (cross-user isolation);
  - Developer, with `AURA_ENGINEER_AGENT_ROLES=Developer,SuperAdmin`;
  - SuperAdmin.
- Tokens are minted the way `/auth/token` would, with the resolved role in the `role` claim.
- `ALLOWED_ORIGINS` names the web and console origins.
- `espeak-ng` is installed, as in the Docker image.
- The script is `probe.py` in this folder, and `rerun.sh` reproduces the run (both read the paths in
  `env.sh`, which is not committed). Raw results are in `results.json`.

**Result: 157 checks, 143 pass, 14 fail.** The failures break down as:

- 1 real defect;
- 1 dev-only behaviour;
- 4 that need a real model;
- 8 features switched off by configuration or flag.

Backend `pytest` (default suite, serial, Python 3.11, both lockfiles) was still running when this
was written. It was at about 17% with **0 failures and 0 errors** so far. That is partial, not a
pass.

## Per-area table

| Area | Backend scope exercised | Checks (pass/fail) | Status | What is not working / blocked |
|---|---|---|---|---|
| T01 Env & test data | health live/ready/version, capabilities, runtime/status, migrations | 5/1 | ✅ Works | `/health/version` → `identified:false` locally (release env vars unset). Config, not code. Check it on Railway. |
| T02 Auth & account | 401 paths, nonce, refresh, `/me` GET/PATCH, export, desktop pairing, account delete | 10/2 | ⚠️ Defect | **F-01**: the same email under a new uid gives **500** on `/me`. `/auth/token` hands out a mock token in `DEBUG_MODE` (dev-only, by design). |
| T03 Home & notifications | notifications list/unread/read-all, push register/delete, insights list/generate | 7/0 | ✅ Works | Command palette is client-only, so there is no backend to test. |
| T04 Chat & Voice | `/chat`, SSE stream, detach, chats CRUD/pin/archive, checkpoint, export, turn usage, TTS, STT, `voice/live` WS handshake | 17/0 | ✅ Works (echo) | Answer quality is unverified (no real model). Only the Voice Live handshake was tested, not a real audio session. |
| T05 Knowledge & Memory | ingest, upload, search, A/B isolation, graph, CAG, delete; memory write/list/isolation/lessons | 15/0 | ✅ Works | Embeddings are `hash-embed` (`semantic:false`), so retrieval relevance is not measured. |
| T06 Projects/Tasks/Goals | `/sync` push/pull projects, tasks, goals; agent tasks | 9/0 | ✅ Works | — |
| T07 Calendar/Life/Health/Finance | `/sync` calendar_events, finance_records, health_records | 6/0 | ✅ Works | The backend is generic sync only. Life Hub logic lives in the client. |
| T08 Automations/Agents/Models | models, tools, agents CRUD + isolation, runs, pause/resume, approvals, model-settings, analyze-email/issue, `/complete` | 13/3 | 🟡 Blocked on model | `analyze-email`, `analyze-issue` and `/complete` return a clean **503** with echo. They need a real provider to verify. |
| T09 Engineering | host status/folders, policy, consent, engineer turn, workspaces, runs, GitHub, cloud sessions, remote control | 13/4 | 🟡 Config | The workspace sandbox, GitHub OAuth and cloud sessions are switched off by flag (404/503). The engineer turn works after consent. The real daemon and Docker sandbox are not tested (see ADR-013/014). |
| T10 Workspaces/Teams/Analytics | create, members, invite → accept, cross-tenant 403, plan, shared conversations, usage | 14/1 | ✅ Works | Billing is 503 because it is not enabled (config). |
| T11 Settings & Feedback | notification settings, feedback on turn, data keys, learning log (admin-only) | 6/0 | ✅ Works | — |
| T12 Sync/offline/integrity | conflict (stale write), idempotent replay, B cannot overwrite A, tombstone, unknown table, B pull empty | 6/1 | ⚠️ Defect | **F-01** again: `/sync` returns **500** for the same email under a new uid. |
| T13 Web (backend side) | CORS preflight from the web origin, security headers | 2/0 | ✅ Works* | *Only with `ALLOWED_ORIGINS` set. Empty means the browser is refused (by design). CSP, routing and browsers are client/nginx scope. |
| T14 Cross-cutting security | NUL, oversize (422), user→admin 403, Arabic round-trip, metrics | 6/0 | ✅ Works | a11y and performance are client scope. No load test was run (`tests/load` is opt-in). |
| T15 Console (admin API) | 16 admin GETs as SuperAdmin | 14/2 | 🟡 Config | `control/monitoring` (Grafana not connected) and `connectors` (`AURA_ADAPTATION_ENABLED` off). |
| T16 Triage & re-test | this report + `rerun.sh` as the regression re-test | — | ✅ Ready | Re-run after each fix. |

## What to fix — work list

| ID | Sev | Area | Problem | Evidence | Action |
|---|---|---|---|---|---|
| F-01 | P1 | T02, T12 | A returning user whose email is already on another row (new Firebase uid) gets **500** on `/me` and `/sync`, and on every legacy route. | `infrastructure/db/user_repo.py:27-52`: `get_or_create_user` inserts, and the `users_email_key` `IntegrityError` is never caught. The docstring says the caller logs it, but nothing does. Gateway log: `UniqueViolationError users_email_key`. | **Fixed 2026-12-08**: the new subject's row is created under its placeholder email (the documented path), inside a savepoint. That also fixes a second 500: two concurrent first requests from a new user (`users_auth_subject_key`). Unit and real-Postgres tests were added (`tests/load/test_user_repo_postgres.py`); the probe re-ran at 145/157 with both F-01 checks passing. |
| C-01 | P2 | T08 | `analyze-email`, `analyze-issue` and `/complete` cannot be verified without a model. | 503 `unparseable_output` / `completion_unavailable` with echo. | Run against `hosted1` (or local Ollama) and record the result. |
| C-02 | P2 | T09 | Server workspaces, GitHub OAuth and cloud sessions are off. | 404 `workspaces are not enabled`; 503 GitHub OAuth not configured; 404 cloud sessions. | Decide which ones should be on in production, set the flags, then re-run. |
| C-03 | P3 | T10 | Billing is off. | 503 `billing_unavailable`. | Business decision: is billing in scope for this release? |
| C-04 | P3 | T15 | Grafana is not connected; the adaptation layer is off. | 404 / 503 `feature_disabled`. | Connect Grafana from Settings and decide on `AURA_ADAPTATION_ENABLED`. |
| C-05 | P3 | T13 | CORS depends on `ALLOWED_ORIGINS`. | Preflight returns 400 without it and 200 with it. | Confirm the Railway value includes `web.aureon-ai.tech` and `console.aureon-ai.tech`. |
| C-06 | P3 | T01 | Release identity is empty. | `/health/version` `identified:false`. | Confirm Railway sets the git SHA and revision vars. |
| N-01 | info | T08/T09 | `/health/ready` reports `persona_grants`: 2 personas name 49 tools this install did not register. | `container.py:3318` (informational, TB-02). | Expected while optional dependencies are off. Re-check on the production config. |

## Not verified here (explicit)

- Anything live (Railway, Hugging Face Space).
- Real LLM quality.
- Real Firebase sign-in.
- A real `aura_hostd` daemon and Docker sandbox.
- Voice Live audio.
- Push delivery (FCM).
- Load and performance.
- All client/UI items in T03, T13 and T14, and the console UI in T15.
- The legacy `unittest` suite was not run.
