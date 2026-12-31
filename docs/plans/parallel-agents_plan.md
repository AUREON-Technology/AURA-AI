# Several agents on one coding task

Owner request 2026-12-29: "Plan to make the working on the complex tasks works by many agents in parallel, and make the agent that replys on the user's messages are the most one have context window capacity, and the others working on separateed tasks and each agent's model chooses by the manager agent by the tasks' complexity." Then "Build with your picks" on the plan page (a private page in the owner's Claude account, with the workflow, the screens and the calculated costs). Decision record: [ADR-090](../architecture/090-parallel-coding-agents.md).

## Owner's decisions (do not re-ask)

1. Coding sessions first. Chats after a good live test.
2. Each helper changes only its own files. Only the main agent runs commands and pushes.
3. A task stops and asks at 1 dollar. The daily caps stay as they are.
4. AURA divides a task without asking and shows who does what. Plan mode still waits.
5. One draft pull request, with the project's Python packages and Flutter installed on a cloud machine to test it.

## Built

| Part | Where |
|---|---|
| What a part is, who may write what, the table of models | `domain/parts.py` |
| The planner may give out parts | `planning/engine.py`, prompt `task.plan_decomposition` 1.7.0 |
| The helper: its prompt, tools, limits, second try and report | `kernel/parts.py`, prompt `task.part_report` |
| When a turn may divide its task | `kernel/divided_turns.py` |
| Agents as steps: three at a time, their live frames, their failures | `execution/engine.py`, `execution/recovery.py`, `domain/failure_kinds.py` |
| Only the named models, in order | `llm/router.py`, `domain/llm.py` |
| A helper's file rule and its two reading tools | `tools/policy.py`, `tools/part_reading.py` |
| Stop one part | `kernel/active_turns.py`, `POST /api/v3/agents/stop-part` |
| What is left of the person's allowance | `plans/service.py` (`coding_tokens_left`) |
| The agents card, a part's sheet, the task limit card | `aura_client/lib/features/engineering/presentation/agents_card.dart`, `stopped_early_card.dart` |

No migration. Without the settings below nothing changes for anybody.

## Settings, with the owner's yes, on `AURA-AI`

For the live test (account ids are on the console's People page):

```
AURA_PARALLEL_AGENTS_TEST_ACCOUNTS=<account ids>
AURA_PARALLEL_AGENTS_SIMPLE=haiku,hosted1
AURA_PARALLEL_AGENTS_READING=haiku,sonnet
AURA_PARALLEL_AGENTS_MEDIUM=sonnet,hosted1
AURA_PARALLEL_AGENTS_HARD=claude1,sonnet
AURA_PROVIDER_HAIKU_MAX_OUTPUT_TOKENS=16000
AURA_PROVIDER_SONNET_MAX_OUTPUT_TOKENS=16000
```

Afterwards, for everybody: `AURA_PARALLEL_AGENTS_ENABLED=true`. The names are the ones of `AURA_LLM_PROVIDERS` and `AURA_PICKER_MODELS`; one that does not exist is left out, with a warning at start. To go back, remove `ENABLED` and `TEST_ACCOUNTS`. The last two let a helper write a whole file: without them those models stop at 2,048 tokens.

`aura_agent_parts_total{difficulty,outcome}` counts the parts. The log line `a part of a divided task ended` has each part's model, tries, tokens, time and cost.

## Verification

`tests/unit/test_parts.py`, `test_parallel_agent_steps.py`, `test_part_runner.py`, `test_part_reading_tools.py`, `test_parallel_agents_wiring.py` and `test_divided_turns.py` (whole turns with scripted models). In the app: `test/features/engineering/agents_card_test.dart` and `cloud_session_conversation_test.dart`.

## First live test, 2026-12-31, and the fix

Two cloud sessions on a listed account. No helper ran: the planner had them on offer and kept the work each time. One session cost about 4 dollars with no stop. Owner, same day: "Build the agents fix" (server only, no setting, still only for the test accounts).

| Now | Where |
|---|---|
| Pieces with their own files are divided as the normal case; "use several agents" is followed | prompt `task.plan_decomposition` 1.9.0 |
| The folders the first look found also reach each helper | `kernel/parts.py`, `kernel/divided_turns.py` |
| Why one agent did it: last line of the answer, and `parts` and `alone` on the `plan created` log line | `domain/parts.py` (`Alone`), `planning/engine.py` |
| The 1 dollar count goes on after an OK, and holds for one agent alone. An approved call still runs at the limit | `kernel/parts.py` (`TaskLimit`), `execution/confirmations.py` |

## Owner's test, in a cloud session, with a new app build (about 2 dollars)

1. Ask for something with separate pieces, like "Add a CSV export: an endpoint, a page with a button, and tests for each". Expect an agents card with two or more parts, each with its model.
2. Tap a part. Expect why that model, its files, its work so far and Stop this part.
3. Stop one part. Expect the others to go on, and the answer to say that it is not done.
4. Wait for the end. Expect one answer, one list of changed files and a test run after the parts.
5. Ask for a small change in one file. Expect no agents card, and a last line that says why one agent did it.
6. Turn Plan mode on and ask for step 1 again. Expect the parts in the plan, and nothing running before your approval.
7. Press Stop while two parts run. Expect all to stop, and the files already written to stay.
8. Do step 1 in Arabic. Expect the card and the reasons in Arabic.
9. Sign in with an account that is not on the list. Expect no agents card.

## Not checked

No real model has run a part yet, and the new instructions were tested with scripted models only. So how well the models divide work, the real cost, the speed and three agents in one real sandbox are unmeasured.
