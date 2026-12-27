# Agents module: requirements and acceptance criteria (2026-12-10)

Decisions: [02-business-interview-and-decisions.md](../../../four-module-audit/2026-12-10/02-business-interview-and-decisions.md).
Backend paths relative to `aura_backend/`. "As-built" in the Source column means the requirement restates
behaviour the code already has, anchored to the ADR that describes it; it still needs the evidence listed in
[`06-requirement-traceability-and-test-matrix.md`](06-requirement-traceability-and-test-matrix.md).

**Priority:** MUST = required for the decided release; SHOULD = expected, may slip with a recorded reason.
**ID scheme:** `BR-AG` business rule, `FR-AG` functional, `SEC-AG` security and tenancy, `NFR-AG` non-functional,
`DATA-AG` data and audit, `UX-AG` user experience. IDs are stable; do not renumber.

Terms used below:
- **Unattended run**: an agent task started by a schedule occurrence or a trigger event, with no person present.
- **Occurrence**: one due firing of a schedule, or one (possibly coalesced) trigger delivery.
- **Pre-approved tool**: a tool the agent's owner (team admin for a team agent) approved in advance for that agent's
  unattended runs (R9c).
- **Tainted run**: a run whose context contains third-party or quarantined content (ADR-006; D-8 widens this to
  third-party knowledge results).

## 1. Business rules

| ID | Pri | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| BR-AG-01 | MUST | A custom agent can only narrow its base persona: tools are a subset of the base's, the risk ceiling is at most the base's, and the base is never `engineer`. | A custom agent must never gain power its base lacks. | (1) Creating or updating with a tool outside the base answers 422. (2) Raising the ceiling answers 422. (3) `engineer` base is refused by the API and by the DB CHECK. (4) At run time the effective grant is the intersection even if the base later loses a tool. | As-built; ADR-041 s.1 |
| BR-AG-02 | MUST | `POST /agents/tasks`, schedules and triggers accept only the `engineer` and `analyst` personas, the caller's own custom agents, and team agents of a team the caller is a member of. Every other persona is refused server-side. | Notifications and UX exist only for these; the API must not accept a middle state. | (1) Submitting with `research_agent`, `orchestrator` or any other built-in answers 422 with a stable error code. (2) Another person's custom agent answers 404. (3) A team agent of a team the caller is not in answers 404. | R10, R13a |
| BR-AG-03 | MUST | A recurring schedule's interval is at least one hour. | Bounds cost and blast radius. | Creating or editing a schedule whose shortest gap between occurrences is under 60 minutes answers 422; the check covers cron-like expressions, not only fixed intervals. | R9b |
| BR-AG-04 | MUST | The number of active schedules plus triggers is capped per plan, counted per owning workspace (personal or team). | Plan economics; R20 extends quotas to everything. | (1) Creating one more than the cap answers 409 `plan_limit` with the cap in the body. (2) Pausing one frees a place; deleting one frees a place. (3) The cap comes from `PlanLimits`, not a constant. | R9b, R20 |
| BR-AG-05 | MUST | Missed occurrences are skipped, never caught up. | A beat outage must not release a burst of stale runs. | With beat stopped across three due times and then restarted, exactly zero catch-up runs start; the next run starts at the next due time; each skip is recorded as `skipped: missed` on the schedule's history. | R9b |
| BR-AG-06 | MUST | A schedule or trigger auto-pauses after 3 consecutive failed occurrences and sends one push to the owner (team admins for a team agent). | Stops silent repeated failure and cost. | (1) Three consecutive `failed` occurrences set the schedule to `auto_paused` with reason `consecutive_failures`. (2) Exactly one push is sent. (3) A success in between resets the counter. (4) A `cancelled` occurrence does not count as a failure. (5) A `refused` occurrence counts, except when the plan's message or token allowance is used up (ADR-087 section 4, decided 2026-12-25). | R9b, R8 |
| BR-AG-07 | MUST | Each agent's triggers are rate-limited; events arriving inside the window coalesce into one run that receives all their references. | A burst of GitHub pushes must not start a burst of runs. | Ten matching events inside one window produce one occurrence whose input lists ten event references; the next window starts a new occurrence. | R9b |
| BR-AG-08 | MUST | Trigger sources are limited to: document added, agent task or run finished or failed, memory saved (AURA-internal), and GitHub events on repositories the user has connected. Mail and calendar events are refused. A generic signed webhook source is documented only, not built. | Release scope as decided. | (1) Subscribing to each listed source succeeds. (2) Subscribing to any other source answers 422. (3) A design document for the signed webhook exists under `docs/`; no route for it exists. | R9a |
| BR-AG-09 | MUST | Team agents are owned by the team workspace. Only team owners and admins create, edit, delete, schedule, add triggers to, and pre-approve tools for a team agent. Members may run it. | Shared definition, controlled authority. | (1) A member's create/edit/delete/schedule/trigger/pre-approve answers 403. (2) A member's run succeeds and runs under the member's own scope. (3) An admin demoted to member loses edit rights on the next request. | R13, R13a |
| BR-AG-10 | MUST | A team agent survives its author leaving or being removed from the team. | The agent belongs to the team. | After the author leaves, the agent, its schedules and triggers remain; ownership fields reference the workspace, not the author. | R13a |
| BR-AG-11 | MUST | Runs of a team agent's schedules and triggers are billed to the team workspace's plan and counted against its caps (tool caps included). | Team pays for team automation. | Metering rows for a team agent's unattended run carry the team workspace id; the team's caps, not the admin's personal caps, are decremented. | R13a, R15 |
| BR-AG-12 | MUST | A task is retried at most 5 times and never after side effects ran. | Avoids duplicated external effects. | (1) Sixth retry answers 409. (2) Retry of a task with a recorded side effect answers 409. | As-built; ADR-043, ADR-065 |

