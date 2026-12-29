# ADR-072 — Cloud sessions: server-run turns, session records, and customer access to the cloud sandbox

**Status:** Accepted 2026-12-06 by the owner (**nothing is built**; acceptance is of the design, not of any code) · **Amends:** ADR-013 (workspaces are now reachable from a bound session), ADR-014 (unchanged rule, new caller), the `AURA_ENGINEER_FOR_CUSTOMERS` startup rule (`config/settings.py`, "phase 1b") · **Reads with:** ADR-006, ADR-011, ADR-013, ADR-014, ADR-029, ADR-060, the Railway sandbox plan (`docs/plans/railway-sandboxes-plan.md`) · **Specs:** `docs/superpowers/specs/2026-12-04-aura-engineer-phone-redesign-design.md` (phase 5) and `2026-12-04-aura-desktop-ide-redesign-design.md` (4.6) · **Readiness:** `docs/module-readiness/engineer-agent/cloud-sessions/2026-12-06/`.

**Provenance.** Decisions 1, 3, 4 and 5 are the owner's answers of 2026-12-06 (D1-D4 in the readiness report) or earlier approved specs. The three Recommendations in decisions 1, 4 and 5 were approved by the owner (D5), and the owner then accepted the author's recommendations for the remaining open items and accepted the ADR (D6), so the items marked **Decided, D6** below are the owner's decisions, taken on the author's recommendation. What stays outside the ADR is listed under "Owner steps"; none of it is a design question.

**Amendment 2026-12-28 (in force once the owner merges it; [plan](../plans/cloud-sessions-launch_plan.md)).** (1) Decision 2 opened cloud sessions to any plan with
the Engineer, which was Pro and Team when it was written; every plan has the Engineer since 2026-12-15. Cloud sessions are now
their own part of a plan (`PlanLimits.cloud_sessions`), Pro and Team only, refused as `cloud_not_in_plan`. (2) The cloud notice
has wording, version `2026-12-28`. (3) The 30-day deletion runs with the sandbox
clean-up job. (4) Held calls are approved from the session's page (KAN-314).

**Amendment 2026-12-29 (in force once the owner merges it; [plan](../plans/code-sessions-one-screen_plan.md)).** Decisions 1 and 4
promised that a device that returns follows the same turn, and that the record holds the session's text. Neither was built:
nothing wrote the conversation. Now a turn stores the person's message when it starts and the reply when it ends (also when its
worker died), in the encrypted payload that is already deleted after 30 days, with the session and on erasure; at most 400 KB, the
oldest going first. `GET /cloud/sessions/{id}` names the running turn. Two writers of one payload take a row lock. Auto mode is
not offered in a cloud session, as decision 1 says.

## Problem

The phone spec promises a session that starts on the phone, is bound to a GitHub repository, runs in a server-side workspace and keeps going when the phone locks. Four things stand in the way, each verified in code on 2026-12-06 at `80478825`:

1. **A turn is tied to its device.** The chat stream is wrapped by `with_keepalive` (`api/v3.py:158,1191`) and cancelled when the sender disconnects.
2. **Nothing records a session against a repository.** `ChatRequest` has no repo or workspace field; the repo a turn uses is an in-memory map keyed by correlation id (`tools/coding.py`, `_WorkspaceResolver`, capped at 2048 entries) that falls back to "the user's most recent workspace", then a scratch directory. Migration `0044` stores sessions only as the IDE publishes them.
3. **Customers and the server sandbox are mutually exclusive at startup** (`settings.py`: `AURA_ENGINEER_FOR_CUSTOMERS` refuses `AURA_SANDBOX_ENABLED`), and no per-request check exists to replace the switch.
4. **Holds expire after one hour for chat turns** (`execution/confirmations.py:72`; the 24-hour value applies only to background tasks, `kernel._hold_window`), and Railway destroys an idle sandbox after 120 minutes.

## Decision

### 1. A cloud session is a server record, and its turns are server-run (owner: D1, spec P5)

A **cloud session** is one server-side record bound for life to one GitHub repository (`owner/name`) and to that repository's workspace for the person. Its turns are **server-run**: they continue when the sending device disconnects, a device that returns follows the same turn by sequence number, and **Stop is an explicit request** from any of the owner's signed-in devices, never a disconnect.

