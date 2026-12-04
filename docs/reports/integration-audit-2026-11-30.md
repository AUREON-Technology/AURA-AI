# Integration and production-readiness audit: backend × three front ends, Engineer and IDE (2026-11-30)

Read-only audit of `main` at `09dfa2ac`. Scope: `aura_backend`, the Flutter client (mobile, web at
`/app/`, desktop IDE), `aura_hostd`, and `aura_admin`. Four independent read-only passes (Engineer,
desktop IDE + daemon, mobile/web contracts, console) were reconciled against
`docs/guides/api-reachability.md` (301 routes, 118 with no caller); every P1 and most P2 findings
were re-opened by hand. No production call, device, emulator or browser run was made: anything that
depends on live Railway configuration is marked *needs runtime verification*.

**Verdict: BLOCKED** for production use of the Engineer and the desktop IDE.

Counts: 4 × P1, 10 × P2, 15 × P3, 6 × P4.

Remediation status per finding is tracked in the table at the end of this file; update it in the
same change as each fix.

## Validation run (local, not CI)

Python 3.11, Flutter 3.44.6, Dart 3.12.2 (the CI pins). Client code generation ran on a scratch
copy, so no tracked file changed.

| Command | Result |
|---|---|
| `aura_backend: pytest` | 12,609 passed, 259 skipped, 3 xfailed |
| `aura_backend: TESTING=True python -m unittest discover -p "test_*.py"` | OK (39 skipped) |
| `aura_client: flutter analyze` | no issues |
| `aura_client: flutter test` | 1,558 passed, 4 skipped |
| `aura_hostd: dart analyze --fatal-infos` | no issues |
| `aura_hostd: dart test` | 637 passed, 1 failed (debug-console test needs `debugpy`, which CI installs; known) |
| `aura_admin: tsc / lint / e2e` | not run (no `node_modules`; nothing installed) |

## P1

- **E1. Engineer turns have no eligible model on the live target, and the error blames the wrong
  thing.** Every Engineer turn starts SENSITIVE (`aura_core/kernel/kernel.py:1774-1775`);
  production's only healthy provider (`hosted1`) is capped at `internal` and no Claude slot is
  configured, so the router raises `capability_unavailable` (`llm/router.py:174-183`). The client
  shows "AURA can answer plain questions right now… coming soon"
  (`chat_connection_error.dart:22-24`). *Owner action:* configure the Claude slot (ADR-033).
  *Code:* Engineer-specific copy; `/agents` should report whether the Engineer is servable.
- **D1. With two paired computers, the Engineer acts on whichever connected last.**
  `HostAgentRegistry.register` keys sessions by user only (`aura_core/adapters/host_agent.py:274-279`)
  while up to 10 desktop devices may pair (`api/v2/auth.py:378`). The replaced socket is not
  closed. A task meant for machine A can run on machine B, unattended in a trusted root.
- **D2. In-app updates can never work, and the failure reads as "up to date".**
  `kUpdateSigningPublicKeyBase64` is the placeholder (`desktop/update/update_signing_key.dart:20`);
  `desktopUpdateProvider` swallows the error to `null` (`desktop_update_providers.dart:14-22`); no
  release workflow refuses the placeholder. *Owner action:* generate the Ed25519 keypair.
- **C2. Knowledge Center keeps the previous account's or team's document list.**
  `knowledgeViewModelProvider` is a keep-alive `NotifierProvider` whose `build()` watches neither
  auth nor the active workspace, and nothing invalidates it on sign-out or team switch
  (`features/knowledge/presentation/knowledge_view_model.dart:140,261`). On a shared browser user B
  sees user A's document titles.

## P2

- **E2. Rejecting a held tool call is device-local.** `rejectPendingCalls`
  (`chat_repository.dart:700-720`) sends nothing; `POST /approvals/{id}/reject`
  (`api/approvals.py:120`) has no caller. The call stays approvable for its TTL and the ledger never
  records "rejected".
- **E3. Approvals do not follow the user to another device; the `approval_pending` notification is
  a dead end.** Held calls live in local `turnMetaJson`; `GET /approvals` has no caller.
- **E4. Background tasks awaiting approval cannot continue.** `agent_task_repository.dart` calls
  only list and submit; `/agents/tasks/{id}/approve` and `/cancel` have no caller.
- **E6. Engineer role grant on Railway is unverified** (`engineer_agent_roles=()` by default;
  Railway is configured in its dashboard). *Needs runtime verification:* `GET /api/v3/agents` as a
  Developer and an Admin.
- **D3. A paired daemon is cut off every 30 days** (`services/jwt_auth.py:50`); the daemon never
  sends `reauth` (`aura_hostd/lib/src/rpc_client.dart:176`).
- **D4. An unknown task id falls back to desktop rules with no bound root**
  (`aura_hostd/lib/src/task_handler.dart:316,364-372`); ids are in memory only, so a daemon restart
  mid-turn loses the remote "must be confirmed" floor.