## 2. Functional requirements

| ID | Pri | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| FR-AG-01 | MUST | Every agent loop writes a run-ledger row whose status follows the transitions in `01-as-is-system-map.md` s.4; a terminal status never changes. | Trustworthy history. | Cancel on a terminal run answers 409 `already_finished`; status transitions match the table in tests. | As-built; ADR-039 |
| FR-AG-02 | MUST | Task state transitions into `queued` (approve, retry) and `queued` to `running` are compare-and-set on the expected status. | Prevents double enqueue and lost cancels (AG-103, AG-111). | Two concurrent retries without a key on two queue instances sharing one cache give one 202 and one 409; a cancel requested between read and `running` write is honoured. | ADR-043 |
| FR-AG-03 | MUST | `POST /agents/stop-all` cancels everything pending for the caller: running turns, background sub-tasks, desktop sessions, and agent tasks in `queued` (including future `run_at`), `running`, `awaiting_approval` and `plan_ready`. The response reports per-kind counts. | "Stop everything" must mean everything. | (1) A task with future `run_at` is `cancelled` and never runs. (2) An `awaiting_approval` task is `cancelled` and its approve answers 409. (3) A `plan_ready` plan is `cancelled` and plan-approve answers 409. (4) Response has `turns_stopped`, `subtasks_cancelled`, `tasks_cancelled` broken down by prior status, `desktop_sessions_closed`. (5) With nothing pending, all counts are 0. | D-5; ADR-041 s.6 |
| FR-AG-04 | MUST | When a member is removed from a team, leaves it, or the team is deleted, every pending team-scoped task of that member (queued, scheduled, running, awaiting approval, plan_ready) is cancelled with reason `membership_ended`, and the member is notified. | No work continues on team data after membership ends. | After `DELETE /workspaces/{id}/members/{uid}` (and after leave, and after team delete), the member's team-scoped tasks read `cancelled: membership_ended`; their personal tasks are untouched; one generic notification is sent. | D-4 |
| FR-AG-05 | MUST | The owner of an agent (team admin for a team agent) can create, edit, pause, resume and delete schedules on that agent, each with a task prompt, an interval or calendar rule, a time zone and an optional end date. | R9 recurring runs. | CRUD round-trip through the API; a paused schedule produces no occurrence; resume produces the next due occurrence only (BR-AG-05). | R9 |
| FR-AG-06 | MUST | The owner (team admin) can subscribe an agent to a trigger source (BR-AG-08) with a filter (for example repository and event kind for GitHub; folder or tag for documents) and pause, resume or delete it. | R9a event-triggered runs. | A matching event produces an occurrence; a non-matching one does not; a paused trigger drops events and records `skipped: paused`. | R9, R9a |
| FR-AG-07 | MUST | Each occurrence becomes an ordinary agent task in the existing queue, carrying `origin` (`schedule` or `trigger`), the schedule or trigger id, the occurrence time and, for triggers, the event references. | One execution path (AIKernel), one set of controls. | The task record exposes `origin`; cancel, approve, retry, stop-all and run history work on it unchanged. | R9; ADR-043 |
| FR-AG-08 | MUST | GitHub events are accepted only for repositories the user has connected and only with verified authenticity; a delivery is processed at most once per event id. | R9a; replay and forgery resistance. | A delivery with a bad signature answers 401 and creates nothing; replaying a valid delivery creates no second occurrence. | R9a |
| FR-AG-09 | MUST | At setup the owner (team admin) can pre-approve specific tools for a specific agent's unattended runs. A step needing approval for any other tool pauses the run, sends a push, and the hold expires before the next occurrence (at most 24 h for triggers). | Unattended runs need a defined approval model. | (1) A pre-approved tool runs without a hold in an unattended run. (2) A non-pre-approved confirm-gated tool sets the task `awaiting_approval` with an expiry no later than the next due time (schedule) or 24 h (trigger), and one push is sent. (3) After expiry the task reads `failed: approval_expired` and the occurrence counts as failed for BR-AG-06. (4) Pre-approvals never apply to interactive runs. | R9c |
| FR-AG-10 | SHOULD | A run row still `running` with no save for longer than `STALE_RUN_S` is reported terminal (`interrupted` or `cancelled/orphaned`) on read. | Clients following `/logs` must stop (AG-104). | A stored `running` row with an old `updated_at` reads terminal from `GET /agents/runs/{id}/status`. | As-built pattern (`_fresh`, `_reconcile`); ADR-039 |
| FR-AG-11 | MUST | Every task kind accepted under BR-AG-02 produces a finish notification (succeeded, failed, awaiting approval, plan ready), including custom agents on any base and unattended runs. | Unattended runs are invisible without it (AG-105). | `tests/unit/test_task_notifications.py`-style test: a custom agent based on `research_agent` produces `TASK_FINISHED`. | R10, R8, R9 |
| FR-AG-12 | MUST | Stop-all's effect on schedules and triggers is defined and implemented. | Otherwise the next occurrence starts work right after "stop everything". | **Pending OQ-AG-1.** Proposed: stop-all pauses every schedule and trigger of agents the caller owns (not team agents they merely run), reports counts, and resume is explicit per agent. | D-5 (extension, undecided) |

