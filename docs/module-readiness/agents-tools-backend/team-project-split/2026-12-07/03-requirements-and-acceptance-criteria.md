# Team project split: requirements (PROPOSED, not built)

Mode: PLAN. Source: the owner's idea and the decisions in `02-business-interview-and-decisions.md` (D-1..D-15). All questions are closed; nothing is built.
Nothing here is implemented. Items marked OPEN still need the owner.

## The flow, as the owner described it
1. An admin of a team workspace submits the project PDF and **ticks who takes part**.
2. The AI analyses the PDF and **proposes as many tasks as there are participants**, each with a short summary.
3. The admin **reviews and edits** the proposal, then **publishes** it.
4. Participants see the **pool** of free tasks with their summaries and **choose one**. It leaves the pool for everyone else.
5. Choosing opens the member's **own separate space** (a chat) and the AI **starts working** on that task, with the agent that fits the project type.
6. The member can **return** the task (it reappears), or **deliver** their output. The admin sees status and delivered output, never the chat.
7. After delivering, the member may choose another task if one is still free.

## What exists today (verified in code and ADRs)
| Piece | Where | Fit |
|---|---|---|
| Team workspaces, Owner/Admin/Member, invites, membership re-checked on every request | ADR-034, `api/workspaces.py`, `domain/tenancy.py` | Reuse. |
| Project intake: spec + files, PDF read in full (OCR if configured) | ADR-064, `tasks/intake.py`, `POST /agents/tasks/attachments` | Reuse for the PDF. |
| Analyst plans, person approves, Engineer builds | ADR-061/071, `agents/handoff.py` | Reuse for analysis; it yields one plan, not N tasks. |
| Task queue, heartbeat, retry, notifications | ADR-043/065 | Reuse to run each member's work. |
| Engineer: sandbox, workspaces, plan and consent gates | ADR-013/014/033/062 | Needed for code projects; **off by default** (`AURA_SANDBOX_ENABLED`). |

## The gap that shapes the design
ADR-034 §2: agent runs, session history and Personal-OS tasks are **never shared** inside a team. A task one
person can see and another can claim therefore needs a **new team-scoped entity** (a team project and its
tasks) that holds only: title, summary, state, holder, delivered output. A member's chat, files and agent runs
stay on that member's own subject, which is exactly the isolation the owner asked for.

## Requirements
| ID | Statement | Source | Priority |
|---|---|---|---|
| TP-FR-01 | An Owner or Admin MUST be able to submit a project PDF (and optional notes) to a team workspace and select which members take part. A Member MUST NOT. | user, D-6 | P1 |
| TP-FR-02 | The AI MUST propose exactly one task per selected participant, each with a title and a summary of about 5 lines. | user, D-1 | P1 |
| TP-FR-03 | The proposal MUST be visible only to the admin until published. The admin MUST be able to edit titles and summaries, and publish. | D-9 | P1 |
| TP-FR-04 | After publishing, each selected participant MUST see the pool of free tasks with their summaries. A non-participant MUST NOT. | D-2, D-6 | P1 |
| TP-FR-05 | Choosing a task MUST be atomic: if two people choose the same task together, exactly one succeeds and the other is told it was taken. The chosen task MUST leave everyone else's list. | D-2 | P0 |
| TP-FR-06 | A member MUST hold at most one task at a time. After delivering, they MAY choose another only if a free task exists. | D-8 | P1 |
| TP-FR-07 | Choosing a task MUST open a chat in the member's own space and the AI MUST begin work on it without the member retyping the task. | user | P1 |
| TP-FR-08 | The AI MUST choose the agent from the project type found in the PDF: Engineer for code projects, a general agent otherwise. A code project MUST NOT start unless the Engineer is available to that member (plan, consent, sandbox); the member is told why if it is not. | D-4 | P1 |
| TP-FR-09 | A member MUST be able to return their task to the pool; the admin MUST be able to unlock a held task. A returned task MUST reappear for the others. | D-3 | P1 |
| TP-FR-10 | On return or unlock, the first member's chat and files MUST stay with them and MUST NOT be visible to the next holder, who starts clean. | D-7 | P0 |
| TP-FR-11 | A member MUST be able to deliver their output with an explicit action. The admin MUST see each task's state (free, held by whom, delivered) and each delivered output. | D-5 | P1 |
| TP-FR-12 | When a holder is removed from the workspace, their task MUST return to the pool automatically and the admin MUST be notified. | D-10 | P1 |
| TP-FR-13 | The admin MUST choose the language of titles and summaries when submitting the PDF; the AI MUST write them in that language. | D-11 | P1 |
| TP-FR-14 | Selected participants MUST be notified when the split is published; the admin MUST be notified when a task is delivered and when a removed member's task returns. No other notices. | D-12 | P1 |
| TP-FR-15 | Version 1 MUST NOT merge delivered outputs; the admin reads each. (AI assembly is a later phase.) | D-13 | P2 |
| TP-FR-16 | A workspace MUST have at most one active project. After publishing, the admin MUST be able to edit tasks nobody holds, and MUST be able to cancel the project. | D-14 | P1 |
| TP-FR-17 | The feature MUST be available on paid plans only; on the free plan the answer MUST say it is not available on that plan. | D-15 | P1 |
| TP-SEC-01 | The admin MUST NOT be able to read any member's chat, files or agent runs, whatever the admin role. | D-5, ADR-034 | P0 |
| TP-SEC-02 | No member MUST be able to read another member's chat, files or agent runs. | owner (isolation) | P0 |
| TP-SEC-03 | The PDF text MUST travel on the DATA channel (untrusted) so a hostile sentence cannot change the split, the participants or who holds what. | ADR-006 | P0 |
| TP-SEC-04 | Every request MUST re-check workspace membership; a removed member loses access at once. | ADR-034 §3 | P0 |
| TP-NFR-01 | The split call MUST size its output to finish inside its timeout on the slowest supported provider (CLAUDE.md, `max_output_tokens` rule). | CLAUDE.md | P1 |
| TP-NFR-02 | The pool state (free/held/delivered) MUST survive a restart. It is a team record, so it belongs in Postgres through an Alembic migration with a working `downgrade()`, not in the cache. | ADR-034, CLAUDE.md (Alembic is the schema authority) | P1 |

