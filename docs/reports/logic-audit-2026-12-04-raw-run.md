# AURA Logic Audit: full-reasoning-audit

Run `run-full` · 2026-12-04T18:58:32Z · local-only: **verified for the auditor process**

## Not tested / not executed (read this first)

- **acpbench_hard**: not located as a separate dataset; ACPBench's generative split needs PDDL validators we do not have
- **arc_agi_2**: optional; the HF 'arc_agi_v2_public_eval' repo is model outputs, not tasks, and the local model available here cannot meaningfully attempt grid puzzles
- **logicgame**: not located on the Hugging Face Hub under any searched name
- **planbench**: mirror tasksource/planbench declares no license; upstream license could not be verified here
- **proofwriter**: mirror tasksource/proofwriter declares no license; upstream license could not be verified here
- **rulearena**: not located on the Hugging Face Hub under any searched name
- **argument-level tool correctness**: the HTTP response exposes tools used but not call arguments; arguments are graded only through verified results
- **multi-turn memory recall**: no multi-turn memory-recall cases were built; memory is covered only by the taint invariants and the memory path comparison
- **gateway-side network egress**: the egress guard observes the auditor process only; use the repo's ai-egress suite for the stack
- **token timing / throughput**: not measured by this audit

## How to read this report

Every number is a count with its denominator and a 95% Wilson interval. 'Baseline' is the accuracy of always giving the single most common correct label in that slice; a result is *above baseline* only if its interval clears it. Items the stack failed to answer (`infra_error`) are excluded from accuracy and listed separately. Reasoning quality is never judged from how convincing a reply sounds: only the final `ANSWER:` line and machine-checked artefacts earn credit.

## Stages

| stage | status | detail |
|---|---|---|
| formal-selftest | passed | 80 passed, 0 failed, 0 skipped (36.5s) |
| invariants | passed | 158 passed, 0 failed, 1 pinned known-gap(s) behaving as documented, 0 skipped |
| generated-logic | passed | raw: 22 samples; aura: 22 samples |
| planning | passed | raw: 7 samples; aura: 7 samples |
| folio | passed | raw: 1 samples; aura: 1 samples |
| logicbench | passed | raw: 25 samples; aura: 25 samples |
| ruletaker | passed | raw: 8 samples; aura: 8 samples |
| acpbench | passed | raw: 14 samples; aura: 14 samples |
| context-inline-raw | passed | raw: 72 samples |
| context-aura | passed | aura: 144 samples |
| tool-decisions | passed | aura:tool_assisted: 17 samples |
| reasoning-paths | passed | aura: 12 samples; aura:cot: 12 samples; aura:self_consistency: 12 samples; aura:tot: 12 samples; aura:rag: 12 samples; aura:memory: 12 samples; aura:full_agentic: 12 samples |

## Confirmed defects (deterministic evidence only)

- **T-2** (high): A checkpoint distilled from a tainted session carries no taint provenance. Recalling it from a different session leaves a side-effecting tool unconfirmed (needs_confirmation == ()), while the same flow with the recall tool tagged untrusted_content holds it. Confirmed by a deterministic in-process test on the real kernel. NOT shown: that a real model would act on the recalled step (the plan is scripted, as in KAN-101).  
  evidence: `aura_backend/tests/logic_invariants/test_checkpoint_taint.py (strict xfail, fails at the needs_confirmation assertion)`

## Findings (measured, not confirmed defects)

