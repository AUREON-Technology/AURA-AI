# Engineer module: audit, remediation and readiness

- **Date:** 2026-12-08
- **Branch:** `Anas/aura-engineer-module-audit-867966`, from `main` at `1b7a8ac5` (#481). Nothing is committed or pushed.
- **Method:** the `module-readiness` skill (`~/.claude/skills/module-readiness/SKILL.md`), applied to the whole Engineer module.
  - The skill defaults to DISCOVER and stops before implementing. The request for this audit explicitly asked for safe in-scope fixes without unnecessary questions, so this run is FULL mode with implementation pre-approved.
  - Owner-level questions are not asked here. They are listed as open decisions in §13.
- **Baselines:**
  - The five diagrams in `docs/architecture/diagrams/` (01–05).
  - ADR-006, 011, 013, 014 and 016.
  - The two earlier Engineer readiness runs: `docs/module-readiness/engineer-agent/desktop-github/2026-11-17/` and `.../cloud-sessions/2026-12-06/`.
  - `docs/status/`.
- **Machine:** Windows 11, about 0.1 GB free on `C:`, and 0.1 to 3.7 GB of free commit memory during the run. Most of that memory was held by a system `svchost` process.
  - All test temp files and logs went to `E:\aura_audit_tmp\eng\`.
  - Suites ran one process at a time. A full backend `pytest` (about 68 minutes here, with Windows-only failures, per earlier runs) was **not** run.

## 1. Executive summary

**Decision: NOT READY.** Two items keep it there:
- **No runtime proof for the server path (P0).** Server-side workspaces (Path B, Phase J / GAP-025) have no runtime evidence: `deploy/scripts/verify-engineer-workspaces.sh` has never produced a report. It could not run here: Docker Desktop does not start on this machine, and the VPS deploy path was removed on 2026-12-05.
- **Daemon trust-boundary weaknesses (P1).** Three need owner decisions (§13).

No P0 or P1 defect in code paths that can be exercised locally remains unfixed, apart from the three daemon items. But a release verdict cannot rest on local tests alone.

**What is solid, with evidence:**
- **Layering holds.** Hexagonal layering and the architecture fitness tests pass (§9).
- **Approvals are well built.** The confirmation design binds each approval to a call digest, one use, the owner and the session. Resumed calls cannot differ from the approved one (`execution/confirmations.py`, `test_confirmation_binding.py`).
- **The documented trust-channel gap is already closed.** `03-turn-pipeline.md` still described it as open: the LLM summary rode on SYSTEM and taint was not persisted. The code fixed both under KAN-101 (§7.3), and the doc is now corrected.
- **The daemon's core containment holds.** Its fixes since 2026-11-17 hold (task-key escape, revocation, Windows backslash, the 2 MiB read cap, the pairing role check). Its suite: **706 passed, 0 failed**.

**What this run fixed** (18 changes, each with a regression test, §11; ENG-B06/D07/C05 and then B07/B08/C06 were added on 2026-12-09):

| ID | Severity | What was wrong |
|---|---|---|
| ENG-B05 | P1 | A desktop-targeted turn could silently run in a server scratch sandbox and "succeed" while the user's files were untouched. |
| ENG-C01 | P1 | The cloud session page appended guard-withheld answers instead of withholding them. It also ignored redaction revisions. |
| ENG-C02 | P1 | The approval card never said where a command would run. It now says so for desktop-folder turns, the case that can be told for certain (partial; see §10). |
| ENG-B01 | P2 | One user's workspace open reported another user's repository name. |
| ENG-B02 | P2 | Consent was checked after a one-shot approval was spent. |
| ENG-B03 | P2 | The sandbox handle cache was keyed only by a client-suppliable id. |
| ENG-D01 | P2 | An untrusted daemon folder printed `.env` and keys without approval. |
| ENG-C03 | P2 | Phones showed a daemon UI that cannot work there. |
| ENG-C04 | P2 | An expired approval card kept an enabled Approve. |
| ENG-B06 | P2 | A `git_diff` covering a `.env` or key stored that file's hunks in the run ledger and `/engineering/runs`. |
| ENG-D07 | P2 | The daemon let a credential folder (`~/.ssh`, `~/.aws`, ...) or a folder holding its own config be granted as a root. |
| ENG-C05 | P2 | A Deny that never reached the server looked settled, while the call stayed approvable from other devices. |
| ENG-B04 | P3 | The run history showed failed commands as succeeded. |
| ENG-B07 | P3 | A write bound for the user's computer could start beside a tainting step and pass against a still-clean context. |
| ENG-B08 | P3 | Consent changes were not audited; the run-history list had no rate limit and served service keys. |
| ENG-C06 | P3 | Two refresh buttons were smaller than 48 dp; a risk chip's level was colour only. |
| ENG-D03 | P3 | A `base_branch` value could inject a git option. |
| ENG-B10 | P3 | History from a store with no `history_snapshot` loaded as untainted (added 2026-12-10). |
| D-P3s | P3 | Daemon: token in argv, case-sensitive refusal checks on macOS, a blocking FIFO read, no local unpair, no way to stop orphaned commands (added 2026-12-10). |
| Docs | — | `03-turn-pipeline.md` and `05-engineer-agent.md` corrected. |

**Biggest remaining weaknesses:**
1. **No live Engineer turn was verified.** Production reports a healthy `claude1` provider, but the routes need a token this audit did not have.
2. **Phase J has no proof** (above).
3. **A trusted daemon folder is not a containment boundary.** Combined with the agent being able to read the daemon's control token, an agent in a trusted folder can approve its own queued actions (ENG-D04/D06).
4. ~~The operator console has no Engineer page at all~~ (ENG-A01): built on 2026-12-09, see §5 aura_admin.

## 2. Architecture assessment

| Rule (from 02-backend-layers) | Evidence | Result |
|---|---|---|
| `domain/`, `ports/` are stdlib-only; engines never import adapters; SDKs are imported lazily | `tests/architecture/test_dependency_rules.py` | PASS (§9) |
| No runtime DDL; Alembic is the only schema authority | `tests/architecture/test_no_runtime_ddl.py` | PASS |
| No unsanctioned inference vendor | `tests/architecture/test_no_external_inference.py` | PASS |
| Workspace-local tools are pinned | `tests/architecture/test_workspace_local_tools.py` | PASS |
| Tools run only through planning and execution (ADR-006) | `kernel.py` comments and `test_agentic_loop.py`; a model's `tool_calls` frames are informational | PASS (code and tests) |
| The gateway never `docker exec`s; the socket proxy has `EXEC=0` | `tests/unit/test_sandbox_exec_surface.py` | PASS for unit level; live: UNVERIFIABLE |

**Intended versus actual (deviations found):**
- **`03-turn-pipeline.md` §3.3 was stale.** It drew the summary on SYSTEM. The code puts it on DATA, fenced with a nonce, even inside the system-role history message (`domain/context.py::render`). Fixed in the doc.
- **`05-engineer-agent.md` implied the server path is chosen only when the desktop route does not apply.** In the code, *any* turn without a connected daemon fell to the server sandbox, including turns about a desktop folder (ENG-B05). The code is fixed and the doc now states the rule.
- **The ADR-013 host-wide eviction policy predates customers.** It deletes the least recently used workspace *of anyone* on the shared Docker path. Customers can now reach the sandbox per request (ADR-072, `tools/cloud_gate.py`). The per-person path (`_open_for_person`) does not do this, but the shared path does. This was an owner decision (OD-1). It was decided on 2026-12-10 ("refuse") and then fixed: see §7.2.

## 3. Feature inventory

Status vocabulary:
- **Complete:** built and covered by passing tests run here.
- **Partial:** a part is missing.
- **Unverified:** built, but not exercised beyond units.
- **Inaccessible:** built, but no user can reach it.

| Feature | Backend | Flutter | Admin | Daemon | API | Status | Tests (run here) | Findings |
|---|---|---|---|---|---|---|---|---|
| Persona listing and resolution | `agents/registry.py`, `kernel._resolve_agent` | Engineer tab entry (`persona_picker.dart`), `/engineer-history` | none | — | `GET /agents` | Complete | `test_require_engineer`, `test_engineer_role_grants` | — |
| Consent (Anthropic) | `kernel._require_engineer_consent`, `adapters/*engineer_consent*` | `engineer_consent_sheet.dart`, `ensureEngineerConsent` | none | — | `GET/POST/DELETE /engineering/consent` | Complete | `test_engineer_consent` (+1 new) | ENG-B02 fixed; consent changes unaudited (ENG-B08) |
| Role and plan gating | `security/role_capabilities.py`, `v3.admit_turn`, `tools/cloud_gate.py` | locked or unservable states | plan `engineer` flag typed, not shown | — | inside turns | Complete | `test_engineer_for_customers_config`, `integration/test_engineer_for_customers` | — |
| Agentic loop and budgets | `execution/agentic_loop.py` (tool 216, risk 864, 8 iterations, token budget) | `step_log_panel.dart`, `loop_notes_row.dart` | none | — | `/chat`, `/chat/stream`, `/agents/tasks` | Complete | `test_agentic_loop`, `test_engineer_step_budget`, `test_engineer_tool_deadline` | — |
| Engineer tools (37 plus analysis and ops) | `tools/coding.py` and others; list in §6.2 | per-tool confirmation sub-cards | none | file and command RPCs | via turns | Complete (units) | `test_engineer_tools` (+1 new), `test_workspace_tools` | ENG-B03 fixed |
| Confirmation and resume | `execution/confirmations.py`, `kernel._claim_confirmation` | `engineer_confirmation_card.dart`, `chat_repository.confirmPendingCalls` | none (the console's `/approvals` is model promotions) | local approval queue | `/chat*` with `approval_ids`, `/approvals/{id}[/reject]` | Complete | `test_confirmation_binding`, `test_approvals`, `test_self_approval`, card tests (+4 new) | ENG-C02/C04 fixed; ENG-C05 open |
| Desktop pairing and relay | `api/host_agent.py`, `adapters/host_agent*.py`, `api/v2/auth.py` pair routes | `hostd_pairing_flow.dart`, `host_daemon_page.dart` | none | `pairing_client.dart`, `rpc_client.dart` | WS `/host/agent`, `/host/status`, `/host/folders`, `/runtime/status`, `/auth/desktop/*` | Complete (units); real daemon over prod: Unverified | `test_host_agent` (+1 new), `test_host_agent_relay`, daemon suite | ENG-B05 fixed; ENG-C03 fixed |
| Routing between desktop and server | `CompositeSandboxRunner` | `approveBlockFor` | none | — | — | Complete after the fix | `test_host_agent` | ENG-B05 |
| Daemon containment and command policy | — | — | — | `containment.dart`, `command_policy.dart`, `task_handler.dart` | RPC | Complete with design gaps | daemon 706 passed | ENG-D01/D03 fixed; ENG-D04/D05/D06/D07 open |
| Server workspaces (Docker) | `tools/workspaces.py`, `adapters/docker_sandbox.py`, `host_git.py` | `workspaces_panel.dart`, `/engineer-workspaces` | none | — | `/engineering/workspaces[/{id}/start\|stop\|restart\|stats]` | **Unverified (GAP-025)** | `test_workspace_manager` (+2 new), `test_per_user_workspace`, `integration/test_workspace_isolation`, `security/test_workspace_boundaries` | ENG-B01 fixed; OD-1 |
| Cloud sessions (Railway broker) | `adapters/railway_sandbox.py`, `api/cloud_sessions.py`, `kernel/turn_runner.py` | `cloud_session_page.dart`, `new_session_sheet.dart` | retention card (`/admin/cloud-retention`) | — | `/cloud/sessions*`, `/chat/runs/{id}/events\|stop` | Partial and off by default; Unverified live | `test_railway_sandbox`, `test_turn_runs_api`, `cloud_session_page_test` (+3 new) | ENG-C01 fixed; see the 2026-12-06 run |
| Run ledger and history | `adapters/postgres_engineer_runs.py`, `kernel._record_engineer_runs`, `api/agent_runs.py` | `run_history_page.dart`, `/engineer-runs` | none | — | `/engineering/runs*`, `/agents/runs*` | Complete | `test_engineer_runs` (+3 new), `test_agent_run_store` | ENG-B04 fixed; ENG-B06 open |
| Agent-scoped memory | `memory_scope="engineer"`, `/memory/lessons*` | lessons screens | none | — | `/memory/lessons*` | Unverified | `test_agents` (not run here) | — |
| Cancellation | `kernel/active_turns.py`, `agent_runs.cancel_run` | Stop buttons | none | process-tree kill | `/agents/runs/{id}/cancel`, `/agents/stop-all`, `/chat/runs/{id}/stop` | Complete (units) | `test_host_tool_cancellation`, `test_turn_runs_stop_all` | — |
| Trust channels and taint | `context/engine.py`, `memory/session.py`, `tools/policy.py` | — | — | — | — | Complete | `test_history_summary_taint`, `logic_invariants/test_checkpoint_taint`, `security/test_concurrent_taint` | ENG-B07 (P3) open |
| Operator view of Engineer activity | `GET /admin/engineer/activity` (`api/admin_engineer.py`) | `EngineerRunOperatorReads` | `app/(console)/engineer/page.tsx` | — | — | Built, tested (not live) | `test_admin_engineer_activity.py`, `engineer.spec.ts`; Postgres load test written, not run | ENG-A01 |

## 4. Client-by-client assessment

### aura_backend

The backend is architecturally sound and well tested at unit level.

Defects found and fixed: ENG-B01 to B05.

Also fixed: ENG-B06. A secret file's hunks are now dropped per file from `git_diff` text, in both the stored diff and the transcript.

Also fixed, on 2026-12-09:
- **ENG-B07:** the engine orders a workspace-local write as taint-gated when the registry says it runs on the user's machine (`ToolRegistry.runs_on_user_machine`). The ADR-014 behaviour on the server is unchanged and still pinned.
- **ENG-B08:** `engineer.consent_accepted` and `engineer.consent_withdrawn` audit rows. The run-history list refuses service keys and is rate-limited.
- **`is_secret_path`:** now also covers names ending in `.env`, as the daemon's rule does.
- **The ENG-B06 parser:** hardened after a security review. Quoted or unreadable `diff --git` headers now withhold their hunks.

- **ENG-B09 (confirmed, then fixed):** the claim key that keeps an approval one-shot lived for the store's default hour, but a background task's hold lives a day or more (ADR-065). If deleting the claimed record failed, the same approval could be claimed again after the hour. Each record now stores its own TTL, and the claim key lives at least that long (`PendingConfirmationStore._take`). A record stored before this change gets the 7-day ceiling. `test_confirmation_binding.py` (3 parametrized; red on `HEAD` for the 1-day and 7-day holds).

### aura_client

**Already correct:**
- The main chat SSE path replaces text on `revision`.
- It withholds the answer on `post_hoc` (`chat_repository.dart:1143-1172`).
- Approval is bound to server ids, one turn and a double-tap guard.
- Web correctly hides the local daemon.
- Cloud availability is driven by the server and stated honestly.

**Fixed:** ENG-C01 to C05. In ENG-C05, a Deny the server did not take now shows an error saying the call stays approvable elsewhere. Its second half was a false positive: after a partial approve, the server re-holds the deselected calls under fresh ids (`PendingConfirmationStore.claim`), so they are offered again, not lost.

**Also fixed:** ENG-C06. The refresh buttons use the standard 48 dp target. A risk chip has an icon for medium and high, and a screen reader hears its level in words, once.

**Also fixed:** ENG-C07. Run history's eight messages use `AuraSnackbar`, with failures in its error colours (`agent_stop_all_test.dart` pins it).

### aura_admin

**Built on 2026-12-09 (ENG-A01): the Engineer page** (`/engineer`, under Operate; Admin and Super Admin). It shows, for a 24-hour, 7-day or 30-day window:
- tool calls across all users: totals, people, failed and waiting counts, a by-tool list and the newest 100 rows (time, user id, tool, status);
- server workspaces (ADR-013): counts by state, and each one's repository, user, state, runner and last use, or a note that `AURA_SANDBOX_ENABLED` is off;
- desktop apps connected: people and computers, **this server process only** (the page says so; other workers' sessions are not counted).

What it never shows: the goal, command output, diff, file path, branch, host checkout path or container id. The backend enforces this, not the page: the cross-user read is its own port (`EngineerRunOperatorReads`, kept off the owner-scoped `EngineerRunStore`), returns `EngineerRunMeta`, and the Postgres adapter selects only the metadata columns. Each view writes an `admin.engineer.activity_viewed` audit event.

Evidence:
- **Backend:** `test_admin_engineer_activity.py` (7 tests: role gate, audit row, window, order, counts, and a no-leak check against a seeded transcript, diff, path and checkout).
- **Console:** `engineer.spec.ts` (4 tests); the full console e2e suite passed (207), with `tsc` and `eslint` clean.
- **Postgres:** `tests/load/test_engineer_operator_read_postgres.py` is written but **not run here** (no Docker on this machine).

Known limits:
- Migration `0050` adds `ix_aura_engineer_runs_created` on `(created_at, id)` for the cross-user window. Before it, the only index was `(user_id, created_at)` and the window scanned the table. Neither the migration's round trip nor the load test's index check has run on a real Postgres here (no Docker).
- User ids, not emails, are shown.

Engineer-adjacent calls that were already there: the cloud-retention card (`/admin/cloud-retention`, super-admin) and the audit log (`/admin/audit`).

### aura_hostd

**Sound, verified by reading the code and by the suite:**
- Transport refuses anything but https/wss, except on loopback.
- The token is stored `chmod 600` and written atomically.
- Containment resolves links and junctions and refuses root, drive or UNC roots.
- The environment is allowlisted and the working directory is pinned.
- The process tree is killed on timeout or cancel, and output is capped.
- The untrusted tier blocks shell metacharacters.
- `git push` is always queued for approval.
- Approval is re-fingerprinted after the wait.
- The control server is loopback-only, checks the Host header and compares its token in constant time.

**Fixed:** ENG-D01, ENG-D03 and ENG-D07. ENG-D02 was suspected but disproved, and is now pinned by a test.

**Owner decisions:** ENG-D04, D05 and D06 (P1) were decided on 2026-12-10 (OD-3, OD-4, OD-5) and fixed. See §7.

## 5. Functional assessment (workflows)

| # | Workflow | Result | Evidence and limits |
|---|---|---|---|
| 1 | Activation and consent | PASS (local) | Kernel refuses before planning, and the provider is never called (`test_engineer_consent`). Revoke means a re-refusal. The new test proves a refused resume no longer burns the approval. |
| 2 | Local machine connection | PASS (units); UNVERIFIABLE live | Daemon suite (pairing, 4401 stop, reconnect, revocation re-derived per RPC). No real daemon reached production here. |
| 3 | Project and repository access | PASS (units) | Containment and boundary suites; ENG-D01 closes secret reads in untrusted folders. |
| 4 | Planning | PASS (units) | `test_agentic_loop`, budgets. No real model run. |
| 5 | Tool execution | PASS (units) | §6.2; each tool goes through `ToolRegistry.execute` (schema, then policy, then confirmation). |
| 6 | File and code operations | PASS (units) | `test_sandbox_file_ops`, daemon `file_ops_test` (+2 new). |
| 7 | Human approval | PASS (units) | See §6.3. |
| 8 | Server workspace execution | **UNVERIFIABLE** | Docker unavailable here; no VPS; GAP-025 open. |
| 9 | Run history and recovery | PASS after ENG-B04 | A non-zero exit is now FAILED; history is owner-scoped. |
| 10 | End to end | **NOT RUN** | No authenticated live turn, no device. |

### 6.2 Tools

Every Engineer tool is declared in `tools/coding.py` with `required_capability="engineer_agent"`. The tools and their gating:

**Side-effecting and workspace-local.** These run free inside the workspace in a clean turn, and the daemon still applies its own tiers:
- `write_file`, `write_files`, `edit_file`, `delete_file`, `rename_file`, `undo_file_change`;
- `run_command`;
- `git_commit`, `git_checkout_branch`;
- `open_workspace`, `workspace_snapshot`.

**Side-effecting, always confirmed:**
- `git_push`, `workspace_restore`, `destroy_workspace`, `clone_repository`;
- `github_create_branch`, `github_commit_files`, `github_create_draft_pull_request`.

**Read-only:**
- `git_diff`, `git_status`;
- `list_workspaces`, `list_workspace_snapshots`;
- `github_list_*`, `github_get_*`.

**Others held by the persona:**
- the analysis tools;
- `open_exec` tools (off by default; confirmed per call);
- the ops deploy tools (side-effecting).

Schema validation and policy (capability, taint, sensitivity) happen in `ToolRegistry.execute` for every call (`tools/registry.py`). Per-tool success and failure paths are covered at unit level. The live behaviour of the Docker and Railway runners is not.

### 6.3 Confirmation scenarios

| Scenario | Result |
|---|---|
| Read-only call | Runs with no confirmation |
| Write inside the workspace | Free in a clean turn (ADR-014); the daemon queues it in an untrusted folder |
| Side-effecting call or `git_push` | Held; approval is bound to the call digest |
| Tainted or quarantined turn | `workspace_local` tools become gated when host-routed (`policy.py`); taint survives into later turns via history (KAN-101) |
| Expired approval | Server refuses; the client card now flips at expiry (ENG-C04) |
| Rejected approval | Not executed. A reject the server did not take is now reported to the person (ENG-C05) |
| Repeated approval | One use; a second claim is refused |
| Approval after consent was withdrawn | Refused **without** spending the approval (ENG-B02) |
| Resume after reconnect | Approval ids survive; daemon approvals are cancelled when the connection drops |

## 6. UI/UX assessment

**Navigation:**
- Engineer is reachable from the persona picker, settings and the command palette.
- The home page has a 14-item overflow menu. That is a lot for one menu, so grouping is recommended (P3, not changed).

**Explaining planning versus doing:**
- Plans arrive in a review card (approve, revise or reject).
- Execution shows in the step log, with each step's state.
- Held calls show a per-tool card with its headline, risk chips and details.
- **The card now states when the action runs on the user's computer** (ENG-C02): "Runs on your computer, in C:\code\shop".
  - That is certain only together with ENG-B05: a call with a desktop folder runs there or is refused.
  - For a turn with no folder the card says nothing. The backend's composite runner still sends such a call to the user's computer whenever any daemon of theirs is connected, so the client cannot tell.
  - The "Runs on AURA's server" wording is built and tested, ready for when the backend states the location per held call (recommended: a `runs_on` field from `describe_pending_call`).

**Confirmation content:**
- The card shows the tool, its arguments, a diff or file preview, its risk, its expiry, and now its location.
- **Not shown: reversibility.** The backend does not say whether a call can be undone. Recommended as a backend `describe_pending_call` field (P3).

**Platform honesty:**
- Web: the daemon is replaced by a notice.
- Phones: the same notice is now shown, worded for a phone (ENG-C03, Arabic included).
- Cloud: the server decides, and the client says "not yet" when the server cannot.

**Accessibility:**
- All `IconButton`s in the Engineer screens have tooltips.
- Open issues are ENG-C06.
- Not checked with a real screen reader (headless host).

**Admin UX:** the Engineer page (ENG-A01, built 2026-12-09): read-only, metadata only.

**Not verified (no device or display used):**
- rendering on real Android, iOS, macOS or Windows;
- RTL layout beyond widget tests;
- performance.

## 7. Security assessment

### 7.1 Threat model, in short

| Actor | Can |
|---|---|
| Malicious repository or document | Text in the agent's context |
| Malicious or compromised backend | Daemon RPCs |
| Another AURA user | Their own token and any client-supplied headers |
| Hostile model output | Tool arguments |

The assets are:
- the user's machine and files;
- server checkouts;
- GitHub tokens;
- the confirmation plane;
- other users' data.

### 7.2 Findings

| ID | Severity | Finding | Status |
|---|---|---|---|
| ENG-B05 | P1 | A desktop-targeted turn silently runs on a server scratch sandbox (wrong place, false success) | **Fixed** |
| ENG-D04 | P1 | A trusted folder is full code execution as the user. "Outside the folder" approval goes by spelling (`sh -c "…"`, a bare `cd`, `curl … \| bash` are allowed) | **Fixed** (OD-3, 2026-12-10). In a trusted folder, code run from a string waits for approval: `sh`/`bash -c`, `eval`, interpreter one-liners, `pwsh -Command`, `cmd /c`, a pipe into a shell or interpreter, and `aura_hostd` itself. The trust description says so. A script file in the folder still runs as the user; that is what trusting means |
| ENG-D05 | P1 | With remote control on, the backend's `confirmed: true` is trusted. `remote_local_approval` defaults to off, so a compromised backend can write in any granted root, untrusted ones included | **Fixed** (OD-4, 2026-12-10). A remote write, edit, delete, rename or command in an untrusted folder is also approved on the computer, whatever the backend asserts. Trusted folders keep the switch |
| ENG-D06 | P1 | A trusted-folder command can read `control.json` (port and bearer token) and approve its own queued actions, or grant and trust roots | **Fixed** (OD-5, 2026-12-10). A per-launch operator secret, never on disk, goes to the app over the daemon's stdout. Approvals, `/roots`, the remote switches, `/pair/start`, `/git/push` and `/git/publish` require it. **Limits:** a daemon started from a terminal cannot be driven for those actions from the app. Code that can read another same-user process's memory (Windows `ReadProcessMemory`; Linux without Yama ptrace restrictions) can still find it |
| ENG-B03 | P2 | Sandbox handle cache keyed by a header-suppliable correlation id (cross-user handle) | **Fixed** |
| ENG-B01 | P2 | Another user's repository name in eviction notes (HTTP and model output) | **Fixed** |
| OD-1 | P2 | A full shared Docker host deleted the least recently used workspace of *anyone* | **Fixed** (2026-12-10). Only the opener's own oldest workspace may go; with none of theirs, the open is refused. One person keeps at most `max_workspaces − 1` there, so nobody can hold every slot |
| ENG-D01 | P2 | Untrusted folder: `cat .env`, `head id_rsa`, `grep -r KEY .` ran without approval | **Fixed** |
| ENG-B06 | P2 | `git_diff` of secret files is stored in the run ledger and returned by `/engineering/runs` | **Fixed** |
| ENG-D07 | P2 | The root denylist is exact-match. `~/.ssh`, `~/.aws` or the daemon's own config dir can be granted, exposing the device token | **Fixed**: protected trees are refused as roots (equal, inside or containing), and `requireContained` refuses any path resolving into one, which also covers older stored grants |
| ENG-B07 | P3 | Taint ordering treats host-routed workspace-local tools as ungated | **Fixed** |
| ENG-D03 | P3 | `base_branch` was passed positionally to git | **Fixed** |
| D-P3s | P3 | Token in argv for `auth set-token`; macOS case folding; FIFO read can block; no local unpair command; orphaned commands up to 15 minutes | **Fixed** 2026-12-10. `set-token -` (or no token) reads stdin, and argv still works with a warning. Denylist and credential-tree checks fold case, which can only refuse more. Containment stays exact. Reads and write snapshots refuse anything but a regular file (`not_a_regular_file`). `auth unpair` clears the local token (server revoke stays in the app's device list). Orphaned commands still run on purpose (decision of 2026-12-01), and the Host panel now has a Stop button (`POST /commands/orphaned/stop`). The POSIX-only tests (mkfifo, `sh`) ran only in Host Daemon CI, not on the Windows machine this was written on |
| ENG-B10 | P3 | History from an episodic store without `history_snapshot` loaded as untainted | **Fixed** (fails closed when non-empty) |

### 7.3 Trust-channel issue (required check)

**Verified fixed in code.** The checks, against what each one shows:

| Check | Evidence |
|---|---|
| The summary rides on DATA | `context/engine.py:576-592` puts it on `TrustChannel.DATA`, with provenance `episodic_summary` |
| It is fenced even inside the system-role history message | `domain/context.py::render` fences every non-SYSTEM item with the turn nonce |
| Taint is stored per message | `memory/session.py` stores `tainted` on each message written by a tainted turn |
| Taint is sticky in the summary | `SessionState.summary_tainted` stays set once a tainted message is folded in |
| Loaded taint reaches the next turn | `kernel.py` `load_history()` returns `history_snapshot(...).tainted`, ORed into the turn's taint at `kernel.py:810` and `:1228`, so a later turn's side-effecting tool still needs confirmation |
| Tests exist and pass | `tests/unit/test_history_summary_taint.py`, `tests/logic_invariants/test_checkpoint_taint.py`, both run here (§9) |

**ENG-B10 (P3, fixed 2026-12-10).** If an episodic store had no `history_snapshot`, history loaded as untainted. The only implementation (`memory/session.py`) has it, so no production path was affected. The kernel now treats non-empty history from such a store as tainted. Empty history stays clean. `test_history_summary_taint.py::TestUnknownProvenance` (2 tests; the fail-closed one is red on `HEAD`).

### 7.4 Isolation

**Cross-user isolation on runs, workspaces and approvals.** Every read and claim is owner-scoped, and a stranger gets 404 (`security/test_workspace_boundaries`, `integration/test_workspace_isolation`). The cache key fix closes the one gap found.

**Server workspace network isolation.** Pinned in the compose files and checked by unit parity tests. Not shown live.

## 8. API and integration assessment

**Revision and post_hoc frames.** The kernel's stream frames are recorded verbatim into cloud run logs (`kernel/turn_runner.py`).
- The main chat consumer was already correct.
- The cloud consumer was not (ENG-C01). It is now fixed, and three tests pin it.

**The approval contract:**
- The client sends `approval_ids` on `/chat/stream`.
- The server answers with `pending_tool_calls[{call_id, tool, arguments, diff_preview, approval_id, headline…}]`.
- The client models them as `PendingToolCall` (`turn_meta.dart`). The fields match.

**The location shown is derived on the client**, from the held turn's `workspaceRoot`, which the desktop app sent. That is accurate only together with ENG-B05: a call with a desktop folder can no longer run anywhere but that desktop.

**Console.** Every `/admin/*` route it calls exists, and the fields match (agent report, §4).

**Daemon RPCs.** These are `read_file`, `write_file`, `write_files`, `delete_file`, `rename_file`, `init_git`, `list_roots`, `run`, `cancel` and the git verbs. They are dispatched in `rpc_client.dart` and matched by `HostAgentSandboxRunner`.

**Not verified:**
- compatibility of older installed clients with this change (it is additive);
- a real WebSocket through Railway.

## 9. Testing results

Every command ran on this Windows host, from this worktree, except where marked.

| Suite | Command | Result |
|---|---|---|
| Daemon, analyze | `cd aura_hostd; dart analyze --fatal-infos` | **No issues** (before and after the changes) |
| Daemon, full | `dart test -j 2` | **711 passed, 0 failed** (after the ENG-D07 change, 2026-12-09; it was 706 before it) |
| Daemon, changed files | `dart test -j 1 test/command_policy_test.dart test/file_ops_test.dart test/git_service_test.dart` | First run: 1 failure, my own new test's matcher (ENG-D02 was disproved). Fixed and included in the full run above |
| Client, touched files | `flutter test --concurrency=1` over `cloud_session_page_test`, `web_capabilities_test`, `web_daemon_notice_test`, `host_daemon_trust_label_test`, `remote_control_toggle_test`, `repair_flow_test` | **50 passed, 0 failed** |
| Client, red before the fix | `flutter test test/features/engineering/cloud_session_page_test.dart` (fix not yet applied) | 2 new tests failed as expected (revision, post_hoc); 11 passed |
| Client, card and approval tests | `flutter test --concurrency=1` over the six files above + `engineer_confirmation_card_test`, `features/chat/engineer_approval_gate_test` | **88 passed, 0 failed** (after the last edit) |
| Client, analyze | `flutter analyze` on the 13 changed Dart files, then on the 6 files ENG-C05 touched | **No issues found** (both) |
| Client, ENG-C06 | `flutter test --concurrency=1` over `engineer_confirmation_card_test`, `engineer_desktop_bar_test`, `engineer_session_page_test`, `engineer_session_notice_test`, `l10n/engineer_arabic_test` | **82 passed, 0 failed** |
| Backend, ENG-B07/B08 and the secret rule | `pytest` over `security/test_concurrent_taint`, `test_host_routed_policy`, `test_workspace_local_policy`, `test_agentic_loop`, `test_engineer_consent`, `test_usage_and_run_history`, `test_engineer_output_secrets`, `test_engineer_runs` | All pass. `test_cloud_session_files` has the same 8 failures on `HEAD` and here (Windows-only) |
| Client, ENG-C05 | `flutter test --concurrency=1` over `engineer_confirmation_card_test`, `chat_confirmation_binding_test`, `features/chat/server_approvals_test`, `chat_robustness_test`, `features/chat/engineer_approval_gate_test` | **73 passed, 0 failed** |
| Backend, ENG-B06 | `pytest` over `test_engineer_output_secrets`, `test_engineer_runs`, `test_remote_control` | All new tests pass. 1 failure, which also fails on `HEAD` (Windows `O_DIRECTORY`). The new ledger test fails on `HEAD` |
| Backend, changed areas | `pytest` over `test_engineer_consent`, `test_workspace_manager`, `test_engineer_runs`, `test_confirmation_binding`, `test_history_summary_taint`, `logic_invariants/test_checkpoint_taint` | **108 passed, 3 failed** |
| Backend, the 3 failures on unmodified `HEAD` | same file, in a clean worktree at `1b7a8ac5` | **The same 3 fail**: `os.O_DIRECTORY` and `/proc/meminfo` do not exist on Windows. Pre-existing and Windows-local |
| Backend, broad Engineer set | `pytest` over 32 Engineer unit files, 3 integration files, `tests/security`, and 4 architecture files (§9.1) | 1719 passed, 33 failed, 58 errors, 10 skipped. **Every failure and error also fails on unmodified `HEAD`** (§9.1) |
| Backend, new tests red/green | the 9 new or changed tests, on this tree and then on `HEAD` with the same test files | This tree: **9 passed**. `HEAD`: **6 failed** (one per fix), 3 control cases passed |
| Backend, first baseline attempt | about 75 Engineer files plus `security` and `logic_invariants` | **Stopped at 5%.** About 5 hours projected here, and it starved memory. Replaced by the scoped runs above |
| Console | not run | No console code changed. Its last recorded CI run was green (Admin CI #3). `tsc`, `lint`, `build` and e2e were not run here because of the memory limit |
| Live | `GET https://api.aureon-ai.tech/health/ready` | 200, `environment: production`, providers `hosted1`, `claude1`, `hosted2` healthy. `GET /api/v3/agents` gave 401 (no token). **No Engineer turn verified live** |
| Server workspaces | `deploy/scripts/verify-engineer-workspaces.sh` | **Not run.** No Docker engine here and no VPS (removed 2026-12-05). GAP-025 stays open |
| Legacy `unittest` | not run | Not affected by these changes; unchanged since the last recorded run |

### 9.1 Backend comparison against `HEAD`

1. **The broad run.** 91 failing ids came out of it.
2. **The same ids, both trees.** Each id was re-run on a clean worktree at `1b7a8ac5` and on this tree: 32 failed, 1 passed and 58 errors on each. The only differences:
   - `test_a_pubspec_exists_to_scan` fails only from a checkout under `.claude/` (a known location artefact; it passes from `E:ura_audit_tmpase`);
   - the rewritten composite test now passes on this tree.
3. **Root causes, all Windows-only:**
   - `os.O_DIRECTORY` is missing on Windows (the in-memory and Docker sandbox file operations);
   - `deploy/sandbox-broker/broker.py` requires a POSIX absolute path (all 58 errors);
   - a `chmod` permission check;
   - `/proc/meminfo`.

   Production runs Linux, where these tests are expected to pass. **They have not been run on Linux here.** The first CI run on the PR is the check.
4. **The touched files.** These are run whole on both trees: the 15 test files touched or closest to the changes.
   - `HEAD`: 50 failed, 315 passed.
   - This tree: 49 failed, 324 passed (9 more tests).
   - **No test fails on this tree that passes on `HEAD`.** The one difference is the composite test this change fixes.
   - The remaining failures have the Windows-only causes above.

## 10. Issue register

| ID | Sev | Component | Issue | Evidence | Impact | Root cause | Fix | Verification |
|---|---|---|---|---|---|---|---|---|
| ENG-B05 | P1 | backend | A desktop-folder turn ran on the server fallback | `adapters/host_agent.py` `CompositeSandboxRunner.create_task` | False success; the user's files are untouched | Fallback checked only "any daemon connected" | Refuse when `workspace_root` or `host_device_id` is set and no daemon is connected | `test_host_agent.py` (pinned test updated + 1 new) |
| ENG-C01 | P1 | client | The cloud page ignored `revision` and appended `post_hoc` errors | `cloud_session_page.dart::_apply` | A redacted or withheld answer stays visible | Only `token` and `error` were handled | Replace on revision; withheld notice on post_hoc | `cloud_session_page_test.dart`: 3 new, red then green |
| ENG-C02 | P1 | client | The approval card did not say where it runs | `engineer_confirmation_card.dart` | Users approve without knowing whose machine | Not modelled | **Partial.** `ApprovalRunsOn` is shown when the turn carries a desktop folder. A no-folder turn shows nothing until the backend reports the location | card tests (3 new) |
| ENG-D04 | P1 | daemon | A trusted folder is not contained; outside-checks go by spelling | agent probe (deleted); `command_policy.dart:434-437,947-971` | Arbitrary code in a trusted folder | Trusted tier only guards destructive verbs and path spellings | OD-3 | — |
| ENG-D05 | P1 | daemon | Backend-asserted `confirmed` is trusted for remote tasks | `task_handler.dart:233-234,369-376`; `config.dart:26` | A compromised backend can write in untrusted roots | Default `remote_local_approval=false` | OD-4 | — |
| ENG-D06 | P1 | daemon | The control token is readable by agent commands | `control_server.dart:169-171,580` | Self-approval, root grants | Token in a user-readable file | OD-5 | — |
| ENG-X01 | P0 (release) | infra | Phase J has no runtime evidence | GAP-025; no report in `docs/reports/` | Path B unproven | No environment | Run the script on a Docker host | — |
| ENG-X02 | P1 (release) | product | No live Engineer turn verified | live health only | Unknown production behaviour | No token or device here | Owner-run E2E (§12) | — |
| ENG-B01 | P2 | backend | Eviction note named another user's repository | `tools/workspaces.py` `_make_room_to_*` | Disclosure across users | Notes used `victim.repo` | `_seen_by()` | `test_workspace_manager.py` (2 new) |
| ENG-B02 | P2 | backend | Consent checked after the approval was spent | `kernel.py` `_run_turn` / `stream` order | Lost held calls | Check placed after `claim` | Check against the held persona before claim | `test_engineer_consent.py` (1 new) |
| ENG-B03 | P2 | backend | Handle cache keyed by correlation id only | `tools/coding.py::_SandboxSessionCache` | Cross-user handle if the id is known | Key omitted the user | Key `(user, correlation)` | `test_engineer_tools.py` (1 new) |
| ENG-D01 | P2 | daemon | Untrusted tier printed secret files | `command_policy.dart` allowlist | Secrets to backend and model | `isSecretFile` only in `read_file` | Named and scanned secret check for content readers → approval | `command_policy_test.dart` (4 new) |
| ENG-C03 | P2 | client | Daemon UI on phones | `web_capabilities.dart` | A non-working UI that looks functional | Gate was web-only | Desktop-platform gate + phone wording | `web_capabilities_test`, `web_daemon_notice_test` |
| ENG-C04 | P2 | client | Expiry computed once per build | `engineer_confirmation_card.dart:159` | Enabled Approve after expiry | No rebuild | Timer at `expiresAt` | card test (1 new) |
| ENG-C05 | P2 | client | Silent reject failure (the "deselected calls dropped" half was a false positive) | `chat_repository.dart` `rejectPendingCalls`, `rejectServerHeld` | Calls stay approvable elsewhere without the person knowing | Failures only reached `debugPrint` | `_refuseOnServer` returns whether it was delivered (404 and 409 count as delivered); the card and the server-approvals banner show an error | `chat_confirmation_binding_test` (3 asserts), card tests (2 new) |
| ENG-B06 | P2 | backend | Secret diffs in the ledger | `domain/engineer_output.py` `run_detail`, `kernel._record_engineer_runs` | Secret exposure in history | `path=None` for `git_diff`, so the guard never fired | `withhold_secret_diffs()` drops a secret file's hunks per file, keeps its header | `test_engineer_output_secrets.py` (6 new), `test_engineer_runs.py` (1 new; red on `HEAD`) |
| ENG-D07 | P2 | daemon | Root denylist exact-match | `containment.dart` | Device token exposure if `~/.config` is granted | Exact match | `defaultProtectedTrees()`; refused in `addRoot` and `requireContained` | `containment_test.dart` (5 new) |
| ENG-A01 | P2 | admin | No Engineer operator view | agent survey | Ops blind without SQL | No admin routes | `GET /admin/engineer/activity` + console `/engineer` page, metadata only, audited | `test_admin_engineer_activity.py` (7), `engineer.spec.ts` (4); Postgres load test not run |
| ENG-B04 | P3 | backend | Failed commands recorded as succeeded | `kernel._record_engineer_runs` | Misleading history | `report.ok` ignores the exit code | `_failed_exit(blocks)` | `test_engineer_runs.py` (3 parametrized) |
| ENG-D03 | P3 | daemon | `base_branch` option injection | `git_service.dart` `createWorktree` | git option injection | Positional argument | Refuse empty or `-`-prefixed | `git_service_test.dart` (1 new) |
| ENG-B07 | P3 | backend | Taint ordering skips host-routed workspace-local tools | `execution/engine.py::_taint_ordered` | Low | The engine could not tell host routing | `ToolRegistry.runs_on_user_machine`; the engine treats such writes as gated | `security/test_concurrent_taint.py` (1 new; red on `HEAD`); the pinned server-side test is unchanged |
| ENG-B08 | P3 | backend | Consent changes unaudited; `/engineering/runs` not rate-limited | `api/v3.py` | Audit gap | — | Audit rows for consent changes; service-key refusal and `read` rate limit on the list | `test_engineer_consent.py` (2 new) |
| ENG-C06 | P3 | client | Tap targets under 48 dp; colour-only risk | `engineer_session_page.dart`, `engineer_desktop_bar.dart`, card `_RiskChip` | Accessibility | — | Standard density; level icon and spoken level | card test (1 new) |
| ENG-B10 | P3 | backend | History of unknown provenance loaded as clean | `kernel.py` `load_history` | A store without taint reporting could carry an injection past ADR-006 | The fallback returned `tainted=False` | Non-empty history from such a store is tainted | `test_history_summary_taint.py` (2 new) |
| ENG-B09 | P3 | backend | A spent approval could be claimed again after an hour | `execution/confirmations.py::_take` | Replay of an approval, only after a failed cache delete | Claim key TTL was the default hour; background holds last longer | Claim key lives as long as the record's stored TTL | `test_confirmation_binding.py` (3 parametrized) |
| ENG-C07 | P3 | client | Run history used raw `SnackBar` | `run_history_page.dart` | Consistency; failures not styled as errors | — | `AuraSnackbar.showOn`, error kind for failures | `agent_stop_all_test.dart` (assertions added) |
| ENG-D02 | — | daemon | Suspected write race after approval | — | — | **Disproved**: `_awaitWriteApproval` re-checks containment | none | `file_ops_test.dart` pins it (2 new) |
| ENG-T01 | — | docs | Trust-channel gap documented as open | `03-turn-pipeline.md` | Misleading doc | Code fixed (KAN-101), doc not | Doc corrected | §7.3 |

## 11. Remediation record

All changes are uncommitted in this worktree.

**Backend:**
- `aura_core/adapters/host_agent.py`: ENG-B05.
- `aura_core/kernel/kernel.py`: ENG-B02 (consent before claim) and ENG-B04 (`_failed_exit`).
- `aura_core/tools/workspaces.py`: ENG-B01 (`_seen_by`, `for_user`).
- `aura_core/tools/coding.py`: ENG-B03 (cache key).
- Tests:
  - `test_host_agent.py`: 1 updated, 1 new.
  - `test_engineer_consent.py`: +1.
  - `test_workspace_manager.py`: +2.
  - `test_engineer_runs.py`: +3, including a `run_command` spec in the fake registry.
  - `test_engineer_tools.py`: +1.

**Client:**
- `lib/features/engineering/presentation/cloud_session_page.dart`: ENG-C01.
- `lib/features/chat/presentation/widgets/engineer_confirmation_card.dart`: ENG-C02 (`ApprovalRunsOn`) and ENG-C04 (expiry timer).
- `lib/features/chat/presentation/widgets/message_bubble.dart`: passes `runsOn`.
- ENG-C03:
  - `lib/core/platform/web_capabilities.dart`;
  - `.../host_daemon_page.dart` (`platform` parameter);
  - `.../web_daemon_notice.dart` (`phone`).
- `lib/l10n/app_en.arb` and `app_ar.arb`: 3 new strings, plus the regenerated `lib/l10n/generated/*`.
- Tests:
  - `cloud_session_page_test`: +3.
  - `engineer_confirmation_card_test`: +4.
  - `web_capabilities_test`: rewritten for platforms.
  - `web_daemon_notice_test`: +1.
  - Three daemon-page tests now pass a desktop platform.

**Daemon:**
- `lib/src/command_policy.dart`: ENG-D01.
- `lib/src/git_service.dart`: ENG-D03.
- Tests:
  - `command_policy_test.dart`: +4.
  - `file_ops_test.dart`: +2.
  - `git_service_test.dart`: +1.

**Docs:**
- `docs/architecture/diagrams/03-turn-pipeline.md`: §3.3 corrected.
- `docs/architecture/diagrams/05-engineer-agent.md`: routing rule added.
- This report.

**No architecture boundary changed.** There is no new dependency, migration or public API removal. The one behaviour change a caller can see is ENG-B05: a desktop-folder turn with no daemon now fails with a clear `SandboxError` instead of running on the server.

## 12. Readiness scorecard

The scores reflect evidence gathered here, not confidence.

| Area | Score | Evidence | Remaining |
|---|---|---|---|
| Backend architecture | 85 | Fitness tests (§9), code review | ENG-B07 |
| Engineer functionality | 55 | Unit and integration tests only | No live turn (X02) |
| Tool execution | 65 | `ToolRegistry` path, unit tests | Live runners unverified |
| Local execution | 60 | Daemon 706 passed; routing fixed | D04–D07, no real-device E2E |
| Server workspaces | 20 | Units only | GAP-025, OD-1 |
| Security | 62 | Fixes B01–B08, D01, D03, D07 | D04–D06 (P1) |
| API integration | 70 | Contracts traced; C01 fixed | No live WS/SSE |
| Flutter UX | 72 | Widget tests | No device run or screen reader |
| Admin UX | 55 | Engineer page with mock-gateway e2e | Not live; Postgres read not run |
| Host daemon | 72 | Full suite green (711) | D04–D06 |
| Reliability | 45 | Budgets, cancellation, refusals tested | No fault injection against real infrastructure |
| Test coverage | 70 | Broad unit coverage, new regression tests | No E2E |
| Deployment readiness | 30 | Live health 200 | Phase J, CI gaps (CB-44), `main` unprotected |

## 13. Final readiness decision

**NOT READY**, for these blockers:

1. **ENG-X01 (P0):** run `deploy/scripts/verify-engineer-workspaces.sh` on a Docker host and commit its report, or keep `AURA_SANDBOX_ENABLED` off and say the server path is not offered.
2. **ENG-X02:** one owner-run end-to-end on production with a real account and a paired daemon. It must cover consent, a read, an approved write in an untrusted folder, a rejected `git_push`, daemon disconnect mid-turn, and run history.
3. **ENG-D04, D05 and D06:** decide them (below). Until then, recommend that users keep folders **untrusted** and leave remote control off.

**Owner decisions** (all decided by the owner on 2026-12-10 and built the same day, PR #486):
- **OD-1:** Refuse. Another user's workspace is never deleted for space, and one person keeps at most all but one slot.
- **OD-3:** Hold code run from a string, even in a trusted folder. The trust prompt says a trusted folder runs as you.
- **OD-4:** Local approval is always on for remote actions in untrusted folders.
- **OD-5:** A per-launch secret on the daemon's stdout gates approve, grant, trust, the remote switches, pairing and push.

These are built and tested in units only. A run on a real desktop is still owed: the app starting the daemon, approving a held action and trusting a folder. So is a Linux/macOS run of the POSIX-only daemon tests, which Host Daemon CI does.

No non-blocking work is left from this audit: ENG-A01, ENG-B09 and ENG-C07 were done on 2026-12-09. ENG-A01 still owes a run of its Postgres load test and a look at the page against the live gateway.