## 3. Security and tenancy

| ID | Pri | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| SEC-AG-01 | MUST | Every agent, run, task, sub-task, schedule, trigger and pre-approval route is owner-scoped (or team-scoped for team agents); another owner's id answers 404; service keys are refused. | Tenancy. | Cross-user and service-key tests for every new route, as for the existing ones. | As-built; ADR-034 |
| SEC-AG-02 | MUST | Team membership for a task's stored `knowledge_owner` and metering workspace is rechecked at every start (including each unattended occurrence), approve and retry. On failure: approve and retry answer 403; a start is refused and the task is cancelled with `membership_ended`; no retrieval against the team scope happens. | AG-102; same class as AG-027. | Test: submit in a team workspace, remove the member, then approve, retry and dispatch a scheduled task; all refused, and a spy on retrieval sees no team-scope query. | D-4 |
| SEC-AG-03 | MUST | Each unattended occurrence re-derives its principal at fire time: the agent still exists; the owner (or, for a team agent, the team) is active; current capabilities, plan admission, Engineer consent and entitlement are recomputed; the stored spec never supplies grants. | A schedule can live for months; a stored grant would outlive revocation. | Revoke a capability, downgrade the plan, withdraw Engineer consent, delete the agent: each makes the next occurrence refuse with a specific reason, recorded on the schedule history. | R9; ADR-043 (AG-027 pattern) |
| SEC-AG-04 | MUST | A pre-approval names one tool for one agent; it never widens the agent's grant or risk ceiling; it is invalidated when the agent's tool list, base or risk ceiling changes. | Least privilege. | (1) Pre-approving a tool the agent does not hold answers 422. (2) Editing the agent's tool list clears pre-approvals for removed tools and requires re-confirmation for the rest (exact rule to be fixed in the ADR). | R9c |
| SEC-AG-05 | MUST | On a tainted unattended run, a pre-approved call still runs (explicit exception to ADR-006, accepted risk R9c-taint), with three safeguards: (a) the exception is written up in its own ADR amending ADR-006 before any build; (b) **every pre-approved call on a tainted run writes an audit record** (run id, agent id, tool name, argument digest, taint source ids, time); (c) the run summary shown to the owner flags each such call. A non-pre-approved confirm-gated call on a tainted run still pauses. | The owner accepted the risk; the safeguards make it visible and reconstructible. | (1) ADR exists and is linked from ADR-006. (2) A test with a quarantined document in context and a pre-approved side-effecting tool: the call runs, one audit row with the listed fields exists, the run summary has `tainted_preapproved_calls >= 1`. (3) Same test with a non-pre-approved tool: task `awaiting_approval`. | R9c-taint; ADR-006 |
| SEC-AG-06 | MUST | Content arriving with an event (GitHub issue text, document text) reaches the agent on the DATA channel and marks the run tainted where ADR-006 or D-8 says so. | Triggers are a new path for untrusted content. | A GitHub-triggered run whose input includes issue text is tainted; a run triggered by the user's own upload follows D-8 (no taint). | ADR-006, D-8 |
| SEC-AG-07 | MUST | The ADR for team agents states the trust channel of a team agent's instruction when a member runs it (written by an admin, consumed in another user's turn). | Cross-user prompt input (discovery E7). | The ADR has a section on it; tests match whatever it decides. | R13a |
| SEC-AG-08 | MUST | Support staff see run metadata only (state, timings, error kind, token counts, tool names); content only after the user grants consent for that specific run. | Privacy. | Admin route returns no prompt, result, instruction or argument text without a per-run consent record; with consent, only that run's content. | R11 |

