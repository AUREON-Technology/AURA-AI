# Business interview and decisions: Tools, Agents, Storage, UI/UX (2026-12-10)

**Mode:** DISCOVER. **Decision owner for every row:** the product owner (USER), in this session on 2026-12-10.
**Base:** `main` at `a4db16dd` (worktree `Anas/module-readiness-tools-c2745a`, clean).

Every decision below was asked as one question with evidence, options and a recommendation. "Rec" says whether the
owner took the recommendation. Module reports cite these IDs; do not change a decision silently. If new evidence
conflicts with one, raise it with the owner.

## Scope

| ID | Question | Answer | Rec? | Affects |
|---|---|---|---|---|
| D-1 | How to read "Tools, Agents, Storage, UI/UX" | **Four fresh audits**, one per module; earlier reports (12-03 to 12-07) are hints only | No (delta re-audit was recommended) | all four reports |

## Security, privacy and data (asked first)

| ID | Finding | Question | Answer | Rec? | Affects |
|---|---|---|---|---|---|
| D-2 | TL-001 | Who may use `query_telemetry`, `check_platform_health`, `list_workflow_runs` | **Super-Admin and Developer**, enforced server-side by a capability on the tools | No (Super-Admin only was recommended) | `tools/ops.py`, persona grants, policy tests |
| D-3 | ST-003 | What erasure does to `aura_feedback` | **Keep the bare rating and timestamp; delete prompt/response text and the owner link** | No (delete was recommended) | erasure path, `NOT_ERASED` list, export |
| D-4 | AG-102 | A member's team-scoped tasks when they are removed from the team | **Cancel their pending team-scoped tasks at removal, and recheck membership at every start, approve and retry** | Yes | `tasks/runner.py`, `api/agent_tasks.py`, member removal |
| D-5 | AG-101 | What `POST /agents/stop-all` cancels | **Everything pending**: running turns, sub-tasks, desktop sessions, plus queued, scheduled and awaiting-approval tasks and analyst plans held for review; per-kind counts in the response | Yes | `api/v3.py:2974`, `tasks/queue.py` |
| D-6 | ST-001 | How production data is backed up | **Both** Railway native volume backups and the repo's encrypted offsite job; a committed restore drill is the release evidence | Yes | owner step, `docs/reports/` |
| D-7 | D-DR-1 | Recovery targets | **RPO 24 h / RTO 4 h at launch** (resolves the conflict with `DISASTER_RECOVERY.md:61`); 1 h RPO later | Yes | drill acceptance, DR doc |
| D-8 | TL-004 | Third-party knowledge content and unconfirmed record changes | **Third-party knowledge results (Drive, URL ingestion) mark the turn `may_taint`**; a later create/update/delete asks once. The user's own uploads keep the no-prompt flow. Narrows TB-01 (2026-12-03), does not reverse it | Yes | `builtin.py:269-282`, policy |

## R1-R21 (asked one by one at the owner's request)

