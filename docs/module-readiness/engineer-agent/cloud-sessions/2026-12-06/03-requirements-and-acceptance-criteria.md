# 03 Requirements and acceptance criteria

Sources: D1-D4 (user, this run), phone spec (PS), IDE spec (IS), Railway plan (RP), ADR-006/011/013/014. "R" = recommendation not yet approved. Release class: **B** = blocks release, **GA** = needed before general availability, **L** = later.

## Journeys

**J1 Start.** Eligible person opens New session, picks Cloud, picks a GitHub repo (or connects GitHub), accepts the cloud consent once, types a first message, Start. A cloud session record exists, bound to that repo; the turn runs in that repo's workspace.
**J2 Follow.** Any signed-in device of the owner can watch the session, reply, stop and approve. Closing the app or locking the phone does not stop the turn.
**J3 Approve.** The turn pauses for a held action; workspace is saved, sandbox released; the person approves up to 24 h later; sandbox restored; exactly the approved call runs.
**J4 Review.** Changed files list, per-file diff, full file, undo (PS 6.4), read from the cloud workspace.
**J5 End.** Session finishes, fails, is stopped or goes 30 days idle; records, workspace and checkpoints are deleted per D4 and erasure.
**Failure paths:** no entitlement; cloud off; GitHub not connected; consent missing; hours used up; no capacity; checkpoint lost; repo already has an open session; stop during boot; broker down.

## State model (cloud session)

`created -> running -> {waiting_approval, done, failed, stopped}`; `waiting_approval -> running` (approve, deny or ask-to-change) or `-> expired` after 24 h; `done|failed|stopped -> running` on a new message (one turn at a time); any state `-> deleted` at 30 days idle, on user delete or on erasure. A message sent while `running` is refused and its text kept (PS 6.3). "Waiting at the computer" does not exist for cloud sessions.

## Requirements

### Business rules
* **BR-001 (B)** A cloud session MUST be bound to exactly one GitHub repository for its life. *Src PS 6.2.* AC: the record stores owner and repo; a turn for the session always opens that repo's workspace and never "the most recent" or `(scratch)`.
* **BR-002 (B)** At most one open (non-deleted, non-archived) cloud session per (owner, repository) MUST exist; creating a second offers the existing one. *Src PS call 13.* AC: concurrent creates yield one record and one "open existing" answer (database constraint, not only a check).
* **BR-003 (B)** Cloud sessions MUST be available to staff roles with the Engineer capability and to customers on plans that include `engineer` (Pro, Team), subject to every gate in BR-004. *Src D2.* AC: matrix tests per role/plan; a Free customer and a downgraded customer are refused server-side.
* **BR-004 (B)** Creating a session MUST refuse, with a distinct error code each, when: sandbox/cloud off; no entitlement; GitHub not connected; cloud consent not on record; hours allowance or platform cap exhausted; no capacity. *Src RP contract.* AC: one test per code; the client shows each as words, never a dead button.
* **BR-005 (B)** Work meant for a computer MUST never move to the cloud silently, and the reverse. *Src IS 4.6, RP 8.* AC: a cloud session never reaches a paired computer, including through the "most recently connected computer" default.
* **BR-006 (GA)** Each plan has a monthly sandbox-hour allowance (setting, starting at 20 per seat; Team pooled) plus a platform cap; an in-flight command finishes, the next is refused. *Src RP defaults (A2).* AC: metering counts from boot to destroy; a refusal names the reason and when it resets.

### Functional
* **FR-001 (B)** A turn MUST be server-run: it continues if the device disconnects, and a returning device follows the same turn. Stop is an explicit request, never a disconnect. *Src PS P5, IS 4.6.* AC: kill the client connection mid-turn; the turn completes; events replay from the last seq.
* **FR-002 (B)** One turn runs at a time per session; a send while busy is refused and the text is kept. AC: concurrent sends yield one accepted and one refused.
* **FR-003 (B)** A workspace MUST be saved (checkpointed) when a turn ends or pauses, and the sandbox released. *Src RP 3, D3.* AC: after turn end no sandbox is billed; next turn boots from the checkpoint with files intact.
* **FR-004 (B)** A held approval MUST remain valid 24 h for Engineer sessions (Copilot stays 1 h) and stay bound to the exact call shown. *Src PS P7, ADR-006.* AC: approve at 23 h succeeds; at 25 h reports expired and offers to ask again; a changed argument is refused.
* **FR-005 (B)** On Approve the sandbox MUST be restored from the checkpoint and exactly the approved call run; if the checkpoint is missing the person is told, nothing runs. *Src D3.* AC: delete the checkpoint, approve: explicit "workspace lost" state, no silent empty workspace.
* **FR-006 (GA)** Changed files, per-file diff, full content and Undo MUST read from the cloud workspace; only files the session changed are listed. *Src PS 6.4.* AC: a read-only file is not a link; undo restores the prior content and is itself recorded.
* **FR-007 (GA)** New session sheet: repo picker from `GET /integrations/github/repos`, Connect button when not connected, greyed with a reason for each BR-004 refusal. *Src PS 6.2.* AC: widget tests per state; no operator-only copy remains (D2).
* **FR-008 (GA)** A server-readable availability signal (e.g. an `execution` block on `GET /agents`) tells the client whether cloud is on, consent needed, hours left. *Src RP contract.* AC: the sheet never offers a choice the server will refuse.
* **FR-009 (GA)** Cloud consent: `GET/POST/DELETE /engineering/cloud-consent`, shown once before the first cloud turn, wording approved by the owner. AC: no cloud turn without a consent record; revoking blocks new turns.
* **FR-010 (GA)** Alerts (needs approval, finished, failed) go to all of the person's phones, text without commands or file names. *Src PS 6.7 (built phase 6).* AC: live phone check.
* **FR-011 (GA)** A running session can be stopped from any signed-in device; a stop during boot or save leaves no orphan sandbox. AC: stop at each phase; sandbox count returns to zero.