- **C1. A document added from chat is silently skipped on production.** `done` carries
  `private_context_skipped` (`kernel.py:1450-1452`), which the client does not map
  (`turn_status_row.dart:47-55`), so the user sees only "reduced mode".
- **C3. Two web tabs replay each other's refresh token** and revoke the session family
  (`core/auth/token_manager.dart:154`; `services/jwt_auth.py:965-972`). *Likely.*
- **C4. `capability_unavailable` copy ignores the server's reason**
  (`chat_repository.dart:866-874`); a planned tool may already have run. *Likely.*
- **A1. Console "Launch train" can never produce a model**: it sends `run_inline: true`
  (`aura_admin/app/(console)/models/page.tsx:88-95`), which runs the `scripted` trainer and ends
  NOT_TRAINED (`aura_core/api/admin.py:826-835`).

## P3

| ID | Finding | Location |
|---|---|---|
| E5 | Engineer tab not role-gated; workspace lifecycle routes and GitHub connect skip `engineer_granted` | `core/routing/router.dart:85-101`; `api/engineering_ops.py:86-125`; `api/v2/github_integration.py:74` |
| E7 | Approved action whose resume stream drops later reads "This approval expired" | `execution/confirmations.py:383-403`; `chat_repository.dart:541-545` |
| D5 | No protocol version negotiation between daemon and backend | `rpc_client.dart:176-199`; `api/host_agent.py:216-234` |
| D6 | A failed commit clears the commit message; every failure reads "nothing staged" | `desktop/git/git_panel.dart:293-294`; `desktop/state/git_notifier.dart:139-142` |
| D7 | Dropped socket leaves the running command running (by design) | `rpc_client.dart:203-208` |
| D8 | Daemon config and file writes not atomic | `aura_hostd/lib/src/config.dart:159-168` |
| D9 | Agent reads `.env`/keys in untrusted roots without approval (*needs verification*) | `task_handler.dart:752-778` |
| D10 | macOS release lacks `network.client` entitlement | `macos/Runner/Release.entitlements` |
| A2 | Console never sends `Idempotency-Key` | `aura_admin/src/lib/api.ts` |
| A3 | Cancel on the source-delete prompt still deletes | `knowledge/page.tsx:211-218` |
| A4 | Gateway outage looks like sign-out | `app/(console)/layout.tsx:13-27` |
| A5 | Audit and approvals lists cannot be paged | `api/admin.py:222-231,687-699` |
| A6 | Long synchronous admin operations exceed the proxy timeout (*needs verification*) | `api/admin.py:946-964`; `api/v3.py:3081-3108` |
| A7 | "Export ChatML" opens JSON instead of downloading | `learning/page.tsx:177-184` |
| C6 | Errors shown as empty results (notifications inbox, knowledge search) | `notifications_client.dart:104-108`; `knowledge_center.dart:331-343` |
| C7 | Backend features no app can reach (profile/password, model settings, usage, export, approvals inbox, run history, policy, lessons, custom agents) | `docs/guides/api-reachability.md` |

## P4

E8 (stale workspace row after failed delete; per-process OAuth state without Redis; consent copy
names Anthropic without a slot), A8 (stale console errors; `local-models available:false`
ignored), A9 (console proxy has no PUT), A10 (nav/rollback offered to roles or rows the backend
refuses), A11 (row actions without accessible names), C8 (upload HTTP client not closed; 401 bodies
not drained).

## Not verified / residual risk

Live Railway values (Engineer roles, Redis for the host-agent relay, console `AURA_API_URL`,
`AURA_WORKERS`); no `verify-engineer-workspaces.sh` report (GAP-025), no desktop E2E report
(GAP-026), hosted-inference verification uncommitted (GAP-064); Windows hostd CI never green;
Authenticode signing absent; console still served under `/console` on Railway with no live
operator sign-in; `main` unprotected and Railway deploys every push without CI.

## Remediation status