| ID | Module | Question | Answer | Rec? |
|---|---|---|---|---|
| R1 | UI/UX | Protect Knowledge and Memory deletes (UX-003) | **Both**: confirm before, Undo after | No (Undo only) |
| R2 | UI/UX | Cloud session paused for approval on the phone (UX-004) | **Approve on the phone**: server-checked cloud approve route plus the approval card (ADR-072) | Yes |
| R3 | UI/UX | Who redeems the remote-control pairing key (`073-remote-control-pairing.md`) | **The IDE app, as built**. Accept the ADR as is; the weaker lock is an **accepted risk, owner: product owner**. D2 (12-06, daemon confirms every remote action) still applies | No (daemon) |
| R4 | Storage | Field-encryption ADR (`073-field-encryption-...md`) | **Accept and widen**: shared conversations, feedback, knowledge documents and Engineer transcripts, with the per-user keys | Yes |
| R5 | UI/UX | Typeface delivery | **Bundle the fonts** in each client | Yes |
| R6 | UI/UX | Goals and Projects reachable only by URL | **Goals: hide** like Today and Life Hub. **Projects: add a navigation entry and bring it to release quality** | Split |
| R7 | UI/UX | Automations page | **Hidden**, and it **stays hidden** even after recurring/triggered runs ship; those are managed from each agent's own page (follow-up to R9) | No (keep + fix) |
| R8 | UI/UX | Engineer push text on the lock screen | **Generic, localized wording**; detail only inside the app | Yes |
| R9 | Agents | Recurring and event-triggered runs | **Both, in this release** (large; delays release) | No (out of scope) |
| R9a | Agents | Which events can start a run | **AURA-internal events** (document added, task/run finished or failed, memory saved) and **GitHub events**. **Signed webhook: documented only, not built.** Mail/calendar: out | n/a |
| R9b | Agents | Guardrails for unattended runs | **Hourly minimum interval; per-plan cap on active schedules/triggers; missed runs skipped; auto-pause after 3 consecutive failures with a push; per-agent trigger rate limit (bursts coalesce)** | Yes |
| R9c | Agents | Approval inside an unattended run | **The owner pre-approves specific tools per agent at setup**; any other step that needs approval pauses, pushes, and expires before the next occurrence (24 h for triggers) | No (pause then expire) |
| R9c-taint | Agents/Tools | Does a pre-approval hold on a run that read third-party content | **Yes, honour it.** Explicit **exception to ADR-006**, accepted risk, owner: product owner. Needs its own ADR (see below) | No (ask when tainted) |
| R10 | Agents | Personas `/agents/tasks` accepts | **Engineer, analyst and the user's own custom agents**; any other persona refused server-side | Yes |
| R11 | Agents | Support staff view of a user's runs | **Metadata only** (state, timings, error kind, tokens, tool names); content only with the user's per-run consent | Yes |
| R12 | Agents | Run history retention | **90 days** (runs and steps), via the beat purge jobs; erasure removes all at once | Yes |
| R13 | Agents | Sharing custom agents in a team | **Shared team agents, in this release** | No (defer) |
| R13a | Agents | Rules for team agents | **Team-owned; only team admins create/edit/delete/schedule/pre-approve; members run under their own scope with D-4 rechecks; scheduled/triggered runs use team data only; billed to the team workspace's plan and caps; the agent survives its author leaving** | Yes |
| R14 | Tools | Shared files root (`AURA_TOOLS_FILES_ROOT`) | **Split per user; a shared root in production refuses to start unless the operator explicitly acknowledges it** | Yes |
| R15 | Tools | Per-user tool limits | **Max 2 of the 4 concurrent tool slots per user; per-plan daily caps on `web_search` and `fetch_url`, shared with unattended runs** | Yes |
| R16 | Tools | What users see about tool use | **Chips show executed calls with outcome (done/failed/refused/awaiting approval); Settings lists the user's enabled tools** | Yes |
| R17 | Storage | Retention where none exists | **Messages and memories until the user deletes them; Engineer runs 90 days; remote-control diffs and dead-lettered outbox rows 30 days** | Yes |
| R18 | Storage | Legal holds at launch | **Documented manual operator procedure** (pause purges and erasure for a named account, audit-logged) until legal settles D-ARCH-3 | Yes |
| R19 | Storage | Backup retention and region | **90 days; offsite copy in the same region.** Region loss is an **accepted risk, owner: product owner**. The privacy notice must say erased data leaves backups within **90 days** | No (30 days, other region) |
| R20 | Storage | Quotas beyond knowledge | **Plan quotas on everything**: per-user files root, memories, Engineer workspaces, run history | No (files + memories) |
| R21 | Storage | Data export contents | **Mirror erasure** (everything erasure removes, including team-agent runs the user started and feedback ratings); replace the false "end-to-end encrypted" claim with an accurate one | Yes |

## Follow-ups raised while writing the module reports (asked one by one, same day)

These resolve the "open question" rows in the module registers (Tools O-1..O-3, Agents OQ-AG-1 / AG-129,
UI/UX Q-1..Q-6). Where a module report still lists one as open, this table wins.

