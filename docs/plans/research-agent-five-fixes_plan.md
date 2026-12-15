# Plan: five Research Agent fixes from the Dec 15 screen record

## Goal
A Research Agent turn that searches the web should read the top result, keep the answer even
when the cloud model fails at the end, and show its progress truthfully on a phone.

## User decisions (do not re-ask)
- 2026-12-15: "Fix all five" issues found in the screen record, in one draft PR. Merging is the user's.

## What the screen record showed, and the cause found
1. **fetch_url refused the top search result ("only https URLs are permitted").** The plan handed
   fetch_url either a plain `http://` address from the search engine, or an unresolved reference
   to the search step's output (`${s1.output.results[0].url}`, `{{s1.output}}`).
2. **The turn ended in "Cloud AI is currently unavailable".** Production logs for 20:25-20:26 UTC
   show the plan ran and the final answer stream failed on `hosted1:provider_error`. The provider's
   error body was never read for a streamed request, so the exact reason was not logged. Most
   likely cause (not yet confirmed): Groq's gpt-oss calls a built-in tool while answering over web
   results in a request that offered none (HTTP 400 `tool_use_failed`).
3. **The Fetch Url chip stayed on Running after the step failed.** The client saved the step list
   and the chips in two separate writes, so the chip lagged one update behind.
4. **The message box shrank to a narrow column while AURA works.** On a phone the four leading
   buttons take about 200px and the long "queue" hint wrapped over four lines.
5. **The plan listed the summary step before fetching the top result.** The planner's step order
   was used as given.

## Backend (`aura_backend`)
- `tools/builtin.py` fetch_url: a whole search output reads its first result; `http://` is asked
  for over `https://` (never sent in the clear); internal hosts and other schemes stay refused.
- `planning/engine.py`: loose output references (`{{s1.output}}`, `${s1.output.results[0].url}`)
  become `${s1.output}`; tool steps run before answer steps, renumbered, unless a tool depends on
  an answer step.
- `llm/providers/base.py`: a streamed error body is read; the provider's short error code is kept
  in `details.error_code` (identifier only, never message text).
- `llm/providers/openai_compatible.py`: on `tool_use_failed` in a request with no tools, ask once
  more with a plain-text note added to the system message.
- `llm/router.py`, `kernel/kernel.py`: failed attempts are logged as
  `provider:error:status:code` (for example `hosted1:provider_error:400:tool_use_failed`).
- `kernel/kernel.py`: when every provider fails on the final answer before any text and the turn's
  web search found pages, the answer lists those pages (titles and addresses only, at most five)
  and says the cloud model did not answer. The turn is marked degraded (`generation_failed`).
  With nothing found, the turn fails as before.

## Client (`aura_client`)
- `chat_repository.dart`: a step frame saves the step list and the chips in one write.
- `chat_composer.dart`: on a phone, a short one-line hint while AURA works
  (`chatComposerQueueHintShort`, en + ar) and compact leading buttons.

## Contract
No API change. The SSE `done` frame can carry the new degraded reason `generation_failed`.

## Verification
- Backend: new tests `test_plan_step_order.py`, `test_provider_tool_use_failed.py`,
  `test_answer_survives_provider_failure.py`, and the fetch_url security tests; unit + security
  suites.
- Client: widget test added for the phone composer; not run here (no Flutter SDK in this session).
- Manual, after deploy: on a phone, ask the Research Agent a web question (for example a currency
  rate). Expect the fetch step to succeed, the chip to end Done or Failed, the message box to stay
  full width with a one-line hint, the summary step last, and an answer even if the model fails.
  Check the logs for the `attempts=[...]` label if the answer still fails.

## Out of scope
Changing the hosted model or provider.