* One turn runs at a time; a send while a turn runs is refused and the text is kept by the client.
* A turn keeps the origin and rules of whoever started or last approved it (IS 4.6). Existing step, time and spend limits bound a turn nobody is watching.
* "Stop all" must still reach every running turn, including server-run ones.
* The kernel stays the only execution path (CLAUDE.md, ADR-006). Server-run changes **who holds the stream**, not what may execute.
* **At most one open session per (owner, repository)**, enforced by a database constraint, not by a check (spec call 13). A second create returns the existing one.
* The record is its own table (**Approved, D5:** not a reuse of `aura_remote_sessions`, whose rows hang off a desktop device link and are cascade-deleted with it). Alembic migration with a working `downgrade()`, covered by `tests/load/test_migration_roundtrip_postgres.py`.
* Status vocabulary extends the IDE's: `running`, `waiting_approval`, `done`, `failed`, `stopped`, `expired`. "Waiting at the computer" does not exist for cloud sessions.
* A cloud session never reaches a paired computer, and desktop work never moves to the cloud silently (IS 4.6, plan decision 8). The cloud/no-code pairing exception in the phone spec section 11 stands: any signed-in device of the owner may follow and approve, under today's confirmation rules; auto-approve does not apply.

### 2. Cloud sessions are open to staff **and** paying customers, gated per request (owner: D2; supersedes spec P6)

Eligibility, checked **on every cloud route**, server-side:

* the caller holds the Engineer capability by role, **or** their plan includes `engineer` (Pro, Team) (the existing `engineer_granted` rule);
* the cloud sandbox is on, and for a customer `AURA_SANDBOX_CUSTOMERS_ENABLED` is on (default off until staff verification passes, plan step 6), or the account is named in `AURA_SANDBOX_TEST_ACCOUNTS` (2026-12-29, default nobody: it waives this line only, for a live test on the website, where every sign-in is a customer's);
* the person has connected **their own** GitHub (per-person OAuth); a shared operator token is never used for a customer;
* the person has accepted the cloud consent notice (the existing Engineer consent still precedes the first turn);
* allowance and capacity remain (decision 6).

Each failure has its own error code, so the client explains it in words: `engineer_not_entitled`, `cloud_unavailable`, `cloud_not_in_plan` (2026-12-28), `github_not_connected`, `cloud_consent_required`, `sandbox_hours_exhausted`, `sandbox_capacity`.

**The startup refusal changes narrowly.** Only the sandbox clause of the `AURA_ENGINEER_FOR_CUSTOMERS` check is replaced by the per-request rules above. Every other refusal stays and is re-tested: no shared GitHub token, MCP off, no `User` in `AURA_ENGINEER_AGENT_ROLES`, side-effect confirmation required, no operator-telemetry tools. A customer's session keeps its existing cap at `User`. The pinned config test is updated deliberately in the same change, not deleted.

Isolation is the point of this ADR's highest-risk change: one customer's repository must never be reachable by another. Required evidence: cross-tenant tests for every cloud route (owner scoping answers "not found" for someone else's session), a two-customer workspace isolation test over the Railway runner, and proof that the GitHub token never enters a sandbox, argv or checkout (ADR-013).

### 3. Held actions: 24 hours, checkpoint-release-restore (owner: D3, spec P7)

* A held action in an **Engineer session** stays valid **24 hours**; Copilot holds stay at one hour. The longer window is applied by the session's kind, not by `task_id`.
* When a turn pauses for approval the workspace is **saved to a checkpoint and the sandbox destroyed**. No sandbox hours accrue while waiting.
* On **Approve** the sandbox is restored from the checkpoint and **exactly the approved call** runs; what is approved stays bound to the call shown (ADR-006). A changed argument is refused.
* If the checkpoint is missing or cannot be restored, **nothing runs**: the session shows a "workspace lost" state in words and offers to start again. It never continues in an empty workspace.
* After 24 hours the hold is `expired`; the person is told and may ask again.
* A save that fails never destroys the sandbox (plan rule). Deny and "tell it what to change" follow the same release.

### 4. Session records: encrypted at rest, 30 days, deleted with everything (owner: D4)

Events, text, command output, diffs and file contents of a cloud session are **encrypted at rest** and **deleted 30 days after last activity**, with the chat, when the person deletes the session, and on **account erasure**, which also deletes the workspace, its checkpoints and any sandbox at the vendor. The workspace's own 72-hour unused expiry (plan decision 9) stays and is shorter than the record's.

* **This is not end-to-end encryption.** The server must read a session to run it, unlike synced chats whose ciphertext it cannot open (ADR-032). The consent notice must say so.
* **Approved, D5:** application-level encryption of the payload columns with a key held outside the database (a deployment secret) and a documented rotation path; the exact key store is the builder's call, recorded in the implementation PR.
* A purge job and an orphan sweeper (a vendor call that succeeded before its record was written) are required; production has no Celery worker or beat today, so the plan must name where they run.

### 5. Changed files, diffs, content and Undo from the cloud workspace (spec 6.4)

**Approved, D5:** an HTTP read of a cloud session's **changed files** is an exception to "no route reads a user's files" (ADR-006/011, BACKEND_STATUS 2026-11-23). The reasons for that rule were about a user's own computer, reachable only through the daemon; a server workspace is the platform's own sandbox holding a checkout the person put there.

* Reads are owner-scoped, list only files the session changed, refuse secret paths (as `/engineering/runs/{id}/file` does), and cap size.
* **Undo** restores a file's prior content. Approved: it executes as a server-side tool call under the session's rules, is recorded in run history, and is **not** a free-form file-write route. It is allowed in a quarantined context under the conditions in the closed decisions below (D6).
* Nothing proxies commands or arbitrary reads to a user's machine; that stays forbidden.

### 6. Allowance, capacity and consent (from the Railway plan, now required for customers)

Monthly sandbox hours per plan (setting, starting at 20 per seat, Team pooled) plus a platform cap; in-flight commands finish, the next is refused. Capacity policy is **per person**: one person's request never saves or deletes another's workspace. Cloud consent is a separate notice, shown once, revocable; `GET/POST/DELETE /engineering/cloud-consent`. These values are the plan's "defaults chosen without asking", not owner decisions, and may change before approval.

### 7. Availability the client can read

`GET /agents` gains an `execution` block (cloud available, consent needed, GitHub connected, hours left) so the new-session sheet offers only what the server will accept. Older apps keep today's behaviour and the server greys what it cannot do for them.

## Alternatives considered

| | Why not |
|---|---|
| **Cloud as an `execution_target` on `/chat` only** (older plan) | Simplest, and turns still die on disconnect, which the spec rejected (approach B). No session identity to enforce one-per-repo or to follow from another device. |
| **Keep the startup refusal** (operator-only, P6) | Safest, but staff and customers cannot share the live Railway service; owner chose to open cloud to Pro/Team (D2). |
| **Keep the sandbox running during an approval wait** | Burns allowance, and Railway destroys an idle sandbox after 120 minutes, so a late approval would hit a dead sandbox. |
| **Reuse `aura_remote_sessions`** | Rows are desktop-device-bound and cascade with the link; a repo-bound session needs a different owner key and lifetime. |
| **Retain until the user deletes** | Customers' code and output would sit on the server indefinitely. |

## Consequences

* The largest change is server-run turns, which touch the kernel's only execution path; the architecture and security suites must stay green, and "stop all" semantics change.
* Moving the customer boundary from a startup switch to per-request checks is the highest-severity change. A mistake exposes one customer's repository to another.
* The server now holds readable customer code and command output for 30 days; the consent text, privacy notices and erasure path must say so before customers are enabled.
* Everything ships **off by default** and the rollback is `AURA_SANDBOX_ENABLED=false` (the desktop Engineer keeps working).
* Sandbox cost is real money; the hours caps are not optional.

## Decisions closed at acceptance (D5, D6)

1. **Approved, D5:** separate table; application-level encryption with a key held outside the database (the exact key store is the builder's call, recorded in the implementation PR); the file-read exception and Undo as a tool call.
2. **Decided, D6: Undo in a quarantined context is allowed.** Undo is a user-initiated tap, restores a file the session itself changed, and is confined to that session's workspace, so ADR-014's `workspace_local` rule applies (no confirmation for work inside the box). It must not touch a file the session did not change, must not undo anything already pushed (the push is the boundary, ADR-014), and is recorded in run history with who asked. A model-chosen Undo is the same tool under the same policy as any other write.
3. **Decided, D6: the sheet chooses cloud or desktop at creation and the choice is fixed for the session.** A person who wants the other starts a new session; nothing moves silently (BR-005). This replaces the Railway plan's per-conversation desktop/cloud switch (decision 8) for Engineer-tab sessions. The plan's `execution_target` field on `/chat` is not built by this ADR.
4. **Decided, D6: the Railway plan's defaults are adopted as settings**, changeable without a code change: 20 sandbox-hours per seat per month; Team pooled across the team with workspaces per person; platform cap 200 hours a month and 20 running at once; staff have no per-person allowance but count towards the platform cap; an allowance that runs out mid-command lets that command finish and refuses the next; a downgrade stops access at once and saved workspaces expire at 72 hours; the Docker runner stays the VPS default and `AURA_SANDBOX_PROVIDER=docker` is unchanged.

**Implementation note (WP-06, built, not proven).** Decision 3 is implemented behind `AURA_APPROVAL_HOLD_ENABLED` (default off) by `tools/approval_holds.py`: the hold window is applied by the resolved persona (Engineer only), the save-and-release happens when the turn ends, Approve restores *before* the confirmation is claimed, and the call-digest binding of ADR-006 is untouched. A missing checkpoint refuses with `workspace_lost` and creates nothing; a failed save leaves the sandbox running. The hold record lives in the `Cache` port (no migration), so restoring from another worker needs the shared cache. No live broker run has happened.

## Owner steps (prerequisites to enabling; not design questions)

* **Consent notice wording** must be written and approved by the owner before any customer is enabled. It is a legal and privacy text, so this ADR does not supply it; it must state that the server can read a session's code and output and keeps it 30 days.
* Railway Pro, the sandbox project and token, and the private broker deployment; GitHub App registration and `AURA_GITHUB_OAUTH_*`; an Engineer-capable model slot on Railway (COMP-001).
* **Where the purge, orphan sweeper and reaper run in production** (production has no Celery worker or beat today). The builder proposes a place in the implementation PR; the requirement is that they run unattended, are idempotent, and are alerted on when they stop.
* `AURA_SANDBOX_CUSTOMERS_ENABLED` stays off until staff verification passes (plan step 6); switching it on is the owner's separate decision.

## Evidence required before "proven"

Per CLAUDE.md, built is not proven. This ADR is satisfied only by: the committed live report of a real broker run (the plan's `verify-railway-sandboxes`, still to be written); a written live check with a real phone (start in cloud, lock the phone mid-turn, receive each alert, approve after a wait, undo, stop); `pytest` and the legacy `unittest` suite; the migration round trip on a real Postgres; the cross-tenant tests above; `flutter analyze` and `flutter test` counts quoted.

## As built: file view and Undo (WP-08)

`api/cloud_session_files.py`, `tools/workspace_changes.py`, `domain/workspace_changes.py`, and the tool `undo_file_change` in `tools/coding.py`. The exception in decision 5 is honoured as worded: owner-scoped, changed files only, secret paths refused, size-capped, no proxy to a user's machine; Undo is a server-side tool call under the session's rules, recorded in run history with who asked, not a free-form write route. Choices the ADR left to the builder:

* **"Changed by the session"** is whatever differs from the branch's merge base with the repository's default branch (working tree, index, commits) plus untracked files. **The boundary Undo restores to is the branch's upstream**, which `git_push` already records in the workspace; with no push it is the merge base (or `HEAD` when there is no remote). So the push is the boundary: a pushed change is shown as `pushed` and refused (`already_pushed`), and an edit made after a push goes back to what was pushed.
* **Reads never start a workspace** (`workspace.state` is `ready`, `asleep` or `no_workspace`); only Undo may wake one, through the same admission a turn uses.
* **Quarantine:** the tool is `workspace_local`, which is what makes Undo work in a quarantined context; its limits (own changed files, never past a push, no secret files) are enforced in the tool itself, so a model-chosen call has the same limits.

