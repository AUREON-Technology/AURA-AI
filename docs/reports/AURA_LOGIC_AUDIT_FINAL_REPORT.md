# AURA Logic Auditor: final engineering report (2026-12-04)

Scope: the auditor itself (`qa/logic_audit/`) and one real run of `full-reasoning-audit` against a
real local gateway (`aura_service`, current checkout `907b1dd` plus uncommitted auditor files) and a
real local model (`qwen2.5-0.5b-instruct`, CPU, 2 cores), at `--limit-per-category 1`.
Raw evidence: `docs/reports/logic-audit-2026-12-04-raw-run.md`. Nothing in production code was changed.

## 1. Verified (executed and passed)

- Formal layer: 80 auditor tests passed (propositional/FOL/rules/planning/constraints engines, Z3
  cross-checks, dataset, scoring, adapters, diagnostics, egress guard).
- aura-logic-v1 (2088 items) regenerates byte for byte from the generator; every label re-verified.
- Architecture/taint invariants: 158 passed, 0 failed (plus T-2 pinned, see 2).
- Real pipeline plumbing: `POST /api/v3/chat` and `/chat/stream` and the direct baseline were driven
  end to end; all 12 stages executed; 8 reasoning paths ran on identical items.
- Local-only: 26 connection attempts, 0 to non-loopback hosts (auditor process only).

## 2. Confirmed defect (deterministic evidence) -- FIXED after this run, see section 5

Status at the time of the run:

- **T-2 (high)**: a `SessionCheckpoint` distilled from a tainted session has no taint field, and
  `recall_session_checkpoint` is untagged, so recalling it from another session leaves a
  side-effecting tool unconfirmed. Reproduced on the real kernel. Not shown: that a real model
  would act on the recalled step (the plan is scripted, as in KAN-101). Pinned as a strict xfail in
  `aura_backend/tests/logic_invariants/test_checkpoint_taint.py`.

## 3. Measured weaknesses (NOT confirmed defects; causes are suspected)

- Context categories abstention, clarification, incompatible_facts: 0/16 correct through the
  gateway (0/8 direct). With a 0.5B model the likely cause is the model never abstaining or asking;
  a scorer/prompt mismatch is not excluded. Needs a larger model and manual inspection.
- 88/233 `aura/chat|direct` replies had no parseable `ANSWER:` line: format failure, not a reasoning verdict.
- High surface-form brittleness on stale_info, correction_other_attribute, exception_negation,
  injected_instruction (75-100% of case groups mixed), n=8 each.
- Model vs kernel: 149 paired items, 44% vs 40%, McNemar p=0.26: not distinguishable. Path
  comparisons (n=12) are all too small to separate (best p=0.22).

## 4. Not tested / unverified

- ProofWriter, PlanBench (no verifiable license on mirrors), LogicGame, RuleArena (not located),
  ACPBench-Hard, ARC-AGI-2.
