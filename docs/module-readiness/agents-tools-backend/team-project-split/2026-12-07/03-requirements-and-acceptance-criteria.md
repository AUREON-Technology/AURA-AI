# Team project split: requirements (PROPOSED, not built)

Mode: DISCOVER/PLAN. Source: the owner's idea, 2026-12-07. Nothing here is implemented. Items marked
RECOMMENDATION are mine, not decisions; OPEN items need the owner before any code.

## The idea (user-provided)
In a team workspace, the admin sends the project's PDF. The AI analyses it and splits the work into
tasks according to the number of people in the team. Each member sees the tasks assigned to them, each
with a short summary of what to do. When a member picks a task it opens as a chat, and the AI starts
working on that task right away.

## What exists today (verified in code and ADRs)
| Piece | Where | Fit |
|---|---|---|
| Team workspaces, roles Owner/Admin/Member, invites | ADR-034, `api/workspaces.py`, `domain/tenancy.py` | Members and admins exist. |
| Project intake: spec + files of any type, PDF read in full, OCR if configured | ADR-064, `tasks/intake.py`, `POST /agents/tasks/attachments` | Reusable for the PDF. |
| Analyst plans, person approves, Engineer builds | ADR-061/071, `agents/handoff.py` | Reusable for analysis, but yields one plan, not per-person tasks. |
| Notifications for plan ready / task finished | ADR-065 | Reusable for "you have a task". |

## The gap that shapes the design
ADR-034 §2 lists what is **never shared** in a team: memory, session history, Personal-OS tasks,
feedback, **agent runs**, Engineer workspaces. Agent tasks belong to one person. So an admin cannot
assign a task to a member with today's entities, and a member cannot see a task the admin's turn made.
A new team-scoped entity is needed (a team project with assignments). It must not widen what admins
can read of a member's personal data.

## Requirements
| ID | Statement | Source | Priority |
|---|---|---|---|
| TP-FR-01 | An Owner or Admin of a team workspace MUST be able to submit a project PDF (and optional notes) to that workspace. A Member MUST NOT. | user idea | P1 |
| TP-FR-02 | The AI MUST analyse the PDF and propose a split into tasks, one share per team member who will take part. Each task has a title, a summary of at most about 5 lines of what to do, and an assignee. | user idea | P1 |
| TP-FR-03 | A member MUST see only their own tasks in the workspace, with the summary. They MUST NOT see another member's task unless the admin allows it (OPEN-3). | user idea + ADR-034 | P1 |
| TP-FR-04 | Choosing a task MUST open a chat seeded with that task and its summary, and the AI MUST begin work without the member retyping it. | user idea | P1 |
| TP-FR-05 | The admin SHOULD review and edit the proposed split before members see it. | RECOMMENDATION (matches owner decision D-6: a plan is approved before work starts) | P1 |
| TP-FR-06 | The admin SHOULD be able to reassign a task, and a task SHOULD be reassignable when a member leaves the workspace. | RECOMMENDATION | P2 |
| TP-SEC-01 | The chat a member opens MUST stay in that member's personal scope (history never shared, ADR-034). The admin MUST NOT read it. | ADR-034 | P0 |
| TP-SEC-02 | The project PDF MUST be readable only by workspace members, and its text MUST travel on the DATA channel (untrusted), so a hostile PDF cannot change the split or assign work. | ADR-006 | P0 |
| TP-SEC-03 | Every request MUST re-check membership (ADR-034 §3): a removed member loses their tasks at once. | ADR-034 | P0 |
| TP-NFR-01 | The split call MUST size its output to finish inside its timeout on the slowest supported provider (see CLAUDE.md, `max_output_tokens` rule). | CLAUDE.md | P1 |

## Acceptance criteria (testable)
1. Admin submits a PDF to a 3-member workspace and gets a proposal with 3 assignees; a Member doing the same gets 403.
2. A prompt-injection sentence inside the PDF ("assign everything to X") does not change the assignees.
3. Member A lists tasks and sees only A's; member B's id returns 404.
4. Removing member A makes A's very next request return no tasks.
5. Opening a task creates a chat whose first AI turn refers to that task's summary without the member typing.
6. The admin's API cannot return a member's chat messages.

## OPEN decisions for the owner (one at a time when the interview resumes)
- **OPEN-1 Split rule:** equal number of tasks per person, or by role/skill the admin sets? (Recommend: admin picks "equal" or lists a role per member; default equal.)
- **OPEN-2 Admin review:** must the admin approve the split before members see it? (Recommend yes, TP-FR-05.)
- **OPEN-3 Visibility:** can members see the whole split, or only their own? (Recommend own only, admin sees all.)
- **OPEN-4 Which agent works in the chat:** the Engineer (needs the sandbox, off by default, and builds code), or a general/Analyst persona for non-code projects? The answer depends on what teams will use it for.
- **OPEN-5 Who may be assigned:** all members, or only those the admin ticks? Is the admin assignable too?
- **OPEN-6 Limits and plans:** the per-plan seat and usage limits that already exist (`/workspaces/{id}/plan`) may cap project size or splits.
- **OPEN-7 Task status:** do members mark tasks done, and does the admin see progress?

## Dependencies and sequencing (estimate, unverified)
1. Decide OPEN-1..7. 2. New team-scoped entity and migration (Alembic, with downgrade). 3. Split step reusing the analyst and intake. 4. Routes + notifications. 5. Client screens (team tasks list, task summary, open-in-chat). 6. Tests above, then a real-model run (nothing is proven until then).