On branch `anas/zen-mayer-cyb4qf` (PR #335). Evidence is local unless a row says otherwise: not
CI-proven yet, not deployed, not proven live.

| ID | Status | What changed |
|---|---|---|
| E1 | **fixed in code**; owner: a provider permitted SENSITIVE content (Claude slot) | Router `serves_sensitive`; `/agents` reports `servable`; the Engineer tab says it cannot run on this server; a refused Engineer turn says why. |
| C4 | **fixed** (copy) | `capability_unavailable` reads `details.data_classification`. Tools that ran before a refusal still can (owner decision: default Tools off where `restricts_data_classification`). |
| C1 | **fixed** | `private_context_skipped` has its own note. |
| C2 | **fixed** | Knowledge rebuilds on team switch; sign-out invalidates it and Gmail/GitHub/Drive; stale loads dropped. |
| C3 | **fixed** (mostly) | Web tabs re-read the shared refresh token before renewing. Two renewals at the same instant can still collide. |
| C5 | **fixed** | An `approval_pending` notification opens its chat. |
| C6 | **fixed** | Failed search and unreachable inbox say so. |
| C8 | **fixed** | Upload client closed; 401 bodies drained. |
| E2 | **fixed** | Reject posts `/approvals/{id}/reject`. |
| E3 | **fixed** | Per-chat banner of server-held approvals (Approve and run / Reject). |
| E4 | **fixed** | Task tile: Review and approve, Cancel task. |
| E5 | **fixed** (app + lifecycle routes) | Tab says when the account has no Engineer; start/restart need the Engineer. GitHub `/connect` left open: product decision (GitHub may serve more than the Engineer). |
| E7 | **fixed** | A refused re-approval checks `GET /approvals/{id}` and says the action already ran. |
| E8 | **fixed in code**; owner/legal: consent copy | Workspace list refreshes after a failed delete. GitHub connect: there is still no deep link (the app registers no URL scheme), so after Connect the page waits and checks on its own -- on returning to the app and every 3 s for 5 minutes -- and confirms as soon as the account is linked; "Check now" stays for a slow browser. The success page says the app updates on its own. Tests: `test/engineer/github_connect_wait_test.dart`. Open: consent copy naming Anthropic without a slot (owner/legal). |
| D1 | **fixed** | Sessions keyed by (user, device); the desktop app names its computer; ADR-011 amended. |
| D2 | **fixed in code**; owner: signing key | Failed update checks shown; release refuses a placeholder key. |
| D3 | **fixed** | Daemon renews its device token over the socket in its last week. |
| D4 | **fixed** | Unknown `task_id` refused (`unknown_task`). |
| D6 | **fixed** | Commit message kept unless a commit was made. |
| D8 | **fixed** | Config and grants written atomically. Agent writes to project files stay in place (a rename would reset modes, break hard links). |
| D10 | **fixed** | macOS `network.client` entitlement. |
| A1 | **fixed** | Launch train queues for the training worker. |
| A2 | **fixed** | Confirmed writes carry `Idempotency-Key`, reused on retry. |
| A3 | **fixed** | Retire/keep chosen inside the delete dialog. |
| A4 | **fixed** | Only 401/403 sign out; outages render an outage page. |
| A5 | **fixed** | Audit paging (`before`/`next_before`, checked on real Postgres 16); approvals status filter. |
| A7 | **fixed** | Export ChatML downloads a file. |
| A8 | **fixed** | Successful reloads clear stale errors. (`local-models available:false` still ignored.) |
| A9 | **fixed** | Proxy forwards PUT. |
| A10 | **fixed** | Customers nav Super Admin only; Rollback only on archived versions. |
| A11 | **fixed** | Row actions in Approvals and Access are named. |
| D7 | **fixed** (#336) | Decided 2026-12-01: keep running. The daemon now marks commands that outlive their connection, `/status` lists them (with the token only), and the IDE's Host panel names them with a warning that their output will not reach the Engineer. Tests: `task_handler_test` (left running, listed, cleared when it ends), `control_server_test`, `host_panel_test`, `hostd_status_test`. |
| D9 | **fixed** (#336) | Decided 2026-12-01: ask first. In an untrusted folder, reading a secrets file (`.env`, `*.pem`, `id_*`, `.npmrc`, cloud credentials, …; `isSecretFile`) waits for approval on the desktop and is refused (`secret_read_remote`) for a remote task. |
| D5 | **fixed** | The daemon sends `hello` (protocol, capabilities); a remote task is refused unless the daemon declared `confirmed`, checked on the worker holding the socket so relayed calls meet it too. ADR-011 amended. |
| A6 | **fixed** | Model pull and index rebuild take `?background=true` (202 + operation, polled at `/admin/operations/{id}`, shared across workers); the console uses it. |
| C7 | **fixed** (#336, this PR) | Every backend feature the audit named now has an app screen. #336: profile and password (`/me`, `/me/password`), model preferences and catalog (`/me/model-settings`, `/models`), usage (`/me/usage`, `/me/usage/history`); run history was already wired. This PR: **Download my data** on Profile (`/me/export`, saved through a save dialog, or a browser download on the web); **Engineer preferences** (`/engineer-preferences`, also on the desktop app): the review profile (`/engineering/policy`; Autonomous only where the operator enabled it) and lessons awaiting approval (`/memory/lessons`, approve/reject); **Custom agents** (`/custom-agents`): create, edit, duplicate, delete (`/agents`, `/agents/{id}`, `/agents/{id}/clone`), listed by name in the chat persona picker after the built-ins; deleting the active one returns chat to the main assistant. `PUT /agents/{id}/config` stays unused on purpose (PATCH covers it). Route list: 196 called, 98 with no caller. Not checked on a device: the save dialog and the web download. |
| E6 | owner | Set the Engineer roles variable in the Railway dashboard; verify `/agents` as Developer and Admin. |

Also fixed on the way: `tests/unit/test_usage_api.py` compared periods across a month boundary
(5 failures in a run crossing 2026-12-01 00:00 UTC); its clock is now pinned.
