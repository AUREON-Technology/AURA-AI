# Prompt cleanup (KAN-148) -- 2026-12-08

Review of every template in `aura_backend/aura_core/prompts/library.py` for duplication, stale tool
references and contradictions, with `evaluation/prompt_budget_eval.py` before and after.

## What the review found

| Finding | Kind | Action |
|---|---|---|
| `task.plan_decomposition` said `"kind"` must be *exactly* `tool` or `respond`, then (on an authoring turn) told the model to add a `generate` step | contradiction | 1.5.0: an authoring-only line says `generate` is the one exception, for a file's contents. The plain prompt is unchanged. |
| `system.engineer` (paired desktop) said to run commands "directly" while its closing line says "planning runs tools, not you"; a model's own tool-call frames execute nothing (ADR-006) | contradiction | 1.5.0: "(the plan runs them)" |
| the closing `Tools: ... Answer in prose; planning runs tools, not you.` block was copied into 10 templates | duplication | one constant, `_TOOLS_PROSE`. Every rendered body is byte-identical to before (checked by comparing all registered bodies against `HEAD`). |
| tool names in prompts (`write_file`, `edit_file`, `run_command`, `open_workspace`, `list_workspaces`, `destroy_workspace`, `clone_repository`, `search_knowledge`) | stale references | none stale; `tests/unit/test_prompt_cleanup.py` now fails if one stops being granted to a persona |
| `task.*` prompts without a caller | dead prompts | none: all six have a caller |
| orchestrator `user_profile`, delegation line | original KAN-65 items | already done in `system.orchestrator` 1.3.0 |

## Numbers (`--cap 400 --top-k 2 --chars 280`, hash embedder, deterministic)

| | before | after |
|---|---|---|
| total template body chars (latest version of 16 templates) | 16 340 | 16 454 (+114, +0.7 %) |
| `system.engineer` chars / `task.plan_decomposition` chars | 3 201 / 2 517 | 3 207 / 2 625 |
| `retrieved_hit` | 0.6 | 0.6 |
| `evidence_in_prompt` | 0.0 | 0.0 |
| prompt tokens, mean / p95 | 543.2 / 1 704 | 545.8 / 1 716 |

This change fixes correctness, it does **not** shrink the prompts: the prompt got slightly longer
(the authoring line is only sent on an authoring turn). `evidence_in_prompt` stays 0.0 at the
400-token cap exactly as `PROMPT_BUDGET_EVAL_2026-11-22.md` found; this is not a fix for that.

## Not covered

- Behaviour with a real model. These numbers come from the echo provider; whether the exception
  line changes what the CPU model emits on an authoring turn is unmeasured.
- The previous `system.engineer` 1.4.0 and `task.plan_decomposition` 1.4.0 are no longer
  registered, so a deployment that pinned either by version must pin 1.5.0.

Tests: `tests/unit/test_prompt_cleanup.py` (3, two of them fail on the old prompts); 662 passed across
it, the planning, authoring, prompt-budget, prompt-hygiene, kernel-integrity and architecture suites.
