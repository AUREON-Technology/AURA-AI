# Larger context for coding sessions and finished tasks

Owner request 2026-12-29: "check the context window capacity, and check if it enough for the coding sessions and done tasks, and try to maximize it at all by the models' window capacities." Then "Build draft PR" on the plan page (a private page in the owner's Claude account, with the measurements, the workflow before and after, the sizes and the costs). Decision record: [ADR-089](../architecture/089-coding-workbench-and-prompt-sizes.md).

## Owner's decisions (do not re-ask)

1. Build it as one draft pull request, with the project's packages installed on a cloud machine to test it.
2. Merging changes no size. Raising the limits on Railway needs a separate yes.
3. The daily caps of every provider stay as they are.

## Built

| Part | Where |
|---|---|
| Unused room goes to the sections that need it | `domain/context.py`, `context/engine.py` |
| The workbench and its sizes per model | `domain/workbench.py`, `kernel/workbench.py` |
| Planner, replans and the file author read it | `planning/engine.py`, `execution/authoring.py`, prompt `task.plan_decomposition` 1.6.0 |
| `${sN.output}` in a file's instructions works, as reference data | `execution/authoring.py` |
| It carries on to the next message; records of finished work | `memory/work_log.py`, `memory/session.py` |
| Claude re-uses the start of each request; costs counted right | `llm/providers/claude.py`, `domain/llm.py`, `llm/router.py` |
| Shorter prompt for a smaller fallback, and near a daily cap | `domain/messages.py`, `llm/spend.py` |

No migration and no app change. The context meter shows the new sizes.

**On as soon as it is deployed:** shared room, `${sN.output}`, the finished-work records, the corrected cost of re-used text and no cache marker on ordinary Claude prompts. **Off until set:** everything larger.

## Settings to raise, with the owner's yes, on `AURA-AI`

First step:

```
AURA_LLM_CODING_MAX_PROMPT_TOKENS=100000
AURA_ENGINEER_AUTHOR_MAX_TOKENS=16384
AURA_MEMORY_PROMPT_HISTORY_MESSAGES=64
AURA_MEMORY_SUMMARISE_AFTER=64
AURA_MEMORY_EPISODIC_WINDOW=32
```

Check before the first step, by reading the names and sizes only:

- Claude's slot: `CONTEXT_WINDOW` at least 200,000 for this step, `MAX_OUTPUT_TOKENS` at least 24,000, and no smaller `MAX_PROMPT_TOKENS`.
- `TPM` and `TPD` on the slot match what Anthropic allows the account. A `TPM` below the prompt size makes prompts smaller; a `TPD` counts a request in full while it runs.
- `AURA_LLM_TIMEOUT_S` allows a first reading of 100,000 tokens.

Second step, once the logs show re-use working and the speed is acceptable: Claude's `CONTEXT_WINDOW=1000000`, then `AURA_LLM_CODING_MAX_PROMPT_TOKENS=200000`.

Third step, ordinary chats: raise `AURA_LLM_MAX_PROMPT_TOKENS`, with a `MAX_PROMPT_TOKENS` on every smaller provider. Not needed for coding.

**Undo:** remove `AURA_LLM_CODING_MAX_PROMPT_TOKENS`. The next turn is back at today's size.

## The owner's test, after the first step

1. In a cloud session on a small repository, ask AURA to read three files and explain how they fit together. The answer should quote all three.
2. Ask for a change in the longest of them. The change should apply the first time, and the rest of the file should be untouched.
3. Ask "what did you change, and did the tests pass?" It should answer without reading the files again.
4. Leave it ten minutes and ask for one more change. It should still know the files.
5. Open the context meter: it should show the new size.
6. Look at Claude's cost for the day in the console before and after.

## After the first real session (2026-12-29)

Owner: "Settings and code fix", on a second plan page. The session moved to the backup model early, and two of its messages did no work. Why, and the rule now: the amendment in ADR-089.

**Owner's decision (do not re-ask):** change the settings below on `AURA-AI`, and build the code fix as a draft pull request. The daily dollar caps stay.

| Setting | Why |
|---|---|
| Claude's `USER_TPD` | Large enough that the daily dollar cap is what stops a day, not the tokens |
| The backup's `CONTEXT_WINDOW` and `MAX_OUTPUT_TOKENS` | They still described an old free plan, a quarter of the model's window and a very short reply |
| The backup's `MAX_PROMPT_TOKENS` | Well under its tokens per minute, so several calls fit in one minute |

**Tests:** `tests/unit/test_coding_workbench.py` repeats the failure (a spent allowance, a small backup window and a long plan request) and expects an answer from the backup.

**To try:** one coding session that reads several files, then one message after Claude's allowance is spent. It should plan and work on the backup model.

## Not checked

No real Claude, Groq or OpenRouter call was made, so re-use, speed and real cost are unmeasured. The refusal of a late `system` message is handled from Anthropic's documented wording and was not seen live.