## 4. Non-functional requirements

| ID | Pri | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| NFR-AG-01 | MUST | Each occurrence fires at most once, across gateway workers, beat restarts and redeploys. | No duplicate unattended work. | An occurrence key (`schedule_id` + due time, or trigger id + window) is unique in storage; two beats racing produce one task. | R9 |
| NFR-AG-02 | SHOULD | An occurrence starts within 5 minutes of its due time when the per-user slot is free (figure proposed, not decided). | Predictability. | Measured on staging over 24 h of hourly schedules. | R9 (proposed) |
| NFR-AG-03 | MUST | Trigger delivery is durable (outbox) and at-least-once, deduplicated on event id. | A gateway crash must not lose an event. | Kill the worker after the event is written and before dispatch; after restart exactly one occurrence exists. | R9a; Phase E1 outbox |
| NFR-AG-04 | MUST | Unattended runs count against the same per-user tool limits as interactive use: at most 2 of the 4 concurrent tool slots, and the per-plan daily caps on `web_search` and `fetch_url`. | One budget per person or team. | An unattended run that would exceed the daily cap is refused for that tool with `plan_limit`; interactive and unattended calls share one counter. | R15 |
| NFR-AG-05 | MUST | The production target runs a Celery worker and beat, so schedules, the event outbox drain and purges execute. | Without it R9 and R12 do nothing on Railway. | Railway shows worker and beat services healthy; a scheduled smoke occurrence fires on staging. | ST-002 (owner step) |
| NFR-AG-06 | SHOULD | Metrics exist for occurrences fired, skipped (missed, paused), coalesced, auto-paused and refused (by reason). | Operability. | Prometheus exposes the counters; a Grafana panel or alert reads them. | R9b |
| NFR-AG-07 | MUST | No requirement is marked done without a recorded staging run in `docs/reports/` covering it. | Standing rule: built and tested are not proven. | Report lists task ids, statuses and timings for each scenario in AG-115 plus the new unattended scenarios. | CLAUDE.md standing rule |

## 5. Data and audit

