# ADR-089 — A coding turn's workbench, and prompt sizes per model

**Status:** Proposed 2026-12-29. Built and tested locally (torch not installed); no live model called. The large sizes are off until `AURA_LLM_CODING_MAX_PROMPT_TOKENS` is set. · **Amends:** ADR-033 (Claude adapter: where the cache marker goes) · **Reads with:** ADR-006 (trust channels), ADR-030 (routing, quotas, data classes), ADR-039 (agentic loop) · **Plan:** [`larger-coding-context_plan.md`](../plans/larger-coding-context_plan.md)

## Context

Every turn shares one prompt cap (`AURA_LLM_MAX_PROMPT_TOKENS`), narrowed to the smallest model that might answer. On top of it, a coding turn lost most of what it read:

* Tool results had a fixed fifth of the prompt, even when the rest was empty. A replay of a normal step (three files, one search, one test run, 40,150 tokens) showed the model 2.5% of it and dropped three of five results.
* A replan saw 160 characters of each finished step. The file author saw no earlier step at all, and `${sN.output}` in its instructions arrived as those literal characters.
* Nothing a turn read or ran reached the next message; only its final answer did.
* Each prompt started with different bytes, so Claude's prompt cache was written and almost never read back.

Raising the cap alone fixes none of these.

## Decisions

1. **Unused room is shared** (`ContextBudget.shared_out`). The section shares are now minimums: a section with little to say lends its room to tool output, retrieved documents and memories. Each tool result keeps its beginning and end before any is dropped. This applies to every turn, at the cap it already has.
2. **A workbench holds what a coding turn has read, run and written** (`domain/workbench.py`). The planner, the file author, the answer and the session's next message all start with it. It is append-only, so each prompt begins with the exact bytes of the one before. When it outgrows its room it is cut to 60% at once, replaced versions of a file first, then the oldest; nothing disappears without a line that says so.
3. **It is DATA.** Every entry is fenced (ADR-006). The nonce lives as long as the session's workbench, because a new one per call would change every byte. Text shaped like a fence is still neutralised before it is wrapped, so knowing the nonce does not let a file close its own fence. A tainted workbench taints the next turn (KAN-101).
4. **Each model has its own size.** The setting is a ceiling. Below it a provider gets the least of its context window less room for a reply, its declared prompt cap, its tokens per minute, what half of the money left of its daily cap can buy, and half of the tokens left of today's allowances (amendment below). A later provider with a smaller limit gets its own shorter prompt (`Conversation.per_provider`), so a failover sends less instead of failing.
5. **The Claude cache marker goes at the end of the workbench**, and at every 15th block before it, because a marker finds an earlier stored prompt only within 20 blocks. Instructions that change follow the workbench as a `system` message in the conversation; a model that refuses that gets them at the top from then on. A prompt with no workbench is no longer marked: storing it cost a quarter more and was almost never read back.
6. **Re-used text is counted at its price.** Reading it costs a twentieth on current Opus and Sonnet models, so it counts a twentieth towards the turn's token budget, a provider's daily token quota and the person's plan (`TokenUsage.charged_tokens`). Reported totals still show every token. Daily dollar caps count the real price.
7. **Finished work is remembered as facts** (`memory/work_log.py`): the request, files changed, commands and how they ended, what failed. Taken from the steps, never written by a model. The newest 20 are kept as long as the conversation, and later messages read them. On by default; `AURA_MEMORY_WORK_RECORDS=0` turns them off.

## Amendment, 2026-12-29: a request always fits the model it is sent to

The first real session showed two gaps. One person's daily token allowance on Claude (`USER_TPD`) refused large requests while small ones still passed, because decision 4 sized a prompt to the money left but not to the tokens left. The turn then fell to the backup model, whose shorter prompt counted the material but not the job after it: a plan request can carry 40,000 characters of tools and instructions, so it no longer fitted the window and was refused there too. The turn answered without doing any work.

* A prompt is also sized to half of what is left of today's token allowances, the provider's and the person's own (`QuotaTracker.room_tokens`).
* What follows the material counts towards the limit (`Workbench.prefix`). A long job takes room from the material, in steps, so prompts with jobs of about the same size still begin with the same bytes.
* An entry is counted with the fence it is sent in. The fixed figure used before was too small for a session with many short results.
* The context meter shows the prompt, the room and the reply size of the model that answered, not of the one tried first.

## What is stored

The workbench holds file contents and command output, which AURA did not keep between messages before. It is kept in the session cache (Redis) for 24 hours, compressed, credentials redacted, at most 2 million characters, under a key of the owner and the session. Deleting the conversation deletes it and the records.

## Consequences

* A 100,000 token prompt costs about $0.50 on Claude the first time and about $0.02 each time it is read back within five minutes (list prices, calculated). A longer pause pays the full price again.
* A daily cap still ends the day. Near it, prompts shrink before calls are refused.
* A file written by the author can be longer (`AURA_ENGINEER_AUTHOR_MAX_TOKENS`), and the author now sees the version it replaces.

## Not decided here

The live values. Raising them is a settings change the owner approves separately; see the plan.
