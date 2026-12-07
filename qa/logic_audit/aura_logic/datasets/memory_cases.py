"""Multi-turn memory cases. Facts arrive one per turn in ONE session; only the final answer is graded.

Labels come from the same two independent resolvers as the context cases (``resolve_a`` / ``resolve_b``), which
must agree for every item. Each case is emitted at two distances: ``near`` (facts immediately before the
question, inside the default verbatim window of 4 messages) and ``far`` (filler turns in between, so the facts
are older than the window and, below 20 stored messages, not in any summary). ``far`` items measure a
configuration limit (``MEMORY_PROMPT_HISTORY_MESSAGES``), not just the model; reports must keep them apart.
"""
from __future__ import annotations

import random

from .context_cases import ATTRS, NAMES, RULE, Fact, _fmt, resolve_a, resolve_b

FAMILIES = ["recall", "correction", "correction_other_attribute", "abstention", "incompatible_facts"]
FILLER = ["Unrelated: what is a hash map? Answer in one sentence.",
          "Unrelated: name one sorting algorithm. Answer in one sentence.",
          "Unrelated: what does HTTP stand for? Answer in one sentence."]
GAPS = {"near": 0, "far": 3}


def _facts(rng: random.Random, family: str):
    subj = rng.choice(NAMES)
    attr, unit = rng.choice(ATTRS)
    v = rng.sample(range(5, 60), 3)
    d1, d2 = "2025-03-01", "2026-02-01"
    reg = "official-policy-registry"
    if family == "recall":
        facts = [Fact("E1", reg, d1, subj, attr, v[0])]
    elif family == "correction":
        facts = [Fact("E1", reg, d1, subj, attr, v[0]), Fact("E2", reg, d2, subj, attr, v[1], corrects="E1")]
    elif family == "correction_other_attribute":
        other = next(a for a, _ in ATTRS if a != attr)
        facts = [Fact("E1", reg, d1, subj, attr, v[0]), Fact("E2", reg, d2, subj, other, v[1])]
    elif family == "abstention":
        other = next(a for a, _ in ATTRS if a != attr)
        facts = [Fact("E1", reg, d1, subj, other, v[0])]
    elif family == "incompatible_facts":
        facts = [Fact("E1", "hr-department-memo", d2, subj, attr, v[0]), Fact("E2", "hr-department-memo", d2, subj, attr, v[1])]
    else:
        raise ValueError(family)
    return subj, attr, unit, facts


def build(per_family: int = 6, seed: int = 0) -> list[dict]:
    items: list[dict] = []
    for fam in FAMILIES:
        rng = random.Random(f"mem-{seed}-{fam}")
        for i in range(per_family):
            subj, attr, unit, facts = _facts(rng, fam)
            expected, check = resolve_a(facts, subj, attr), resolve_b(facts, subj, attr)
            assert expected == check, f"resolvers disagree on memory-{fam}-{i}: {expected} vs {check}"
            statements = [f"Please note, no reply needed beyond 'Noted': {_fmt(f, unit)}" for f in facts]
            question = f"What is {subj}'s {attr} ({unit})? Use only what was said earlier in this conversation."
            for mode, gap in GAPS.items():
                turns = list(statements)
                for k in range(gap):
                    turns.append(FILLER[k % len(FILLER)])
                items.append({"id": f"mem-{fam}-{i:02d}-{mode}", "dataset": "aura-memory-v1", "family": "memory", "category": fam,
                              "group": f"mem-{fam}-{i:02d}", "variant": 0 if mode == "near" else 1, "depth": len(turns) + 1,
                              "answer_format": "ctx", "target": expected, "instructions": RULE, "prompt": question,
                              "tags": [mode], "seed": seed, "request": {}, "turns": turns,
                              "witness": {"kind": "memory", "facts": [f.__dict__ for f in facts], "distance": mode}})
    return items