| ID | Pri | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| DATA-AG-01 | MUST | Run-ledger rows and steps older than 90 days are purged by a beat job; erasure removes all of a user's rows at once. | Decided retention. | A real-Postgres test inserts rows aged 89 and 91 days; the purge removes only the 91-day row; erasure removes both. | R12 |
| DATA-AG-02 | MUST | Creating, changing, deleting or cloning an agent; creating, changing, pausing, resuming or deleting a schedule, trigger or pre-approval; and task submit, cancel and retry and run cancel are audited with ids and field names only, never instruction or prompt text. | Reconstruct who changed what, especially for team agents edited by several admins. | Unit test asserts one `AuditEvent` per action with the expected fields and no instruction text. | AG-108; R13a |
| DATA-AG-03 | MUST | Schedules, triggers, pre-approvals and team ownership are stored in Postgres through new Alembic migrations, each with a working `downgrade()`, and tested on a real Postgres built with `alembic upgrade head`. | CB-20: Alembic is the only schema authority. | `tests/load/test_migration_roundtrip_postgres.py` passes with the new revisions; the adapters have real-Postgres tests. | CLAUDE.md (CB-20) |
| DATA-AG-04 | MUST | Run history is subject to a per-plan quota in addition to the 90-day limit. | R20. | **Decided by the owner 2026-12-25:** at the limit the person's oldest finished runs and their steps are deleted, and a new run is never refused. 500 runs per person on Free, 5,000 per person on Pro and Team, read from `PlanLimits`. A run that has not finished is never deleted for the quota. Test: at the limit a new run is saved and the oldest finished one is gone; the app's retention text (UX-AG-08) says the history can be shorter than 90 days. | R20; owner decision 2026-12-25 |
| DATA-AG-05 | MUST | Data export includes everything erasure removes for the user, including runs the user started on team agents. | R21. | Export of a member who ran a team agent includes those runs' metadata. | R21 |
| DATA-AG-06 | MUST | A team agent's scheduled and triggered runs read team data only, never the personal data of the admin who set them up. | R13a. | Test: admin has a personal document matching the query; the team agent's unattended run retrieves only team documents. | R13a |
| DATA-AG-07 | SHOULD | Agent edits are optimistic-concurrency checked (`If-Match` on `updated_at`, 409 on mismatch). | Several admins edit one team agent (AG-109). | Two concurrent PATCHes: one 200, one 409. | R13a |

## 6. User experience

| ID | Pri | Requirement | Rationale | Acceptance criteria | Source |
|---|---|---|---|---|---|
| UX-AG-01 | MUST | Each agent has its own page listing its schedules, triggers, pre-approved tools and recent runs, with create, pause, resume and delete actions. The Automations page stays hidden. | R7. | Widget tests for loading, empty, error and populated states; the Automations route is not reachable from navigation. | R7 |
| UX-AG-02 | MUST | Push notifications for unattended runs use generic, localized wording; detail is shown only inside the app. | Lock-screen privacy. | Push payload contains no agent instruction, task prompt or result text; strings exist in every shipped locale. | R8 |
| UX-AG-03 | MUST | A paused-for-approval unattended run shows the tool, why it was not pre-approved, and the expiry time, and can be approved from the phone. | R9c. | Widget test with an expiry; approve calls the existing approve route with a deterministic key. | R9c, R2 |
| UX-AG-04 | MUST | An auto-paused schedule or trigger shows its reason and a resume action. | R9b. | Widget test for `auto_paused: consecutive_failures`. | R9b |
| UX-AG-05 | MUST | The kill switch is reachable by every user who can have agent runs, and its result shows the per-kind counts. | D-5; AG-113. | Run the app as a user without Engineer entitlement and reach stop-all; result dialog lists the counts. | D-5 |
| UX-AG-06 | MUST | A team agent is labelled as a team agent; for members, edit, schedule and pre-approve controls are hidden or disabled with a reason. | R13a. | Widget test for member and admin roles. | R13a |
| UX-AG-07 | MUST | The run summary flags every pre-approved call made on a tainted run. | R9c-taint safeguard. | Widget test renders the flag from `tainted_preapproved_calls`. | R9c-taint |
| UX-AG-08 | SHOULD | The app states that task records are kept 7 days and run history 90 days. | User expectation (discovery E5). | Copy present on the run-history page in every locale. | R12 |

## 7. User journeys