| ID | Was | Question | Answer | Rec? |
|---|---|---|---|---|
| F-1 | Tools O-3 | Is `Developer` staff-only everywhere (D-2)? | **Gate the telemetry tools on a dedicated `AURA_OPS_READ_ROLES` list** (default Super-Admin, Developer), independent of `AURA_ENGINEER_AGENT_ROLES`, so granting Developer for the Engineer never grants telemetry | Yes |
| F-2 | Tools O-2 | Does D-8 cover the automatic pre-turn retrieval too? | **Yes, both paths**: the same source-type rule taints the turn whether content came from `search_knowledge` or automatic retrieval (`kernel/kernel.py:3791`) | Yes |
| F-3 | Tools O-1 | Which knowledge source types are third-party under D-8? | **Everything except `upload`, `conversation` and `internal`** (allowlist; new source types taint by default) | Yes |
| F-4 | Agents OQ-AG-1 / AG-129 | Does stop-all also pause schedules and triggers (D-5 x R9)? | **Yes**: stop-all pauses every schedule and trigger the user owns until they resume each one; count reported; missed runs skipped (R9b). **Assumption (not asked):** a member's stop-all does not pause *team-owned* schedules/triggers (R13a); a team admin pauses those from the agent page | Yes |
| F-5 | UI/UX Q-1 | Projects delete | **Confirm + Undo, same as R1** | Yes |
| F-6 | UI/UX Q-2 | Two pages named "Projects" | **Personal list stays "Projects"; Engineer's linked-repositories page becomes "Repositories"** (EN + AR) | Yes |
| F-7 | UI/UX Q-3 | Which clients show personal Projects | **All clients, including the desktop IDE** (add `/projects` to `_desktopScreens`). Departs from the 2026-11-17 mobile/desktop split for this one feature | No (phone + web) |
| F-8 | UI/UX Q-4 | Release scope for Projects | **Projects contain tasks: Tasks is unhidden this release** (reverses that part of the 2026-11-17 hide decision; Goals stays hidden per R6). Tasks therefore joins the UI/UX scope | No (standalone) |
| F-9 | UI/UX Q-5 | Where push text is localized (R8) | **Server-side, from the account's stored language** | Yes |
| F-10 | UI/UX Q-6 | IDE terminal in light theme | **Follow the theme**, as designed | Yes |
| F-11 | Tasks Q-T2 | Deleting a project that has tasks | **Ask each time**: the confirm dialog offers "keep the tasks (unlinked)" or "delete them too"; Undo restores whichever was chosen | No (keep + unlink) |
| F-12 | Tasks Q-T4 | Must every task belong to a project? | **Optional**; tasks without one appear under "No project" | Yes |
| F-13 | Tasks Q-T1 | Tasks in the desktop IDE | **Yes, all clients** (add `/tasks` to `_desktopScreens`, as F-7) | Yes |
| F-14 | Tasks Q-T5 | Deleting a task | **Confirm + Undo**, as R1/F-5 | Yes |
| F-15 | Tasks Q-T3 | Google Tasks sync this release | **Hidden**; existing `google_task_id` links kept; sync ships later as its own feature | Yes |
| F-16 | Tasks Q-T6 | Engineer wording once personal Tasks is visible | **"Build" throughout Engineer; "Background tasks" becomes "Background work"**, Arabic to match | Yes |

No material question from this audit remains open. Still open elsewhere: D-ARCH-3 (legal), SD-6 and the deferred
`fares` decisions.

## Accepted risks (owner: product owner)

| Risk | From | Mitigation recorded |
|---|---|---|
| Pairing key redeemed by the IDE app, not the daemon | R3 | D2 still holds: the daemon confirms every remote command and write |
| Pre-approved tools run on tainted (third-party-content) unattended runs | R9c-taint | Needs an ADR before build. Proposed minimum: pre-approval only for named tools per agent; every pre-approved call on a tainted run audit-logged; flagged in the run summary to the owner |
| Offsite backup in the same region as production | R19 | Still protects against provider loss; not against region loss |

## Not decided here (still open or deferred elsewhere)

- **D-ARCH-3** (archive periods, permanent erasure): deferred to legal; R18 is the interim procedure.
- **SD-1** (12-06, ship `fares` only where code and tests exist): confirmed then, nothing shipped under it yet. Still applies.
- **D-ID-1, D-ENG-1, D-FIN-1** (deferred) and **SD-6** (open) from the `fares` decision register: untouched.
- **ST-002** (no Celery worker/beat on Railway) is an owner deployment step, not a decision. Several decisions (D-3 purge, R12, R17) depend on it.

## Documentation finding raised in the interview

Two ADRs share number 073: `docs/architecture/073-field-encryption-for-shared-conversations-and-feedback.md` and
`docs/architecture/073-remote-control-pairing.md`. Both module subagents cited "ADR-073" for different things.
P3; renumber one.

## Where these decisions should be persisted (not done in DISCOVER)

- R9c-taint: a new ADR amending ADR-006.
- R3, R4: change the two 073 ADRs from Proposed to Accepted, with the R3 risk noted.
- R9/R9a-c, R13/R13a: an ADR for unattended and team-owned agents (amends ADR-039 to 042).
- D-7: update `docs/production/DISASTER_RECOVERY.md` and the `fares` decision register's D-DR-1.
- R17-R19: a retention policy document under `docs/production/`.
