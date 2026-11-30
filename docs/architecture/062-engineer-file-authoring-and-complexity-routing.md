# ADR-062: the Engineer authors files in their own generations, on a model chosen by complexity

Status: Proposed (built and tested on the in-memory substrate with a scripted model; **no real
model has authored a project**, nothing is deployed, and no CI run has executed it)

## Problem

Audit finding COMP-002: an Engineer turn could write file contents only through the planner's own
JSON. `write_file`'s `content` argument was part of a plan capped at 700 output tokens, or 1,200 on
a fast provider. `PLANNING_MAX_STEPS` (12) applied to the whole merged plan, and no `generate`
step had a handler, so a `generate` step was skipped. Editing a file worked; writing a project
could not.

Audit finding COMP-013 and owner decision D-3: the most complex tasks should run on the strongest
model. The existing complexity routing (ADR-033) only upgrades *interactive* turns and scores a
single message.

## Decision

### 1. File authoring

An Engineer plan writes a file in two steps:

```
s1  generate    {"path": "app.py", "instructions": "..."}
s2  write_file  {"path": "app.py", "content": "${s1.output}"}   depends_on s1
```

**How the content is written.** `FileAuthor` (`execution/authoring.py`) handles the `generate`
step:
- It writes that one file in a call of its own.
- The call is sized exactly like the planner call (CLAUDE.md's sizing rule): 700 tokens, or up to
  `AURA_ENGINEER_AUTHOR_MAX_TOKENS` (default 4096) on a provider that declares it can finish that
  inside its deadline.
- One Markdown fence wrapping the whole answer is removed. Fences *inside* a file are content and
  are kept.
- An empty answer fails the step. The `write_file` that depends on it is then blocked, so nothing
  is ever written empty or with the literal token, and the agent loop replans.

**How it is saved.** The `write_file` step is an ordinary tool step: registry, tool policy,
workspace boundary and taint all apply unchanged. `ExecutionEngine` already resolved
`${sN.output}` and dispatched non-tool steps to `handlers[kind]`. The change is that the kernel now
passes a handler, and only for Engineer turns. A `generate` step in any other persona's plan is
skipped as before.

**What the planner is told.** It learns this form only for Engineer turns, through the optional
`authoring` section of `task.plan_decomposition`. The flag is carried on `Plan.authoring`, so
every replan is told the same.

### 2. A plan's own step budget

`Plan.max_steps` is the plan's budget across replans. `AgentSpec.max_plan_steps` raises it per
persona:
- the Engineer's is `PLANNING_ENGINEER_MAX_STEPS`, default 48 (24 files);
- the hard cap is 64;
- each planning call still writes at most `PLANNING_MAX_STEPS`.

A replan that finds the budget used up now stops with `step_budget_exhausted`. Previously the
remaining `0` read as "no limit" and the merge raised in `Plan.__post_init__`.

### 3. Complexity → model tier (see `domain/project.py`, `llm/workload.py`)

- **The rating comes from the analyst's plan.** The `## Complexity` section (ADR-061) is read as
  `low`, `medium` or `high`; anything else is `None`.
- **It travels with the task.** Approving the plan stores the rating on the Engineer task and its
  turn.
- **Only `high` changes routing.** An Engineer turn rated `high` *prefers* the `reasoning` pool
  (where the strong model is declared, e.g. the ADR-033 `claude` slot). Everything else keeps
  `coder`.
- **It is a preference, never a requirement.** With no eligible `reasoning` provider (none
  configured, circuit open, quota spent, content too sensitive for it), the router falls back as
  `workload.py` always has.
- **Every ceiling still applies.** Sensitivity, opt-in flags and consent are untouched.

## Trust (ADR-006)

**Reference material is DATA.** The author receives the approved plan and any caller context
fenced with a nonce of its own call, never as instructions.

**Its output is file content, nothing more.** It is not a tool call, and the model's own
`tool_calls` remain informational.

**Content reaches the repository only through confirmed steps.** It gets there through push,
commit and the draft pull request, each confirmed on its own (D-7), with the diff shown.

## Not built, or not proven (stated, not hidden)

- **No real model has authored a project.** The tests use the scripted echo provider and an
  in-memory sandbox. They do run the generated module's unit test for real.
- **A 24-file project can exceed the per-turn engine-generation cap.**
  `max_engine_generations_per_turn` defaults to 32, and nine planning calls plus 24 author calls
  is 33. The turn then stops with `budget_exceeded` on the last file, rather than raising the
  global cap silently here.
- **Throughput on the self-hosted CPU tier is unchanged:** about 5 tokens/s gives 700 tokens a
  file in about 140 s. The 960 s loop deadline still bounds a whole turn, so a project-sized build
  needs a fast provider in practice.
- **Each author call sees only the plan and the other file names, not their contents.** Two files
  that must agree on an interface rely on the plan describing it.
