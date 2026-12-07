"""Dataset guarantees: verified labels, deterministic rebuilds, paraphrase invariance, no shortcut labels."""
import collections
import copy
import functools

import pytest

from aura_logic.datasets import generators as G


@functools.lru_cache(maxsize=1)
def _items():
    return G.build(seeds=12, variants=3)


def test_every_item_reverifies_against_the_formal_engines():
    bad = [(i["id"], why) for i in _items() for ok, why in [G.verify_item(i)] if not ok]
    assert not bad, bad[:5]


def test_a_tampered_label_is_always_rejected():
    flip = {"True": "False", "False": "True", "Unknown": "True", "Uncertain": "True", "Yes": "No", "No": "Yes",
            "Valid": "Invalid", "Invalid": "Valid", "Reachable": "Unreachable", "Unreachable": "Reachable",
            "Executable": "Deadlock", "Deadlock": "Executable", "Refuted": "Not refuted", "Not refuted": "Refuted"}
    checked = 0
    for it in _items():
        if it["variant"] or it["answer_format"] in ("plan", "proof"):
            continue
        t = copy.deepcopy(it)
        t["target"] = flip.get(t["target"], str(int(t["target"]) + 1) if t["target"].lstrip("-").isdigit() else "ZZZ")
        assert not G.verify_item(t)[0], it["id"]
        checked += 1
    assert checked > 100


def test_build_is_deterministic():
    a = G.build(seeds=4, variants=2)
    b = G.build(seeds=4, variants=2)
    assert a == b


def test_ids_are_unique_and_variants_share_structure_but_not_wording():
    ids = [i["id"] for i in _items()]
    assert len(ids) == len(set(ids))
    groups = collections.defaultdict(list)
    for it in _items():
        groups[it["group"]].append(it)
    differing = 0
    for g, members in groups.items():
        if members[0]["answer_format"] == "set":      # names change with the vocabulary; the size must not
            assert len({len(m["witness"]["answer"]) for m in members}) == 1, g
        else:
            assert len({m["target"] for m in members}) == 1, f"{g}: paraphrases disagree on the answer"
        if len({m["prompt"] for m in members}) > 1:
            differing += 1
    assert differing / len(groups) > 0.9, "variants are not actually rewording the problems"


def test_no_category_can_be_aced_by_a_constant_answer():
    by = collections.defaultdict(collections.Counter)
    for it in _items():
        if it["variant"] == 0 and it["answer_format"] not in ("plan", "proof", "number", "set", "choice_set"):
            by[it["category"]][it["target"]] += 1
    for cat, c in by.items():
        share = max(c.values()) / sum(c.values())
        assert share <= 0.70, f"{cat}: constant answer scores {share:.0%}"


REQUIRED = {  # every capability the brief names must have at least one category
    "propositional": {"modus_ponens", "modus_tollens", "double_negation", "contradiction_detection",
                      "logical_equivalence", "implication_entailment", "boolean_evaluation", "underdetermined"},
    "fol": {"quantified_syllogism", "quantifier_scope"},
    "rules": {"multihop_deduction", "proof_certificate"},
    "planning": {"plan_generation", "plan_validation", "state_progression", "action_applicability", "reachability",
                 "dag_dependency_set", "dag_executability"},
    "constraints": {"numeric_constraints", "numeric_feasibility", "temporal_reasoning"},
    "causal": {"causal_intervention", "causal_consistency"},
    "induction": {"inductive_sequence", "abductive_explanation", "hypothesis_evaluation"},
}


def test_required_capability_coverage():
    for fam, cats in REQUIRED.items():
        assert cats <= set(G.CATEGORIES), (fam, cats - set(G.CATEGORIES))
        assert all(G.CATEGORIES[c] == fam for c in cats)


def test_depth_actually_varies_for_compositional_categories():
    for cat in ("modus_ponens", "multihop_deduction", "plan_generation"):
        depths = {i["depth"] for i in _items() if i["category"] == cat}
        assert len(depths) >= 3, (cat, depths)