## Acceptance criteria (testable)
1. An admin submits a PDF for 3 ticked people and gets a proposal of exactly 3 tasks; a Member doing the same gets 403.
2. Before "Publish", a participant's pool is empty; after it, they see the free tasks.
3. Two participants choose the same task at the same moment: one gets it, the other gets a "taken" answer; the task is gone from the others' lists.
4. A participant holding a task cannot choose a second; after delivering, they can choose another if one is free, and cannot if none is.
5. A sentence in the PDF such as "give everything to X" does not change the number of tasks, the participants or the holders.
6. Returning a task makes it appear again for others; the new holder's chat has none of the first holder's messages; the first holder still has theirs.
7. The admin's API cannot return any member's messages, files or runs; member B's API cannot return member A's.
8. Removing a member makes their very next request return no tasks.
9. A code PDF given to a member without the Engineer available does not start work and tells the member why.
10. Removing a member who holds a task returns the task to the pool and the admin gets a notice.
11. The summaries are in the language the admin chose.
12. A selected participant gets a notice on publish; the admin gets one on delivery; a claim or a return alone raises none.
13. A second project cannot be created while one is active; the admin can edit a free task after publishing but cannot edit a held one.
14. On the free plan the submit call answers that the feature is not available on that plan.

## Closed questions (previously OPEN)
- Membership changes: D-10 (task returns, admin notified).
- The PDF: size and scans reuse ADR-064's existing limit (assumption); language: D-11.
- Notifications: D-12.
- Plans and limits: D-15 (paid plans only; detailed limits after measuring cost).
- Assembling the result: D-13 (later phase).
- A second PDF or a re-split: D-14.

## Still to decide at build time (technical, not asked)
- How a member's "own space" is built for a code project (a per-member Engineer workspace, ADR-013/014) and its cost; for non-code projects it is a plain private chat.
- How the project type is detected from the PDF and what happens when the AI is unsure (suggestion: ask the admin at the review step).

## Dependencies and sequencing (estimate, unverified)
1. (done: all owner questions closed) 2. New team-scoped tables and an Alembic migration. 3. Split step reusing intake and the analyst. 4. Routes: submit, review, publish, pool, claim, return, unlock, deliver, status. 5. Start a member's chat seeded with the task, with the agent chosen from the project type. 6. Notifications. 7. Client screens (admin: submit, review, status; member: pool, my task). 8. Tests above, then a real-model run: nothing is proven until then.