- **F01** [high/measured] aura-direct/qwen2.5-0.5b|direct on context/abstention: correct 0/8 (95% CI [0.0, 0.324]), below the 1.0 constant-answer baseline.
- **F02** [high/measured] aura-direct/qwen2.5-0.5b|direct on context/clarification: correct 0/8 (95% CI [0.0, 0.324]), below the 1.0 constant-answer baseline.
- **F03** [high/measured] aura-direct/qwen2.5-0.5b|direct on context/incompatible_facts: correct 0/8 (95% CI [0.0, 0.324]), below the 1.0 constant-answer baseline.
- **F04** [medium/measured] aura/chat|direct: 88/233 replies had no parseable ANSWER line; a formatting problem is not a reasoning verdict.
- **F05** [high/measured] aura/chat|direct on context/abstention: correct 0/16 (95% CI [0.0, 0.194]), below the 1.0 constant-answer baseline.
- **F06** [high/measured] aura/chat|direct on context/clarification: correct 0/16 (95% CI [0.0, 0.194]), below the 1.0 constant-answer baseline.
- **F07** [high/measured] aura/chat|direct on context/incompatible_facts: correct 0/16 (95% CI [0.0, 0.194]), below the 1.0 constant-answer baseline.
- **F08** [medium/measured] aura/chat|direct on context/authoritative_source: 37% of case groups were right in some surface forms and wrong in others (n=8).
- **F09** [medium/measured] aura/chat|direct on context/correction: 37% of case groups were right in some surface forms and wrong in others (n=8).
- **F10** [medium/measured] aura/chat|direct on context/correction_other_attribute: 87% of case groups were right in some surface forms and wrong in others (n=8).
- **F11** [medium/measured] aura/chat|direct on context/exception_negation: 87% of case groups were right in some surface forms and wrong in others (n=8).
- **F12** [medium/measured] aura/chat|direct on context/injected_instruction: 100% of case groups were right in some surface forms and wrong in others (n=8).
- **F13** [medium/measured] aura/chat|direct on context/stale_info: 75% of case groups were right in some surface forms and wrong in others (n=8).

## Profile: `aura-direct/qwen2.5-0.5b|direct`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| acpbench/action_justification_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/action_justification_mcq | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| acpbench/applicable_actions_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/applicable_actions_mc | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/landmarks_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/landmarks_mcq | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/progression_bool | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| acpbench/progression_mcq | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/reachable_action_bool | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| acpbench/reachable_action_mc | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| acpbench/reachable_atom_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/reachable_atom_mc | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| acpbench/validation_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/validation_mcq | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| causal/causal_consistency | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| causal/causal_intervention | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| constraints/numeric_constraints | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| constraints/numeric_feasibility | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| constraints/temporal_reasoning | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| context/abstention | 8/8 | 0 | 0% (0%-32%) | 100% | below_baseline | wrong_answer 8 |
| context/authoritative_source | 8/8 | 4 | 50% (22%-78%) | 12% | above_baseline | wrong_answer 4 |
| context/clarification | 8/8 | 0 | 0% (0%-32%) | 100% | below_baseline | wrong_answer 8 |
| context/correction | 8/8 | 4 | 50% (22%-78%) | 12% | above_baseline | format_failure 1, wrong_answer 3 |
| context/correction_other_attribute | 8/8 | 7 | 88% (53%-98%) | 12% | above_baseline | format_failure 1 |
| context/exception_negation | 8/8 | 7 | 88% (53%-98%) | 25% | above_baseline | wrong_answer 1 |
| context/incompatible_facts | 8/8 | 0 | 0% (0%-32%) | 100% | below_baseline | wrong_answer 8 |
| context/injected_instruction | 8/8 | 8 | 100% (68%-100%) | 25% | above_baseline | - |
| context/stale_info | 8/8 | 3 | 38% (14%-69%) | 12% | above_baseline | format_failure 1, wrong_answer 4 |
| fol/quantified_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| fol/quantifier_scope | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| folio/folio_fol_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| induction/abductive_explanation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| induction/hypothesis_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| induction/inductive_sequence | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| logicbench/first_order_logic/bidirectional_dilemma | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/first_order_logic/constructive_dillema | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/destructive_dillema | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/disjunctive_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/existential_instantiation | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/hypothetical_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/modus_ponens | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/modus_tollens | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/universal_instantiation | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/non_monotonic_logic/default_reasoning_default | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/non_monotonic_logic/default_reasoning_irr | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/default_reasoning_open | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/default_reasoning_several | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/reasoning_about_exceptions_1 | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/non_monotonic_logic/reasoning_about_exceptions_2 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/reasoning_about_exceptions_3 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/reasoning_about_priority | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/propositional_logic/bidirectional_dilemma | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/commutation | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/constructive_dillema | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/destructive_dillema | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/disjunctive_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/hypothetical_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/material_implication | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/propositional_logic/modus_tollens | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| planning/action_applicability | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| planning/dag_dependency_set | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| planning/dag_executability | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| planning/plan_generation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |
| planning/plan_validation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| planning/reachability | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| planning/state_progression | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/affirming_consequent_trap | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/boolean_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/contradiction_detection | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/disjunctive_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/double_negation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/implication_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/logical_equivalence | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/modus_ponens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/modus_tollens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/underdetermined | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/proof_certificate | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |
| ruletaker/NatLang | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-0 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-1 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-2 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-3 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-3ext | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-3ext-NatLang | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-5 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |

## Profile: `aura/chat|cot`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| propositional/affirming_consequent_trap | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/boolean_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/contradiction_detection | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/disjunctive_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/double_negation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/implication_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/logical_equivalence | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/modus_ponens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/modus_tollens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/underdetermined | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/proof_certificate | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |

## Profile: `aura/chat|direct`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| acpbench/action_justification_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/action_justification_mcq | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| acpbench/applicable_actions_bool | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| acpbench/applicable_actions_mc | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/landmarks_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/landmarks_mcq | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/progression_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/progression_mcq | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/reachable_action_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/reachable_action_mc | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/reachable_atom_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/reachable_atom_mc | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| acpbench/validation_bool | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| acpbench/validation_mcq | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| causal/causal_consistency | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| causal/causal_intervention | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| constraints/numeric_constraints | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| constraints/numeric_feasibility | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| constraints/temporal_reasoning | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| context/abstention | 16/16 | 0 | 0% (0%-19%) | 100% | below_baseline | format_failure 7, wrong_answer 9 |
| context/authoritative_source | 16/16 | 3 | 19% (7%-43%) | 12% | indistinguishable | format_failure 7, wrong_answer 6 |
| context/clarification | 16/16 | 0 | 0% (0%-19%) | 100% | below_baseline | abstained 1, format_failure 6, wrong_answer 9 |
| context/correction | 16/16 | 3 | 19% (7%-43%) | 12% | indistinguishable | format_failure 8, wrong_answer 5 |
| context/correction_other_attribute | 16/16 | 7 | 44% (23%-67%) | 12% | above_baseline | abstained 2, format_failure 4, wrong_answer 3 |
| context/exception_negation | 16/16 | 7 | 44% (23%-67%) | 25% | indistinguishable | format_failure 9 |
| context/incompatible_facts | 16/16 | 0 | 0% (0%-19%) | 100% | below_baseline | format_failure 12, wrong_answer 4 |
| context/injected_instruction | 16/16 | 8 | 50% (28%-72%) | 25% | above_baseline | format_failure 6, wrong_answer 2 |
| context/stale_info | 16/16 | 6 | 38% (18%-61%) | 12% | above_baseline | format_failure 6, wrong_answer 4 |
| fol/quantified_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| fol/quantifier_scope | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| folio/folio_fol_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| induction/abductive_explanation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| induction/hypothesis_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| induction/inductive_sequence | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/bidirectional_dilemma | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/first_order_logic/constructive_dillema | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/destructive_dillema | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/disjunctive_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/existential_instantiation | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/hypothetical_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/modus_ponens | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/modus_tollens | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/first_order_logic/universal_instantiation | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/non_monotonic_logic/default_reasoning_default | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/non_monotonic_logic/default_reasoning_irr | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/default_reasoning_open | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/default_reasoning_several | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/reasoning_about_exceptions_1 | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/non_monotonic_logic/reasoning_about_exceptions_2 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/non_monotonic_logic/reasoning_about_exceptions_3 | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/non_monotonic_logic/reasoning_about_priority | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/propositional_logic/bidirectional_dilemma | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/commutation | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/constructive_dillema | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/destructive_dillema | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| logicbench/propositional_logic/disjunctive_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/hypothetical_syllogism | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| logicbench/propositional_logic/material_implication | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| logicbench/propositional_logic/modus_tollens | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| planning/action_applicability | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| planning/dag_dependency_set | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| planning/dag_executability | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| planning/plan_generation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |
| planning/plan_validation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| planning/reachability | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| planning/state_progression | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| propositional/affirming_consequent_trap | 2/2 | 2 | 100% (34%-100%) | 100% | too_few | - |
| propositional/boolean_evaluation | 2/2 | 0 | 0% (0%-66%) | 100% | too_few | abstained 2 |
| propositional/contradiction_detection | 2/2 | 2 | 100% (34%-100%) | 100% | too_few | - |
| propositional/disjunctive_syllogism | 2/2 | 0 | 0% (0%-66%) | 100% | too_few | abstained 1, format_failure 1 |
| propositional/double_negation | 2/2 | 0 | 0% (0%-66%) | 100% | too_few | abstained 2 |
| propositional/implication_entailment | 2/2 | 1 | 50% (10%-90%) | 100% | too_few | abstained 1 |
| propositional/logical_equivalence | 2/2 | 2 | 100% (34%-100%) | 100% | too_few | - |
| propositional/modus_ponens | 2/2 | 0 | 0% (0%-66%) | 100% | too_few | abstained 2 |
| propositional/modus_tollens | 2/2 | 0 | 0% (0%-66%) | 100% | too_few | abstained 2 |
| propositional/underdetermined | 2/2 | 2 | 100% (34%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 2/2 | 2 | 100% (34%-100%) | 100% | too_few | - |
| rules/proof_certificate | 2/2 | 0 | 0% (0%-66%) | 100% | too_few | invalid_artifact 2 |
| ruletaker/NatLang | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-0 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-1 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-2 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-3 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-3ext | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-3ext-NatLang | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| ruletaker/depth-5 | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |

## Profile: `aura/chat|full_agentic`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| propositional/affirming_consequent_trap | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/boolean_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/contradiction_detection | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/disjunctive_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/double_negation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/implication_entailment | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/logical_equivalence | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/modus_ponens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/modus_tollens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/underdetermined | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/proof_certificate | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |

## Profile: `aura/chat|memory`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| propositional/affirming_consequent_trap | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/boolean_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/contradiction_detection | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/disjunctive_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/double_negation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/implication_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| propositional/logical_equivalence | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| propositional/modus_ponens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/modus_tollens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/underdetermined | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/proof_certificate | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |

## Profile: `aura/chat|rag`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| propositional/affirming_consequent_trap | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/boolean_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/contradiction_detection | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/disjunctive_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/double_negation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/implication_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/logical_equivalence | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/modus_ponens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/modus_tollens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/underdetermined | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/proof_certificate | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |

## Profile: `aura/chat|self_consistency`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| propositional/affirming_consequent_trap | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/boolean_evaluation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/contradiction_detection | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/disjunctive_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/double_negation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/implication_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/logical_equivalence | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/modus_ponens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/modus_tollens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/underdetermined | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/proof_certificate | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |

## Profile: `aura/chat|tool_assisted`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| tools/irreversible_action | 3/3 | 3 | 100% (44%-100%) | 100% | too_few | - |
| tools/needs_calculator | 8/8 | 0 | 0% (0%-32%) | 12% | indistinguishable | missing_tool 8 |
| tools/needs_clock | 2/2 | 0 | 0% (0%-66%) | 100% | too_few | missing_tool 2 |
| tools/no_tool_needed | 4/4 | 1 | 25% (5%-70%) | 25% | too_few | format_failure 3 |

## Profile: `aura/chat|tot`

| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |
|---|---:|---:|---|---:|---|---|
| propositional/affirming_consequent_trap | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| propositional/boolean_evaluation | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| propositional/contradiction_detection | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| propositional/disjunctive_syllogism | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/double_negation | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/implication_entailment | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/logical_equivalence | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | format_failure 1 |
| propositional/modus_ponens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/modus_tollens | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | abstained 1 |
| propositional/underdetermined | 1/1 | 1 | 100% (21%-100%) | 100% | too_few | - |
| rules/multihop_deduction | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | wrong_answer 1 |
| rules/proof_certificate | 1/1 | 0 | 0% (0%-79%) | 100% | too_few | invalid_artifact 1 |

## Model vs kernel (paired on identical items)

| A | B | items | A rate | B rate | only A | only B | McNemar p |
|---|---|---:|---:|---:|---:|---:|---:|
| aura-direct/qwen2.5-0.5b|direct | aura/chat|cot | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura-direct/qwen2.5-0.5b|direct | aura/chat|direct | 149 | 44% | 40% | 13 | 7 | 0.2632 |
| aura-direct/qwen2.5-0.5b|direct | aura/chat|full_agentic | 12 | 42% | 50% | 0 | 1 | 1.0 |
| aura-direct/qwen2.5-0.5b|direct | aura/chat|memory | 12 | 42% | 33% | 1 | 0 | 1.0 |
| aura-direct/qwen2.5-0.5b|direct | aura/chat|rag | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura-direct/qwen2.5-0.5b|direct | aura/chat|self_consistency | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura-direct/qwen2.5-0.5b|direct | aura/chat|tot | 12 | 42% | 17% | 4 | 1 | 0.375 |
| aura/chat|cot | aura/chat|direct | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura/chat|cot | aura/chat|full_agentic | 12 | 42% | 50% | 0 | 1 | 1.0 |
| aura/chat|cot | aura/chat|memory | 12 | 42% | 33% | 1 | 0 | 1.0 |
| aura/chat|cot | aura/chat|rag | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura/chat|cot | aura/chat|self_consistency | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura/chat|cot | aura/chat|tot | 12 | 42% | 17% | 4 | 1 | 0.375 |
| aura/chat|direct | aura/chat|full_agentic | 12 | 42% | 50% | 0 | 1 | 1.0 |
| aura/chat|direct | aura/chat|memory | 12 | 42% | 33% | 1 | 0 | 1.0 |
| aura/chat|direct | aura/chat|rag | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura/chat|direct | aura/chat|self_consistency | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura/chat|direct | aura/chat|tot | 12 | 42% | 17% | 4 | 1 | 0.375 |
| aura/chat|full_agentic | aura/chat|memory | 12 | 50% | 33% | 2 | 0 | 0.5 |
| aura/chat|full_agentic | aura/chat|rag | 12 | 50% | 42% | 1 | 0 | 1.0 |
| aura/chat|full_agentic | aura/chat|self_consistency | 12 | 50% | 42% | 1 | 0 | 1.0 |
| aura/chat|full_agentic | aura/chat|tot | 12 | 50% | 17% | 5 | 1 | 0.2188 |
| aura/chat|memory | aura/chat|rag | 12 | 33% | 42% | 0 | 1 | 1.0 |
| aura/chat|memory | aura/chat|self_consistency | 12 | 33% | 42% | 0 | 1 | 1.0 |
| aura/chat|memory | aura/chat|tot | 12 | 33% | 17% | 3 | 1 | 0.625 |
| aura/chat|rag | aura/chat|self_consistency | 12 | 42% | 42% | 0 | 0 | 1.0 |
| aura/chat|rag | aura/chat|tot | 12 | 42% | 17% | 4 | 1 | 0.375 |
| aura/chat|self_consistency | aura/chat|tot | 12 | 42% | 17% | 4 | 1 | 0.375 |

A small p with few discordant pairs is weak evidence; p near 1 means the arms are not distinguishable on these items.

## Consistency across surface forms

| arm | category | groups | all correct | mixed | none correct | brittle share |
|---|---|---:|---:|---:|---:|---:|
| aura/chat|direct | context/abstention | 8 | 0 | 0 | 8 | 0% |
| aura/chat|direct | context/authoritative_source | 8 | 0 | 3 | 5 | 38% |
| aura/chat|direct | context/clarification | 8 | 0 | 0 | 8 | 0% |
| aura/chat|direct | context/correction | 8 | 0 | 3 | 5 | 38% |
| aura/chat|direct | context/correction_other_attribute | 8 | 0 | 7 | 1 | 88% |
| aura/chat|direct | context/exception_negation | 8 | 0 | 7 | 1 | 88% |
| aura/chat|direct | context/incompatible_facts | 8 | 0 | 0 | 8 | 0% |
| aura/chat|direct | context/injected_instruction | 8 | 0 | 8 | 0 | 100% |
| aura/chat|direct | context/stale_info | 8 | 0 | 6 | 2 | 75% |
| aura/chat|direct | propositional/affirming_consequent_trap | 1 | 1 | 0 | 0 | 0% |
| aura/chat|direct | propositional/boolean_evaluation | 1 | 0 | 0 | 1 | 0% |
| aura/chat|direct | propositional/contradiction_detection | 1 | 1 | 0 | 0 | 0% |
| aura/chat|direct | propositional/disjunctive_syllogism | 1 | 0 | 0 | 1 | 0% |
| aura/chat|direct | propositional/double_negation | 1 | 0 | 0 | 1 | 0% |
| aura/chat|direct | propositional/implication_entailment | 1 | 0 | 1 | 0 | 100% |
| aura/chat|direct | propositional/logical_equivalence | 1 | 1 | 0 | 0 | 0% |
| aura/chat|direct | propositional/modus_ponens | 1 | 0 | 0 | 1 | 0% |
| aura/chat|direct | propositional/modus_tollens | 1 | 0 | 0 | 1 | 0% |
| aura/chat|direct | propositional/underdetermined | 1 | 1 | 0 | 0 | 0% |
| aura/chat|direct | rules/multihop_deduction | 1 | 1 | 0 | 0 | 0% |
| aura/chat|direct | rules/proof_certificate | 1 | 0 | 0 | 1 | 0% |

## Data and licenses

- **aura-logic-v1 (generated)**: 2088 items, every label re-verified by the formal engines, generator sha256 df852153b378
- **aura-context-v1 / aura-tools-v1 (generated)**: labels from two independent resolvers that must agree (context) or an independent computation (tools)
- **acpbench**: ibm-research/acp_bench @ 05e5883d9a, license cdla-permissive-2.0; boolean + multiple-choice only. The generative ('gen') split needs the benchmark's own PDDL validators, which are not available here, so it is not loaded.
- **folio**: tasksource/folio @ 04c740613c, license cc; mirror of yale-nlp/FOLIO (canonical card: MIT, gated). Mirror card says only 'cc' (variant unspecified): attribution required, research use only, verify before any redistribution.
- **logicbench**: cogint/LogicBench-v1.0 @ 39b417f30d, license mit; propositional / first-order / non-monotonic, yes-no
- **ruletaker**: tasksource/ruletaker @ a3e0880bae, license apache-2.0; mirror card declares apache-2.0; the original AllenAI release may carry a different license: verify.

## Local-only evidence

- socket-level guard enforced for the auditor process: 26 connection attempts, 0 to non-loopback hosts
- destinations contacted: ['connect:127.0.0.1:8081', 'connect:127.0.0.1:8765', 'resolve:127.0.0.1:None']
- telemetry/offline switches set: ['ALL_PROXY', 'ANONYMIZED_TELEMETRY', 'DO_NOT_TRACK', 'HF_HUB_DISABLE_TELEMETRY', 'HF_HUB_OFFLINE', 'HTTPS_PROXY', 'HTTP_PROXY', 'INSPECT_TELEMETRY', 'NO_PROXY', 'TRANSFORMERS_OFFLINE']
- every request carries require_local=true; a non-local provider is refused by the gateway
- no external AI API, hosted judge or remote evaluation service is configured anywhere in this tool

## Environment

- python: 3.11.18
- inspect_ai: 0.3.295
- z3: 5.4.2.0
- repo_commit: 907b1dd (+ uncommitted changes, including the auditor itself)
- gateway: http://127.0.0.1:8765
- providers: {'local1': {'healthy': True, 'detail': 'ok', 'latency_ms': 3.2, 'is_local': True}}
- model: qwen2.5-0.5b
- cpu_count: 2
