# 04 Gap and risk register

"Evidence" is a file read this run unless marked *(survey)*, meaning reported by a read-only subagent and not re-read by me. Nothing was executed, so these are gaps in implementation, not observed failures.

## P0 Critical (release blockers)

**G-01 Turns die with their device.** Reqs FR-001, FR-002. Evidence: `api/v3.py:158` `with_keepalive`, `:1191`; PS section 3 states cancel-on-disconnect; IS 4.6 "None of this exists". Impact: the feature's stated purpose (work continues with the phone locked) is false. Fix: server-run turn with live state, replay by seq, explicit stop. Verify: disconnect test, live phone lock test.

**G-02 No cloud session record or repo binding.** BR-001, BR-002, DATA-003. Evidence: `ChatRequest` has no repo/workspace field *(survey)*; binding is an in-memory map capped at 2048 (`tools/coding.py:712`) *(survey)*; `0044_remote_control.py` is desktop-only with no repo column. Impact: a turn can run in "the most recent workspace" or `(scratch)`; two sessions can share one checkout. Fix: new table with a unique partial index on open (owner, repo) and a migration with downgrade.

**G-03 No per-caller gate for customers on the sandbox.** BR-003, SEC-001, SEC-002. Evidence: `settings.py:3178-3183` refuses the combination at startup; Engineer is a role capability (`role_capabilities.py`) *(survey)*; no operator concept. Impact: D2 cannot be met without replacing a global switch with per-request authorization, the most security-sensitive item here (a mistake exposes one customer's repo to another). Fix: server-side entitlement check on every cloud route, cross-tenant tests, pinned config rule.

**G-04 The runner that can run on Railway is not cleared to switch on.** SEC-004, INT-001. Evidence: plan header "Do not set `AURA_SANDBOX_PROVIDER=railway` before PR 3"; `execution_target`/`cloud_consent`/`sandbox_hours_exhausted` absent from `aura_core` (grep); runner tested only against a stand-in broker; the spike report is a spike (S6/S7 unmeasured, official SDK unproven) *(survey)*; no deployed broker found; Docker runner needs a socket proxy Railway lacks (`docs/deployment/control-plane.md`) *(survey)*. Impact: no sandbox can run on the live target.

**G-05 No Engineer-capable model slot on live Railway.** INT-002. Evidence: BACKEND_STATUS "COMP-001 ... needs the owner" and "no Claude slot is configured on Railway, so no Engineer turn runs live" *(survey)*. Impact: nothing to run in the sandbox. Owner action.

## P1 High

**G-06 24 h approval hold not applied to chat turns; no resume-from-checkpoint path.** FR-004, FR-005. Evidence: `kernel.py:2938` applies the TTL only for `task_id`; `confirmations.py:72` default 3600 s *(survey)*. D3 requires release-and-restore, which has no code.

**G-07 No workspace files/diff/content/undo route.** FR-006, SEC-006. Evidence: BACKEND_STATUS 2026-11-23 (no route reads or writes a user's files); `/engineering/runs/{id}/file` returns a stored per-call diff with `content` always null *(survey)*. Needs an ADR exception first.

**G-08 No encryption at rest, retention or purge for session records; erasure does not cover sandboxes.** DATA-001, DATA-002. Evidence: `postgres_remote_control.py` and `domain/remote.py` have none *(survey)*; plan "Account erasure does not yet remove sandboxes or checkpoints". Impact: customer code and command output stored in plaintext with no deletion promise; breaks the commitment in D4.

**G-09 Client has no cloud path.** FR-007, FR-008, UX-002. Evidence: sheet stub; `NewSessionRequest` has no repo/where; repo list used only by New project; no availability signal on the server (`/health/*` and `/agents` carry no sandbox flag) *(survey)*. Operator-only copy and its test must change (D2).

**G-10 Saves, reaper and capacity are not production-ready.** FR-003, NFR-001, NFR-002. Evidence: plan "Still missing": nothing saves a workspace when a turn ends; production runs no reaper (no Celery worker/beat); capacity limits are global so one person's open can save or delete another's workspace. Impact: unsaved work lost after Railway's 120-minute idle destroy; cross-customer interference once D2 applies.

**G-11 No cloud consent routes or notice.** FR-009. Evidence: planned in the plan's contract table, absent from code (grep). Wording is an owner decision.

**G-12 No live proof for any layer.** All B reqs. Evidence: no `verify-railway-sandboxes` report; `verify-engineer-workspaces.sh` targets the VPS Docker stack; BACKEND_STATUS line 144 "BUILT; off by default" *(survey)*. Per CLAUDE.md nothing may be called proven without it.

**G-13 Hours metering and platform caps absent.** BR-006. Evidence: plan PR 3 item, no code (grep). Needed before any customer use because Railway sandboxes cost money.

## P2 Medium

**G-14 Clone is lazy and timeout-bound.** NFR-003. `POST /engineering/workspaces` never clones (`api/v3.py:2562`); clone and push run inside tool timeouts sized for local disks; 100 MiB push cap (plan).
**G-15 Push does not check branch/repo ownership.** SEC-007 (plan "Still missing").
**G-16 Orphan sandboxes/checkpoints have no sweeper** after a crash between a vendor call and the record write (plan). NFR-004.
**G-17 Phone spec contradicts D2.** P6, section 4 table, 6.2 greyed-for-customers copy and section 11.1 need amending; the sheet test "Cloud is shown as not available" encodes the old rule.
**G-18 No CI gate.** `CLAUDE.md` says CI had not executed for Backend/Client since 2026-10-31 and `main` merges ship to production. Not re-checked this run (a branch-protection PR, #413, merged recently); treat as unknown until verified.

## Risks not findings
Railway sandbox cost (hours cap), vendor lock to Railway Sandboxes beta behaviour, GitHub App registration lead time, iOS push needs Apple key (PS section 8), the broker allowlist history (a bypass was found in an earlier spike run, then rebuilt).