- Argument-level tool correctness (opt-in `include_tool_trace` now exists, section 8, but no scorer grades arguments yet); model-driven multi-turn memory recall.
- Gateway-side egress (use the repo's ai-egress suite); throughput/timing.
- Any model larger than 0.5B; CI execution of the new workflow (never run on GitHub); the
  `qa/config/suites.toml` registration (deliberately not wired: unverified contract).
- All per-category verdicts are `too_few` at n<5; this run proves the harness, not model quality.

## 4b. Remaining gaps

Re-run with a stronger local model and `--limit-per-category >= 10`; build multi-turn memory cases;
fix T-2 (add taint to checkpoints / tag recall) and then remove the xfail; add the coverage-matrix entry.

## 5. Follow-up: T-2 fix (2026-12-04, after the run above)

- `SessionCheckpoint.tainted` (set in `EpisodicMemory.checkpoint()` from the source messages and summary),
  `recall_session_checkpoint` sets `context.tainted` when the recalled checkpoint is tainted, and a new
  `may_taint` tool tag (`domain/tools.py: can_taint`) makes `ToolRegistry` and `ExecutionEngine` order that
  tool before taint-gated siblings. The first attempt (tainting inside the tool only) did NOT work: the
  sibling's policy check ran before the taint landed. That is why the scheduler change is part of the fix.
- Evidence: `tests/logic_invariants` 3/3 pass with the xfail removed (the clean control still runs
  unconfirmed). Full backend `pytest` (excluding `tests/unit/test_media_tools.py`): 11855 passed, 86 skipped, 0 failed, counted from the progress markers (the run printed no summary line). `test_media_tools.py::TestOcrImage::test_a_two_letter_code_and_an_uninstalled_language` fails with and without this change (checked with `git stash`), so that file was excluded and not re-run.
- Residual: checkpoints saved before the fix have no taint flag and read as clean (provenance was never
  recorded); a clean checkpoint is not re-screened. The model-in-the-loop exploitability remains unshown.

## 6. Follow-up: stream `done` frame carries `provider` and `model` (2026-12-04)

`kernel.stream()`'s `done` frame now includes `provider` and `model` (the values `run`'s response
already reports). Test: `tests/unit/test_stream_done_provider.py`. Subset run of every test matching
`stream|contract|openapi|sse|done`: 842 passed, 14 skipped, 1 xfail (pre-existing, unrelated:
`test_row65_a_running_step_streams_live_detail`), 0 failed.

Not changed on purpose: tool-call arguments are still not in the HTTP response. Exposing them would
put user data (and possibly secrets) into every response, which is a privacy decision for the owner,
not a test-harness change. The auditor keeps grading tool use through verified results.

## 7. Follow-up: items 5 and 6 (2026-12-05)

**Item 6, zero scores on abstention / clarification / incompatible_facts: not a scorer or plumbing bug.**
Stored replies were read against their targets: the items are well formed and the scorer grades them
correctly; the 0.5B model answers with a number where `Unknown` / `Clarify` / `Conflict` is right
(e.g. two conflicting notice periods, answers `25`). A direct probe of the gateway confirmed that
caller `context` entries reach the model (it returned a fact only present in `context`, and in the
inline form), so the `datachannel` variant's invented numbers are the model ignoring evidence it
was given. Conclusion: a measured model weakness at this size, not a defect in AURA or the harness.
Whether a larger model abstains correctly is still untested.

**Item 5, replies without an `ANSWER:` line.** Of 322 `aura/chat` replies 76 had none (4/149 direct).
Many were bare answers (`52`, `UNKNOWN`, `NO`), others real prose. The scorer now accepts a reply that
is only one short line holding a valid answer, plus `ANSWER: 25 days` style units, but flags them
(`bare_reply`) and the report lists them as their own finding, never merged with explicit `ANSWER:`
lines. Prose replies stay format failures. Rescoring the stored run with this rule moved 22 of 454
samples (format_failure -> correct 7, wrong_answer 13, abstained 2); about 58 replies remain real
format failures. The headline rates and the model-vs-kernel comparison in section 3 were NOT
recomputed; they predate this rule. This rule was written after seeing the results, so treat the
changed counts as a scoring-policy change, not as a model improvement.

## 8. Follow-up: tool-call arguments, opt-in (2026-12-07)

`POST /api/v3/chat` accepts `include_tool_trace` (default `false`). When set, the response adds
`tool_trace`: each planned tool step as `{id, tool, status, arguments}` (arguments as planned, before
`${step.output}` substitution). A request that does not set it gets byte-for-byte the old response, so
user data is not added to anything by default. Tests: `tests/unit/test_tool_trace.py` (3 pass); the
contract/kernel/stream subset (1167 passed, 13 skipped, 1 xfail) and `tests/architecture` (503 passed)
are unchanged. The auditor adapter passes the flag with model arg `tool_trace=true` and keeps the field.

Not done: no tool-decision scorer grades arguments yet, and nothing was run against a live gateway.
Streaming (`/chat/stream`) does not carry the trace. This is a production API change made at the
owner's request, outside any evaluation run; it needs the owner's review as an API-surface decision.