### Data
* **DATA-001 (B)** Session records (events, text, command output, diffs) MUST be encrypted at rest. *Src D4.* AC: the stored column is not plaintext; key handling documented; rotation noted.
* **DATA-002 (B)** A session and everything attached (events, files, workspace, checkpoints, sandbox) MUST be deleted 30 days after last activity, with the chat, on user delete and on account erasure. *Src D4, RP 9.* AC: purge job test on a clock fixture; erasure test proves the vendor-side checkpoint is deleted; a crash between vendor call and record is reconciled.
* **DATA-003 (B)** Alembic migration with a working `downgrade()`, checked by `tests/load/test_migration_roundtrip_postgres.py`. *Src CLAUDE.md CB-20.*
* **DATA-004 (GA)** Unused workspace deleted 72 h after last use. *Src RP 9.*

### Security
* **SEC-001 (B)** Every cloud route MUST scope by authenticated owner; another person's session/workspace answers as not found. AC: IDOR tests in `tests/security`.
* **SEC-002 (B)** Per-caller server gate replaces the startup refusal; no customer can reach the operator-only or desktop paths, and no customer sees another customer's workspace. *Src D2.* AC: cross-tenant tests; the startup check is changed deliberately with a test that pins the new rule.
* **SEC-003 (B)** The GitHub token MUST never enter the sandbox, argv or the checkout. *Src ADR-013.* AC: existing tests stay green for the cloud transfer path.
* **SEC-004 (B)** Egress allowlist enforced inside the sandbox or the feature stays off. *Src RP 4.* AC: the broker's checks (S1/S2) pass on a real sandbox and the report is committed.
* **SEC-005 (B)** Held actions in a quarantined-context turn stay confirmation-gated; workspace-boundary confirmation unchanged. *Src ADR-006/014.* AC: existing architecture tests unchanged.
* **SEC-006 (GA)** A new file/diff/undo HTTP route is an exception to "no route reads or writes a user's files" (ADR-006/011); it MUST be justified in the ADR and go through the same tool policy and taint rules. AC: ADR accepted before the route; secret paths refused.
* **SEC-007 (GA)** Push validates the branch belongs to the named repository. *Src RP "still missing".*

### Non-functional / integration / UX
* **NFR-001 (B)** Reaper and save-on-turn-end run in production (a worker or equivalent); Railway's 120-minute idle destroy must never lose unsaved changes. AC: kill a turn mid-way; changes survive via the last checkpoint rules stated in the ADR.
* **NFR-002 (GA)** Capacity policy is per person: one person's request MUST NOT save or delete another's workspace. *Src RP "still missing".* AC: two-user test.
* **NFR-003 (GA)** Clone and push of a large repository do not fail on a tool timeout sized for local disk; limits (100 MiB push, whole-repo clone) are stated to the user. AC: a repo above the limit gives a named error.
* **NFR-004 (GA)** Structured logs and a metric for sandbox boot, save, restore, hours and refusals; an alert on orphan sandboxes. 
* **INT-001 (B)** Broker contract (`aura_sandbox_broker`) deployed privately, reachable only on private networking, token >= 32 chars. *Src RP.* AC: verify script run against the real broker, report committed.
* **INT-002 (B)** An Engineer-capable model slot exists on the live target. *Src BACKEND_STATUS COMP-001.*
* **UX-001 (GA)** All new text in `app_en.arb` and `app_ar.arb`; status never by colour alone; RTL check; code stays left-to-right. *Src PS 7.*
* **UX-002 (GA)** The session page shows each state in words: not entitled, GitHub not connected, consent needed, hours used, no capacity, workspace lost, approval expired, remote ended. *Src PS 6.3.*
* **UX-003 (GA)** Opening a cloud session never changes Copilot's open conversation or persona. *Src PS anti-goal.*
* **UX-004 (L)** Web build: same screens; push alerts greyed. *Src PS 7.*
