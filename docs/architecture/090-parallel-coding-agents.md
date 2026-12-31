# ADR-090 — A coding task divided between agents

**Status:** Proposed 2026-12-29. Built and tested locally (torch not installed); no live model called. Off until `AURA_PARALLEL_AGENTS_*` is set. · **Reads with:** ADR-006 (trust channels), ADR-030 (routing, quotas, data classes), ADR-039 (agentic loop), ADR-059 (pause, redirect, stop), ADR-062 (files written by generate steps), ADR-085 (approve the plan), ADR-089 (workbench) · **Plan:** [`parallel-agents_plan.md`](../plans/parallel-agents_plan.md)

## Context

The execution engine already ran ready steps side by side, but one agent planned, read and wrote everything. Its context filled with material that only one part of the task needed, and the strongest model did the simple parts too. `delegate_to_agent` starts another *turn*: it has no files of its own, no share of the workspace rules and nothing the person can see or stop alone.

## Decisions

1. **The agent that answers the person leads.** It keeps the largest context of the models that may read the code, plans, gives out parts, joins them, runs the tests and answers. No separate manager: the agent that knows the whole task is the one that can divide it.
2. **A part is a `delegate` step of the plan** (`StepKind.DELEGATE`, `domain/parts.py`): a job that stands alone, the files it may write, a rating and the reason for it. At most six parts, three at a time. A division in which no two parts could overlap is planned again as one agent's work. Since 2026-12-31 two or more pieces with files of their own are divided as the normal case, and a person who asks for several agents gets them wherever two such pieces exist. When one agent keeps the work, the planner names one of three reasons (`Alone`), the answer ends with AURA's own sentence for it, and the `plan created` log line has `parts` and `alone`. The model's own words are never shown there: it has read the project.
3. **Every file has one owner.** Two parts with the same file run one after the other. Parts never run beside the main agent's own steps. `ToolPolicy` refuses a helper's write to any other file (`outside_part_files`) before every other rule, approvals included.
4. **A helper only reads and writes its files.** No commands, commits, pushes, questions or helpers of its own. Two read-only tools, `read_code` and `search_code`, exist because the Engineer otherwise reads through `run_command`. They are offered to helpers, and since 2026-12-30 to the Engineer in a folder on the person's own computer ([`folder-first-sessions_plan.md`](../plans/folder-first-sessions_plan.md)) and since 2026-12-31 in a cloud session on a repository, never elsewhere.
5. **The main agent rates a part, the operator's table picks the model** (`PartModels`). A model name in a plan means nothing. The router then considers only the named providers, in that order (`WorkloadHint.assigned`). Data ceilings, quotas and daily caps still decide, and a chat's last-resort backup never takes a part.
6. **A part that fails is tried once more, on the next stronger line of the table.** After that the main agent does it. A helper stops after six minutes, not counting time the person paused. The other parts go on.
7. **A task has a limit** (`AURA_PARALLEL_AGENTS_TASK_LIMIT_USD`, 1 dollar), whether it took helpers or one agent did all of it. A task is one request and every turn that an OK of the person resumed it in: a held call keeps what the task has cost. A new message, *Finish the rest* included, starts a new count. At the limit nothing new starts, except a call the person has already approved, what is written stays, and the turn ends with `stopped_early: "task_limit"`. One part may use half of it. Every generation of a helper is also charged to the turn, the provider's day and the person's plan, and a part does not start when too little of the person's allowance is left. A person sees a share of the limit, never a price.
8. **An earlier result reaches a helper as reference data**, inside the marked blocks every outside text has, never as part of its instructions. **What a helper read taints the main agent** when its report arrives, as if the main agent had read it (ADR-006).
9. **The person can stop one part** (`POST /agents/stop-part`), pause all, or stop all. A message sent while helpers work is the main agent's, before its next step.
10. **Plan mode shows the parts and waits**, like any other step of the plan.

## Where it applies

Cloud coding sessions only, for people with someone present. Not chats, scheduled runs or queued tasks. Not on a person's own computer, where each write asks them. Not when the person picked the model.

## Consequences

* Each helper reads its own material, so a divided task costs more than one cheap agent on easy work. The planner is told to keep a goal of only a few changed lines as one piece.
* Requests already on their way when the limit is reached are paid for, so a task can end slightly above it.
* Until 2026-12-31 the limit counted only divided tasks and began at zero after every OK. In the first live test one session cost about 4 dollars without a stop.
* The first prompt told the planner to keep the work unless it was sure. In that test it had helpers on offer in two sessions and divided nothing, and nothing said why.
* A message sent while helpers work is read when the running parts end, not sooner.
* Turns of one person in different sessions still do not share one reservation of the allowance (known since the review of merged work, #601).

## Not decided here

Chats, and turning it on for everybody. Both follow a live test.
