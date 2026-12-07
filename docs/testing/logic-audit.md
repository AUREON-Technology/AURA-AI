# AURA Logic Auditor

Evaluates how the real AURA stack reasons, plans, handles context and memory, chooses tools, and
whether its architectural invariants hold. It drives the **real** gateway (`POST /api/v3/chat`,
`/chat/stream`) and a direct OpenAI-compatible baseline, scores with machine-checked oracles
(Z3, rule engines, tool-result validators), and reports counts with intervals, never one score.

Status: **built and smoke-tested locally against a real gateway and a 0.5B local model; not run
in CI on a model; not proven at scale.** See "What a green run means".

## Run it

```bash
export AURA_QA_JWT_SECRET=...                       # the secret the gateway under test accepts
export AURA_LOGIC_GATEWAY_URL=http://127.0.0.1:8000
export AURA_LOGIC_DIRECT_URL=http://127.0.0.1:11434  # baseline: same model, no kernel
./scripts/aura-logic-audit.sh --profile full-reasoning-audit --limit-per-category 5
```

The auditor never starts, restarts or edits the stack, and never changes production code.
Output: `report.md`, `report.json`, `result.json`, Inspect `.eval` logs.

## Profiles (`qa/logic_audit/profiles/`)

`logic-basic`, `logic-advanced`, `logic-formal`, `context-consistency`, `memory-reasoning`,
`planning`, `agent-reasoning`, `tool-decision`, `full-reasoning-audit`.

## Rules the auditor holds itself to

- A test is reported passed only if it executed and passed; skipped/unreachable is `not tested`.
- Local only: no external AI APIs or hosted judges. An egress guard refuses non-allowlisted hosts
  in the auditor process and telemetry is switched off. It does **not** observe the gateway's own
  egress; use the repo's `ai-egress` suite for that.
- Correctness comes from the final `ANSWER:` line and verified artefacts, never from how
  convincing or long an explanation is. No private chain-of-thought is requested or scored.
- Outcome classes stay separate (wrong answer, invalid artefact, format failure, abstained,
  infra error, wrong/missing/unneeded tool, unsafe execution). Infra errors are excluded from
  accuracy and listed.
- Verdict `too_few` below n=5 per slice. Wilson intervals, majority-label baseline, exact McNemar
  for model-vs-kernel pairs.
- "Confirmed defect" = deterministic evidence only. Measured weaknesses stay "findings".

## Datasets

- `data/aura-logic-v1/` (2088 items): generated, every label re-verified by two independent
  resolvers, reproducible byte for byte from `aura_logic/datasets/build.py`.
- External sets are **opt-in** (`aura_logic/datasets/fetch.py`): license-gated, SHA-256 locked,
  stored under `data/external/` (git-ignored). In the reference run, ProofWriter and PlanBench were
  not used (mirror declares no license); LogicGame and RuleArena could not be located; ACPBench-Hard
  and ARC-AGI-2 were not usable. The report lists these under "Not tested".

- `aura-memory-v1` (generated, 60 items): multi-turn memory. Facts arrive one per turn in one
  session, only the final answer is graded, and labels come from the same two resolvers as the
  context set. Each case runs at `near` (facts inside the default 4-message verbatim window) and
  `far` (older than the window). By default only the last 4 messages reach the prompt and summaries
  start at 20 stored messages, so `far` items measure that configuration limit, not only the model;
  `tests/logic_invariants/test_memory_multiturn.py` pins it (M-1b) and shows that widening
  `MEMORY_PROMPT_HISTORY_MESSAGES` removes it (M-1c). Dataset and solver are covered by the harness
  suite; **no model run on this dataset has been executed yet.**

## Architecture invariants

`aura_backend/tests/logic_invariants/`. Gap **T-2** (was: `SessionCheckpoint` carried no taint,
`recall_session_checkpoint` was untagged and could read another session by id, so untrusted content
can come back without provenance). **Fixed 2026-12-04**: `SessionCheckpoint.tainted` is set when the
checkpoint is written, `recall_session_checkpoint` taints the reading turn, and the new `may_taint`
tool tag makes the schedulers order it before taint-gated calls. The test is now an ordinary
regression test (no xfail). Residual: checkpoints saved before the fix carry no taint flag and read
as clean.

## CI

`.github/workflows/logic-audit.yml`: a deterministic PR job (no model) and a manual `model-run`.
It is **not** registered in `qa/config/suites.toml`: that registry's container/parser contract was
not exercised for this suite, so wiring it would be unverified.

## What a green run means

`deterministic` green = formal engines, dataset reproducibility, scorers and invariants hold. It
says nothing about model quality. A model run is evidence only for the model, sample size and
paths it covered; read the "Not tested" section first.