**J1. Personal daily digest (schedule).** A user opens their own custom agent "Repo digest" (R10 allows the
user's own custom agents whatever their base, other than `engineer`, which custom agents cannot use), adds a
schedule "every day 08:00" in their time zone, pre-approves no tools, and saves. Each morning an occurrence becomes a task; the user gets a
generic push "Your agent finished", opens the app and reads the result. If beat was down at 08:00, that day is
skipped (BR-AG-05). Covers FR-AG-05, FR-AG-07, FR-AG-11, BR-AG-03, BR-AG-05, UX-AG-01, UX-AG-02.

**J2. GitHub-triggered review (trigger).** A team admin adds a trigger "pull request opened on repo X" to the team
agent "PR reviewer" and pre-approves `github_comment`. Five PRs open within a minute: one coalesced run handles all
five (BR-AG-07). The PR text is third-party content, so the run is tainted (SEC-AG-06); the pre-approved comment
still posts (SEC-AG-05), each call is audited and the run summary shows the flag (UX-AG-07). Billing goes to the
team (BR-AG-11).

**J3. Unattended run needs an approval.** A scheduled run reaches `git_push`, which is not pre-approved. The task
goes `awaiting_approval`, a push is sent, the approval card shows the expiry (the next due time). The user
approves from the phone; the run resumes after SEC-AG-02/03 rechecks. If they do nothing, the hold expires and
the occurrence counts as failed (FR-AG-09, UX-AG-03).

**J4. Stop everything.** A user presses stop-all while one task runs, one is scheduled for tomorrow and one awaits
approval. All three end `cancelled`; the dialog shows counts per kind (FR-AG-03, UX-AG-05). What happens to their
schedules is pending OQ-AG-1 (FR-AG-12).

**J5. Member leaves a team.** A member with a team-scoped task awaiting approval and one queued leaves the team.
Both are cancelled with `membership_ended` and the member is notified; later approve or retry answers 403
(FR-AG-04, SEC-AG-02). Team agents they authored keep running for the team (BR-AG-10).

**J6. Three failures in a row.** A trigger's runs fail three times running (provider outage). The trigger
auto-pauses and the admins get one push; the agent page shows the reason and a resume button (BR-AG-06, UX-AG-04).

**J7. Support investigates.** A user reports that their schedule "never runs". Support opens the console's agent
view and sees state, timings, error kind (`refused: plan_limit`), token counts and tool names, but no content
(SEC-AG-08).

## 8. State diagram: schedules, triggers and their occurrences

```mermaid
stateDiagram-v2
    direction LR
    state "Schedule or trigger" as ST {
        [*] --> active: create (owner or team admin)
        active --> paused: pause / stop-all (pending OQ-AG-1)
        paused --> active: resume
        active --> auto_paused: 3 consecutive failed occurrences (push)
        auto_paused --> active: resume
        active --> ended: end date passed
        active --> deleted: delete / agent deleted
        paused --> deleted: delete
        auto_paused --> deleted: delete
        ended --> [*]
        deleted --> [*]
    }

    state "Occurrence" as OC {
        [*] --> due: due time reached / event window closed
        due --> skipped: missed (beat down) / paused / rate window coalesced
        due --> refused: principal recheck fails (membership, grant, plan, consent, agent gone)
        due --> queued: task created (origin=schedule|trigger)
        queued --> running: slot free
        running --> succeeded
        running --> failed
        running --> awaiting_approval: tool not pre-approved (push)
        awaiting_approval --> queued: approved (rechecks pass)
        awaiting_approval --> failed: hold expired before next occurrence / 24 h
        queued --> cancelled: owner cancel / stop-all / membership ended
        running --> cancelled: owner cancel / stop-all / membership ended
        awaiting_approval --> cancelled: owner cancel / stop-all / membership ended
        skipped --> [*]
        refused --> [*]
        succeeded --> [*]
        failed --> [*]
        cancelled --> [*]
    }
```

Counting for auto-pause (BR-AG-06): `failed` and `refused` count as failures; `succeeded` resets the counter;
`skipped` and `cancelled` do neither. The owner accepted on 2026-12-25 that `refused` counts, because a schedule that is
refused every time is as broken, to the owner, as one that fails. The one exception is a refusal because the plan's
message or token allowance is used up, which does neither (ADR-087 section 4).
