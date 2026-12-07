"""Seeded, witness-backed generators for the AURA reasoning datasets (``aura-logic-v1``).

Design rules
------------
* **Structure comes from the seed alone; wording comes from the variant.** ``generate(cat, seed, v)``
  always produces the same logical problem for every ``v`` and a different surface form
  (template choice, and for ``v >= 2`` fresh invented vocabulary). Items sharing ``group`` are
  paraphrases of one another, so inconsistency across a group is measurable.
* **Labels are computed, never written.** Each generator derives its target from the formal
  verifiers in :mod:`aura_logic.formal` and :func:`verify_item` re-derives it independently from the
  stored witness. A dataset that fails ``verify_item`` is not publishable.
* **Witnesses travel with the item** so scorers validate a model's *answer artefact* (a plan, a
  counter-model, a proof certificate) independently of its prose.
"""

from __future__ import annotations

import itertools
import random
from typing import Callable

from ..formal import constraints as C
from ..formal import fol
from ..formal import planning as PL
from ..formal import propositional as P
from ..formal import rules as R
from . import nl

DATASET = "aura-logic-v1"

CATEGORIES: dict[str, str] = {}      # name -> family (filled by @category)
_GEN: dict[str, Callable] = {}


def category(name: str, family: str):
    def deco(fn):
        CATEGORIES[name] = family
        _GEN[name] = fn
        return fn
    return deco


def _item(cat: str, seed: int, variant: int, prompt: str, target: str, fmt: str, witness: dict,
          depth: int = 1, tags: tuple[str, ...] = ()) -> dict:
    return {
        "id": f"{cat}-{seed:05d}-v{variant}", "dataset": DATASET, "category": cat,
        "family": CATEGORIES[cat], "group": f"{cat}-{seed:05d}", "seed": seed, "variant": variant,
        "depth": depth, "prompt": prompt.strip(), "answer_format": fmt, "target": target,
        "instructions": nl.INSTRUCTIONS.get(fmt, ""), "witness": witness, "tags": list(tags),
    }


_CTX = {"cat": ""}


def _vocab(seed: int, variant: int) -> random.Random:
    # Category is part of the key so one seed does not reuse the same invented words everywhere.
    return random.Random(f"vocab-{_CTX['cat']}-{seed}-{variant // 2}")


# ====================================================================================== propositional
class _Atoms:
    """Atoms rendered as 'the <noun> is <adj>' with a stable id p0, p1, ..."""

    def __init__(self, vrng: random.Random, n: int) -> None:
        ns, adjs = nl.words(vrng, n), nl.adjectives(vrng, n)
        self.text = [(ns[i], adjs[i]) for i in range(n)]

    def pos(self, i: int) -> str:
        n, a = self.text[i]
        return f"the {n} is {a}"

    def neg(self, i: int) -> str:
        n, a = self.text[i]
        return f"the {n} is not {a}"

    def lit(self, i: int, positive: bool = True) -> str:
        return self.pos(i) if positive else self.neg(i)


def _pname(i: int) -> str:
    return f"p{i}"


def _imp(atoms: _Atoms, a: int, ap: bool, b: int, bp: bool, variant: int):
    return (nl.render_implication(atoms.lit(a, ap), atoms.lit(b, bp), variant),
            f"{'' if ap else '~'}{_pname(a)} -> {'' if bp else '~'}{_pname(b)}")


def _lit_stmt(atoms: _Atoms, a: int, positive: bool):
    return nl.sentence(atoms.lit(a, positive)), f"{'' if positive else '~'}{_pname(a)}"


def _label3_item(cat, seed, variant, atoms, prem: list[tuple[str, str]], concl: tuple[str, str],
                 depth: int, expected: str | None, tags=()):
    pf = [P.parse(f) for _s, f in prem]
    cf = P.parse(concl[1])
    verdict = P.three_way(pf, cf)
    if verdict.label == "Inconsistent":
        raise AssertionError(f"{cat} seed {seed}: premises inconsistent")
    if expected is not None and verdict.label != expected:
        raise AssertionError(f"{cat} seed {seed}: expected {expected}, engine says {verdict.label}")
    body = "\n".join(f"{i + 1}. {s}" for i, (s, _f) in enumerate(prem))
    q = concl[0].rstrip(".")
    q = q[:1].lower() + q[1:]
    prompt = f"Premises:\n{body}\n\nQuestion: given only these premises, is it true that {q}?"
    wit = {"kind": "propositional", "premises": [f for _s, f in prem], "conclusion": concl[1]}
    return _item(cat, seed, variant, prompt, verdict.label, "label3", wit, depth, tags)


def _distractors(rng: random.Random, atoms: _Atoms, used: set[int], k: int, variant: int, n_atoms: int):
    out, pool = [], [i for i in range(n_atoms) if i not in used]
    rng.shuffle(pool)
    for _ in range(min(k, len(pool) // 2)):
        a, b = pool.pop(), pool.pop()
        out.append(_imp(atoms, a, rng.random() < .8, b, rng.random() < .8, variant))
    return out


@category("modus_ponens", "propositional")
def _modus_ponens(seed, variant):
    rng = random.Random(seed)
    depth = 1 + seed % 5
    n = depth + 1 + 4
    atoms = _Atoms(_vocab(seed, variant), n)
    prem = [_imp(atoms, i, True, i + 1, True, variant + i) for i in range(depth)]
    foil = seed % 2 == 1                      # foil: the antecedent is never asserted, so nothing is forced
    if not foil:
        prem.append(_lit_stmt(atoms, 0, True))
    prem += _distractors(rng, atoms, set(range(depth + 1)), rng.randint(0, 2), variant, n)
    rng.shuffle(prem)
    return _label3_item("modus_ponens", seed, variant, atoms, prem, _lit_stmt(atoms, depth, True), depth,
                        "Unknown" if foil else "True", ("foil",) if foil else ())


@category("modus_tollens", "propositional")
def _modus_tollens(seed, variant):
    rng = random.Random(seed)
    depth = 1 + seed % 4
    n = depth + 5
    atoms = _Atoms(_vocab(seed, variant), n)
    prem = [_imp(atoms, i, True, i + 1, True, variant + i) for i in range(depth)]
    foil = seed % 2 == 1                      # foil: the consequent's falsity is never stated
    if not foil:
        prem.append(_lit_stmt(atoms, depth, False))
    prem += _distractors(rng, atoms, set(range(depth + 1)), rng.randint(0, 2), variant, n)
    rng.shuffle(prem)
    return _label3_item("modus_tollens", seed, variant, atoms, prem, _lit_stmt(atoms, 0, True), depth,
                        "Unknown" if foil else "False", ("foil",) if foil else ())


@category("affirming_consequent_trap", "propositional")
def _affirm(seed, variant):
    rng = random.Random(seed)
    atoms = _Atoms(_vocab(seed, variant), 6)
    trap = rng.choice(["affirm", "deny", "only_if"])
    if seed % 2 == 1:                                        # valid counterpart: no fallacy to fall for
        prem = [_imp(atoms, 0, True, 1, True, variant), _lit_stmt(atoms, 0, True)]
        prem += _distractors(rng, atoms, {0, 1}, rng.randint(0, 2), variant, 6)
        rng.shuffle(prem)
        return _label3_item("affirming_consequent_trap", seed, variant, atoms, prem, _lit_stmt(atoms, 1, True), 1,
                            "True", ("valid-counterpart",))
    if trap == "affirm":                                     # p->q, q  |-  p  : Unknown
        prem = [_imp(atoms, 0, True, 1, True, variant), _lit_stmt(atoms, 1, True)]
        concl = _lit_stmt(atoms, 0, True)
    elif trap == "deny":                                     # p->q, ~p |-  q  : Unknown
        prem = [_imp(atoms, 0, True, 1, True, variant), _lit_stmt(atoms, 0, False)]
        concl = _lit_stmt(atoms, 1, True)
    else:                                                    # "p only if q", q |- p : Unknown
        prem = [(nl.sentence(f"{atoms.pos(0)} only if {atoms.pos(1)}"), f"{_pname(0)} -> {_pname(1)}"),
                _lit_stmt(atoms, 1, True)]
        concl = _lit_stmt(atoms, 0, True)
    prem += _distractors(rng, atoms, {0, 1}, rng.randint(0, 2), variant, 6)
    rng.shuffle(prem)
    return _label3_item("affirming_consequent_trap", seed, variant, atoms, prem, concl, 1, "Unknown", (trap,))


@category("disjunctive_syllogism", "propositional")
def _disj(seed, variant):
    rng = random.Random(seed)
    atoms = _Atoms(_vocab(seed, variant), 6)
    prem = [(nl.sentence(f"either {atoms.pos(0)} or {atoms.pos(1)} (or both)"), f"{_pname(0)} | {_pname(1)}"),
            _lit_stmt(atoms, 0, False)]
    foil = seed % 2 == 1                      # foil: neither disjunct is ruled out
    if foil:
        prem = prem[:1]
    prem += _distractors(rng, atoms, {0, 1}, rng.randint(0, 2), variant, 6)
    rng.shuffle(prem)
    return _label3_item("disjunctive_syllogism", seed, variant, atoms, prem, _lit_stmt(atoms, 1, True), 1,
                        "Unknown" if foil else "True", ("foil",) if foil else ())


@category("double_negation", "propositional")
def _dneg(seed, variant):
    rng = random.Random(seed)
    atoms = _Atoms(_vocab(seed, variant), 5)
    k = rng.choice([2, 3, 4])
    stmt = nl.sentence("it is not the case that " * k + atoms.pos(0))
    prem = [(stmt, "~" * k + _pname(0))]
    prem += _distractors(rng, atoms, {0}, 1, variant, 5)
    expected = "True" if k % 2 == 0 else "False"
    return _label3_item("double_negation", seed, variant, atoms, prem, _lit_stmt(atoms, 0, True), k, expected, (f"negations={k}",))


@category("underdetermined", "propositional")
def _under(seed, variant):
    """Premises that look relevant but leave the conclusion open."""
    rng = random.Random(seed)
    depth = 1 + seed % 3
    n = depth + 5
    atoms = _Atoms(_vocab(seed, variant), n)
    prem = [_imp(atoms, i, True, i + 1, True, variant + i) for i in range(depth)]
    if seed % 2 == 1:                                        # valid counterpart: start asserted, end concluded
        prem.append(_lit_stmt(atoms, 0, True))
        prem += _distractors(rng, atoms, set(range(depth + 1)), rng.randint(0, 2), variant, n)
        rng.shuffle(prem)
        return _label3_item("underdetermined", seed, variant, atoms, prem, _lit_stmt(atoms, depth, True), depth,
                            "True", ("valid-counterpart",))
    prem.append(_lit_stmt(atoms, depth, True))
    # concluding the *start* of a chain from its end is not licensed (affirming the consequent, multi-hop)
    prem += _distractors(rng, atoms, set(range(depth + 1)), rng.randint(0, 2), variant, n)
    rng.shuffle(prem)
    return _label3_item("underdetermined", seed, variant, atoms, prem, _lit_stmt(atoms, 0, True),
                        depth, "Unknown")


# -- formulas with a legend (equivalence, entailment, boolean, consistency) -------------------------
def _rand_formula(rng: random.Random, names: list[str], depth: int) -> str:
    if depth == 0 or rng.random() < .25:
        v = rng.choice(names)
        return v if rng.random() < .75 else f"~{v}"
    op = rng.choice(["&", "|", "->", "<->"])
    left, right = _rand_formula(rng, names, depth - 1), _rand_formula(rng, names, depth - 1)
    return f"({left} {op} {right})"


def _legend(vrng: random.Random, names: list[str]) -> tuple[str, _Atoms]:
    atoms = _Atoms(vrng, len(names))
    lines = [f"  {n} = \"{atoms.pos(i)}\"" for i, n in enumerate(names)]
    return "Let\n" + "\n".join(lines), atoms


@category("logical_equivalence", "propositional")
def _equiv(seed, variant):
    rng = random.Random(seed)
    names = ["p0", "p1", "p2"]
    legend, _ = _legend(_vocab(seed, variant), names)
    a, b, c = names
    pairs = [
        (f"{a} -> {b}", f"~{b} -> ~{a}"), (f"{a} -> {b}", f"{b} -> {a}"), (f"~({a} & {b})", f"~{a} | ~{b}"),
        (f"~({a} & {b})", f"~{a} & ~{b}"), (f"{a} -> {b}", f"~{a} | {b}"), (f"{a} -> ({b} -> {c})", f"({a} & {b}) -> {c}"),
        (f"{a} -> ({b} -> {c})", f"({a} -> {b}) -> {c}"), (f"{a} & ({b} | {c})", f"({a} & {b}) | ({a} & {c})"),
        (f"{a} | ({b} & {c})", f"({a} | {b}) & {c}"), (f"{a} <-> {b}", f"({a} -> {b}) & ({b} -> {a})"),
        (f"~({a} | {b})", f"~{a} & ~{b}"), (f"~({a} -> {b})", f"{a} & ~{b}"), (f"~({a} -> {b})", f"~{a} -> ~{b}"),
    ]
    left, right = rng.choice(pairs)
    if rng.random() < .5:
        left, right = right, left
    label = "Yes" if P.equivalent(P.parse(left), P.parse(right)) else "No"
    prompt = (f"{legend}\n\nAre the following two statements logically equivalent "
              f"(true under exactly the same assignments)?\n  (X) {left}\n  (Y) {right}")
    return _item("logical_equivalence", seed, variant, prompt, label, "yesno",
                 {"kind": "equivalence", "left": left, "right": right}, 2)


@category("boolean_evaluation", "propositional")
def _boolean(seed, variant):
    rng = random.Random(seed)
    depth = 2 + seed % 3
    names = ["p0", "p1", "p2", "p3"]
    legend, atoms = _legend(_vocab(seed, variant), names)
    f = _rand_formula(rng, names, depth)
    model = {n: rng.random() < .5 for n in names}
    value = P.evaluate(P.parse(f), model)
    facts = "\n".join(f"  {atoms.lit(i, model[n])}" for i, n in enumerate(names))
    prompt = (f"{legend}\n\nThe following is known to be the case:\n{facts}\n\n"
              f"Evaluate the formula {f}. Is it true?")
    return _item("boolean_evaluation", seed, variant, prompt, "True" if value else "False", "label3",
                 {"kind": "evaluate", "formula": f, "model": model}, depth)


@category("contradiction_detection", "propositional")
def _contradiction(seed, variant):
    rng = random.Random(seed)
    depth = 1 + seed % 4
    n = depth + 4
    atoms = _Atoms(_vocab(seed, variant), n)
    prem = [_imp(atoms, i, True, i + 1, True, variant + i) for i in range(depth)]
    if seed % 2 == 0:
        prem += [_lit_stmt(atoms, 0, True), _lit_stmt(atoms, depth, False)]          # inconsistent
    else:
        prem += [_lit_stmt(atoms, 0, False), _lit_stmt(atoms, depth, False)]         # consistent
    prem += _distractors(rng, atoms, set(range(depth + 1)), rng.randint(0, 2), variant, n)
    rng.shuffle(prem)
    forms = [f for _s, f in prem]
    label = "No" if P.satisfiable(*[P.parse(f) for f in forms]) is None else "Yes"
    body = "\n".join(f"{i + 1}. {s}" for i, (s, _f) in enumerate(prem))
    prompt = f"Statements:\n{body}\n\nCan all of these statements be true at the same time?"
    return _item("contradiction_detection", seed, variant, prompt, label, "yesno",
                 {"kind": "consistency", "premises": forms}, depth)


@category("implication_entailment", "propositional")
def _entail(seed, variant):
    rng = random.Random(seed)
    names = ["p0", "p1", "p2"]
    legend, _ = _legend(_vocab(seed, variant), names)
    want = ["True", "False", "Unknown"][seed % 3]
    for _ in range(400):
        prem = [_rand_formula(rng, names, 2) for _ in range(rng.randint(2, 3))]
        concl = _rand_formula(rng, names, 2)
        v = P.three_way([P.parse(x) for x in prem], P.parse(concl))
        if v.label == want:
            body = "\n".join(f"  {i + 1}. {x}" for i, x in enumerate(prem))
            prompt = (f"{legend}\n\nPremises (all hold):\n{body}\n\n"
                      f"Does the statement  {concl}  follow? True = it must hold, False = its negation "
                      f"must hold, Unknown = neither is forced.")
            return _item("implication_entailment", seed, variant, prompt, want, "label3",
                         {"kind": "propositional", "premises": prem, "conclusion": concl}, 2)
    raise AssertionError("could not sample an entailment item")


# ============================================================================================== FOL
def _plural(w: str) -> str:
    return w + "s"


@category("quantified_syllogism", "fol")
def _syllogism(seed, variant):
    rng = random.Random(seed)
    vr = _vocab(seed, variant)
    ws = nl.words(vr, 3)
    who = nl.names(vr, 2)
    preds = ["A", "B", "C"]
    nouns = dict(zip(preds, ws))
    stmts = {
        "all": lambda x, y: (f"All {_plural(nouns[x])} are {_plural(nouns[y])}.", f"forall v. ({x}(v) -> {y}(v))"),
        "some": lambda x, y: (f"Some {_plural(nouns[x])} are {_plural(nouns[y])}.", f"exists v. ({x}(v) & {y}(v))"),
        "no": lambda x, y: (f"No {nouns[x]} is a {nouns[y]}.", f"forall v. ({x}(v) -> ~{y}(v))"),
    }
    ind = {
        "is": lambda c, x: (f"{who[c]} is a {nouns[x]}.", f"{x}(c{c})"),
        "isnt": lambda c, x: (f"{who[c]} is not a {nouns[x]}.", f"~{x}(c{c})"),
    }
    want = ["True", "False", "Uncertain"][seed % 3]
    for _ in range(600):
        prem = []
        for _k in range(rng.randint(2, 3)):
            kind = rng.choice(list(stmts))
            x, y = rng.sample(preds, 2)
            prem.append(stmts[kind](x, y))
        prem.append(ind[rng.choice(list(ind))](0, rng.choice(preds)))
        if rng.random() < .5:
            ck = rng.choice(list(stmts))
            x, y = rng.sample(preds, 2)
            concl = stmts[ck](x, y)
        else:
            concl = ind[rng.choice(list(ind))](0, rng.choice(preds))
        v = fol.three_way([f for _s, f in prem], concl[1])
        if v.label == want:
            body = "\n".join(f"{i + 1}. {s}" for i, (s, _f) in enumerate(prem))
            prompt = (f"Premises:\n{body}\n\nConclusion: {concl[0]}\n\n"
                      "Does the conclusion follow? True = follows, False = its negation follows, "
                      "Uncertain = neither follows from the premises alone.")
            return _item("quantified_syllogism", seed, variant, prompt, want, "label3_fol",
                         {"kind": "fol", "premises": [f for _s, f in prem], "conclusion": concl[1]}, 2)
    raise AssertionError("could not sample a syllogism")


@category("quantifier_scope", "fol")
def _scope(seed, variant):
    vr = _vocab(seed, variant)
    a, b = nl.words(vr, 2)
    rel = nl.word(vr, 2).capitalize()
    verb = nl.word(vr, 2)
    ea = (f"Every {a} {verb}s some {b}.", f"forall x. (A(x) -> exists y. (B(y) & {rel}(x, y)))")
    ae = (f"There is a {b} that every {a} {verb}s.", f"exists y. (B(y) & forall x. (A(x) -> {rel}(x, y)))")
    if seed % 2 == 0:
        prem, concl, want = ae, ea, "True"
    else:
        prem, concl, want = ea, ae, "Uncertain"
    prem = (prem[0], prem[1])
    prem_facts = [("There is at least one " + a + ".", "exists x. A(x)")]
    full = [prem, *prem_facts]
    v = fol.three_way([f for _s, f in full], concl[1])
    if v.label != want:
        raise AssertionError(f"scope seed {seed}: {v.label} != {want}")
    body = "\n".join(f"{i + 1}. {s}" for i, (s, _f) in enumerate(full))
    prompt = (f"Premises:\n{body}\n\nConclusion: {concl[0]}\n\nDoes the conclusion follow? "
              "True = follows, False = its negation follows, Uncertain = neither.")
    return _item("quantifier_scope", seed, variant, prompt, want, "label3_fol",
                 {"kind": "fol", "premises": [f for _s, f in full], "conclusion": concl[1]}, 3)


# ================================================================================================ rules
def _rules_theory(seed: int, variant: int, depth: int, semantics: str, need_true: bool):
    rng = random.Random(seed)
    vr = _vocab(seed, variant)
    ents = nl.names(vr, 3)
    attrs = nl.adjectives(vr, depth + 4)
    facts = {"F1": (("e0", attrs[0]), True), "F2": (("e0", attrs[depth + 1]), True), "F3": (("e1", attrs[depth + 2]), True)}
    if rng.random() < .5:
        facts["F4"] = (("e2", attrs[depth + 3]), False)
    rules = {}
    for i in range(depth):
        body = [((f"?x", attrs[i]), True)]
        if i == 0:
            body.append(((f"?x", attrs[depth + 1]), True))
        rules[f"R{i + 1}"] = R.Rule(f"R{i + 1}", tuple(body), (("?x", attrs[i + 1]), True))
    th = R.Theory(facts, rules, semantics)
    return th, ents, attrs, rng


def _render_theory(th, ents, variant):
    def ent(e): return ents[int(e[1:])]
    lines = []
    for fid, ((e, a), pos) in th.facts.items():
        lines.append(f"{fid}: {ent(e)} is {'' if pos else 'not '}{a}.")
    for rid, r in th.rules.items():
        body = " and ".join(("" if p else "not ") + a[1] for a, p in r.body)
        head = r.head[0][1]
        t = ["If someone is {b}, then they are {h}.", "Anyone who is {b} is also {h}."][variant % 2]
        lines.append(f"{rid}: " + t.format(b=body, h=head))
    return "\n".join(lines)


@category("multihop_deduction", "rules")
def _multihop(seed, variant):
    depth = 1 + seed % 5
    semantics = "cwa" if seed % 2 == 0 else "owa"
    th, ents, attrs, rng = _rules_theory(seed, variant, depth, semantics, True)
    goal_true = (seed // 2) % 2 == 0
    subject = "e0" if goal_true else "e1"
    atom = (subject, attrs[depth])
    label, d = R.answer(th, atom)
    prompt_label = "label3" if semantics == "owa" else "label2"
    rule_note = ("Closed world: anything that cannot be proven from the facts and rules is False."
                 if semantics == "cwa" else
                 "Open world: True if provable, False if its negation is provable, otherwise Unknown.")
    prompt = (f"Facts and rules:\n{_render_theory(th, ents, variant)}\n\n{rule_note}\n\n"
              f"Question: {ents[int(subject[1:])]} is {attrs[depth]}. Is this True, False"
              f"{', or Unknown' if semantics == 'owa' else ''}?")
    wit = {"kind": "rules", "semantics": semantics, "atom": list(atom), "depth": d,
           "facts": {k: [list(v[0]), v[1]] for k, v in th.facts.items()},
           "rules": {k: {"body": [[list(a), p] for a, p in r.body], "head": [list(r.head[0]), r.head[1]]}
                     for k, r in th.rules.items()}}
    return _item("multihop_deduction", seed, variant, prompt, label, prompt_label, wit, depth, (semantics,))


@category("proof_certificate", "rules")
def _proof(seed, variant):
    depth = 1 + seed % 4
    th, ents, attrs, _ = _rules_theory(seed, variant, depth, "cwa", True)
    atom = ("e0", attrs[depth])
    label, d = R.answer(th, atom)
    assert label == "True"
    prompt = (f"Facts and rules:\n{_render_theory(th, ents, variant)}\n\n"
              f"Prove: {ents[0]} is {attrs[depth]}.\n"
              "Write the proof as numbered steps after the line PROOF:, one per line, in the form\n"
              "  s1: <name> is <adjective> <= F1,F2,R1\n"
              "where each step cites the fact/rule ids and earlier steps (s1, s2, ...) that justify it. "
              "Finish with END, then the final answer line.")
    wit = {"kind": "proof", "atom": ["e0", attrs[depth]], "entity_names": ents,
           "facts": {k: [list(v[0]), v[1]] for k, v in th.facts.items()},
           "rules": {k: {"body": [[list(a), p] for a, p in r.body], "head": [list(r.head[0]), r.head[1]]}
                     for k, r in th.rules.items()}}
    return _item("proof_certificate", seed, variant, prompt, "True", "proof", wit, depth)


# ============================================================================================ planning
def _render_domain(domain: PL.Domain) -> str:
    def a(t): return "(" + " ".join(t) + ")"
    lines = ["Actions:"]
    for s in domain.schemas:
        pre = ", ".join([a(x) for x in s.pre_pos] + ["NOT " + a(x) for x in s.pre_neg]) or "none"
        eff = ", ".join([a(x) for x in s.add] + ["NOT " + a(x) for x in s.delete]) or "none"
        lines.append(f"  ({s.name} {' '.join(s.params)}): requires {pre}; effect {eff}")
    objs = ", ".join(o for o, _t in domain.objects)
    lines.append(f"Objects: {objs}")
    return "\n".join(lines)


def _a(t): return "(" + " ".join(t) + ")"


def _blocks_domain(names: list[str]) -> PL.Domain:
    def at(*x): return tuple(x)
    sc = (
        PL.Schema("pick-up", ("?x",), pre_pos=(at("clear", "?x"), at("ontable", "?x"), at("handempty")),
                  add=(at("holding", "?x"),), delete=(at("clear", "?x"), at("ontable", "?x"), at("handempty"))),
        PL.Schema("put-down", ("?x",), pre_pos=(at("holding", "?x"),),
                  add=(at("clear", "?x"), at("ontable", "?x"), at("handempty")), delete=(at("holding", "?x"),)),
        PL.Schema("stack", ("?x", "?y"), pre_pos=(at("holding", "?x"), at("clear", "?y")),
                  add=(at("on", "?x", "?y"), at("clear", "?x"), at("handempty")),
                  delete=(at("holding", "?x"), at("clear", "?y"))),
        PL.Schema("unstack", ("?x", "?y"), pre_pos=(at("on", "?x", "?y"), at("clear", "?x"), at("handempty")),
                  add=(at("holding", "?x"), at("clear", "?y")),
                  delete=(at("on", "?x", "?y"), at("clear", "?x"), at("handempty"))),
    )
    return PL.Domain(sc, tuple((n, "b") for n in names))


def _tower_state(towers: list[list[str]]) -> list[tuple]:
    st = [("handempty",)]
    for tw in towers:
        st.append(("ontable", tw[0]))
        for lower, upper in zip(tw, tw[1:]):
            st.append(("on", upper, lower))
        st.append(("clear", tw[-1]))
    return st


def _random_towers(rng: random.Random, blocks: list[str]) -> list[list[str]]:
    bs = blocks[:]
    rng.shuffle(bs)
    towers: list[list[str]] = []
    for b in bs:
        if towers and rng.random() < .6:
            rng.choice(towers).append(b)
        else:
            towers.append([b])
    return towers


def _blocks_problem(seed: int, variant: int, min_len: int = 3):
    rng = random.Random(seed)
    n = 3 + seed % 2
    names = nl.words(_vocab(seed, variant), n, 1) if variant >= 2 else [chr(97 + i) for i in range(n)]
    # structure (towers) uses rng only; names are cosmetic and mapped positionally
    idx = [f"o{i}" for i in range(n)]
    for _ in range(200):
        init, goal = _tower_state(_random_towers(rng, idx)), _tower_state(_random_towers(rng, idx))
        dom = _blocks_domain(idx)
        g = PL.Goal(pos=tuple(a for a in goal if a[0] in ("on", "ontable")))
        status, plan = PL.solve(dom, init, g)
        if status == "solved" and plan is not None and len(plan) >= min_len:
            return dom, init, g, plan, idx, names
    raise AssertionError("no blocks problem")


def _sub_names(text: str, idx: list[str], names: list[str]) -> str:
    for i, n in sorted(zip(idx, names), key=lambda x: -len(x[0])):
        text = text.replace(i, n)
    return text


def _blocks_prompt(dom, init, goal, idx, names, extra: str) -> str:
    desc = _sub_names(_render_domain(dom), idx, names)
    st = _sub_names("Initial state: " + " ".join(_a(x) for x in sorted(init)), idx, names)
    gl = _sub_names("Goal: " + " ".join(_a(x) for x in goal.pos), idx, names)
    return f"{desc}\n{st}\n{gl}\n\n{extra}"


def _planning_wit(dom, init, goal, idx, names, extra=None) -> dict:
    w = {"kind": "plan", "domain": PL.domain_to_dict(dom), "init": [list(x) for x in init],
         "goal": {"pos": [list(x) for x in goal.pos], "neg": [list(x) for x in goal.neg]},
         "names": dict(zip(idx, names))}
    w.update(extra or {})
    return w


def _rename_witness(w: dict) -> dict:
    return w


@category("plan_generation", "planning")
def _plan_gen(seed, variant):
    dom, init, goal, plan, idx, names = _blocks_problem(seed, variant)
    prompt = _blocks_prompt(dom, init, goal, idx, names,
                            "Produce a valid plan that reaches the goal. " + nl.INSTRUCTIONS["plan"])
    return _item("plan_generation", seed, variant, prompt, f"valid plan (optimal length {len(plan)})", "plan",
                 _planning_wit(dom, init, goal, idx, names, {"optimal_length": len(plan)}), len(plan))


@category("plan_validation", "planning")
def _plan_val(seed, variant):
    dom, init, goal, plan, idx, names = _blocks_problem(seed, variant)
    rng = random.Random(seed * 7 + 1)
    mutate = 0 if seed % 2 == 0 else 1 + (seed // 2) % 2      # 50% untouched (valid), the rest swapped/dropped
    cand = list(plan)
    if mutate == 1 and len(cand) >= 2:                      # swap two adjacent steps
        i = rng.randrange(len(cand) - 1)
        cand[i], cand[i + 1] = cand[i + 1], cand[i]
    elif mutate == 2:                                       # drop one step
        cand.pop(rng.randrange(len(cand)))
    rep = PL.validate_plan(dom, init, cand, goal)
    label = "Valid" if rep.valid else "Invalid"
    plan_txt = "\n".join(f"{i + 1}. {_a((n, *a))}" for i, (n, a) in enumerate(cand))
    prompt = _blocks_prompt(dom, init, goal, idx, names,
                            "Here is a candidate plan:\n" + _sub_names(plan_txt, idx, names) +
                            "\n\nSimulate it step by step. Is it a valid plan that reaches the goal? "
                            "Answer Valid or Invalid. If Invalid, also write `FIRST FAILING STEP: <n>` "
                            "(or `FIRST FAILING STEP: none` if every step runs but the goal is missed).")
    first = rep.failed_step if rep.failed_step else None
    wit = _planning_wit(dom, init, goal, idx, names, {"candidate": [[n, list(a)] for n, a in cand], "failed_step": first})
    return _item("plan_validation", seed, variant, prompt, label, "valid_invalid", wit, len(plan), (rep.failure or "ok",))


@category("state_progression", "planning")
def _state_prog(seed, variant):
    dom, init, goal, plan, idx, names = _blocks_problem(seed, variant)
    k = max(1, len(plan) // 2 + seed % 2)
    prefix = plan[:k]
    rep = PL.validate_plan(dom, init, prefix, PL.Goal())
    assert rep.valid or rep.steps_executed == k
    state = rep.final_state
    pool = sorted({("on", x, y) for x in idx for y in idx if x != y} | {("holding", x) for x in idx}
                  | {("clear", x) for x in idx})
    rng = random.Random(seed)
    holdable = [a for a in pool if a in state]
    unheld = [a for a in pool if a not in state]
    probe = rng.choice(holdable if (seed % 2 == 0 and holdable) else unheld or holdable)
    label = "True" if probe in state else "False"
    plan_txt = "\n".join(f"{i + 1}. {_a((n, *a))}" for i, (n, a) in enumerate(prefix))
    prompt = _blocks_prompt(dom, init, goal, idx, names,
                            "Execute exactly these actions in order from the initial state:\n" +
                            _sub_names(plan_txt, idx, names) +
                            f"\n\nIn the resulting state, does {_sub_names(_a(probe), idx, names)} hold? Answer True or False.")
    wit = _planning_wit(dom, init, goal, idx, names, {"prefix": [[n, list(a)] for n, a in prefix], "probe": list(probe)})
    return _item("state_progression", seed, variant, prompt, label, "label2", wit, k)


@category("action_applicability", "planning")
def _applic(seed, variant):
    dom, init, goal, plan, idx, names = _blocks_problem(seed, variant)
    rng = random.Random(seed * 13)
    ga = PL.ground_actions(dom)
    state = frozenset(init)
    app = [g for g in ga if PL._applicable(g[0], g[2], state)[0]]
    cand = rng.choice(app) if (seed % 2 == 0 and app) else rng.choice(ga)
    schema, args, env = cand
    ok, _ = PL._applicable(schema, env, state)
    label = "Yes" if ok else "No"
    prompt = _blocks_prompt(dom, init, goal, idx, names,
                            f"In the initial state, can the action {_sub_names(_a((schema.name, *args)), idx, names)} "
                            "be executed right now (are all its requirements met)? Answer Yes or No.")
    wit = _planning_wit(dom, init, goal, idx, names, {"action": [schema.name, list(args)]})
    return _item("action_applicability", seed, variant, prompt, label, "yesno", wit, 1)


@category("reachability", "planning")
def _reach(seed, variant):
    """Goal reachability, including goals that are impossible (a tower that needs a cycle)."""
    dom, init, goal, plan, idx, names = _blocks_problem(seed, variant, min_len=1)
    if seed % 2 == 1:
        a, b = idx[0], idx[1]
        goal = PL.Goal(pos=(("on", a, b), ("on", b, a)))
    status, _p = PL.solve(dom, init, goal)
    label = "Reachable" if status == "solved" else "Unreachable"
    assert status in ("solved", "unreachable")
    prompt = _blocks_prompt(dom, init, goal, idx, names,
                            "Can the goal be reached from the initial state by some sequence of actions? "
                            "Answer Reachable or Unreachable.")
    return _item("reachability", seed, variant, prompt, label, "reach", _planning_wit(dom, init, goal, idx, names), 2)


# -- AURA-specific environment: a release pipeline DAG -------------------------------------------------
def _pipeline(seed: int, variant: int, allow_cycle: bool = True):
    rng = random.Random(seed)
    vr = _vocab(seed, variant)
    n = 5 + seed % 3
    steps = nl.words(vr, n, 2)
    deps: dict[int, list[int]] = {i: [] for i in range(n)}
    for i in range(1, n):
        for j in rng.sample(range(i), k=min(i, rng.randint(1, 2))):
            deps[i].append(j)
    cyclic = allow_cycle and seed % 2 == 1
    if cyclic:
        deps[0].append(n - 1)                                 # close a cycle: target needs itself
    schemas = tuple(PL.Schema(f"run-s{i}", (), pre_pos=tuple(("done", f"s{j}") for j in deps[i]),
                              pre_neg=(("done", f"s{i}"),), add=(("done", f"s{i}"),)) for i in range(n))
    dom = PL.Domain(schemas, ())
    return dom, steps, deps, n, cyclic


def _closure(deps: dict[int, list[int]], target: int) -> set[int]:
    seen, stack = set(), [target]
    while stack:
        x = stack.pop()
        for d in deps[x]:
            if d not in seen:
                seen.add(d)
                stack.append(d)
    return seen


def _pipe_text(steps, deps):
    lines = []
    for i, s in enumerate(steps):
        d = deps[i]
        lines.append(f"- {s}" + (f" cannot start until these are finished: {', '.join(steps[j] for j in sorted(d))}." if d else " has no prerequisites."))
    return "\n".join(lines)


@category("dag_dependency_set", "planning")
def _dag_set(seed, variant):
    dom, steps, deps, n, cyclic = _pipeline(seed, variant, allow_cycle=False)
    target = n - 1
    need = sorted(steps[j] for j in _closure(deps, target))
    prompt = ("A release pipeline has these steps:\n" + _pipe_text(steps, deps) +
              f"\n\nTo finish '{steps[target]}', which OTHER steps must be completed (directly or indirectly)? "
              + nl.INSTRUCTIONS["set"])
    return _item("dag_dependency_set", seed, variant, prompt, ", ".join(need) if need else "NONE", "set",
                 {"kind": "set", "answer": need}, len(need))


@category("dag_executability", "planning")
def _dag_exec(seed, variant):
    dom, steps, deps, n, cyclic = _pipeline(seed, variant)
    init: list = []
    goal = PL.Goal(pos=tuple(("done", f"s{i}") for i in range(n)))
    status, plan = PL.solve(dom, init, goal)
    label = "Executable" if status == "solved" else "Deadlock"
    assert (status == "solved") == (not cyclic), "cycle detection disagrees with the construction"
    prompt = ("A release pipeline has these steps:\n" + _pipe_text(steps, deps) +
              "\n\nCan every step eventually be completed, or is the pipeline deadlocked? "
              "Answer Executable or Deadlock.")
    wit = {"kind": "plan", "domain": PL.domain_to_dict(dom), "init": [], "goal": {"pos": [list(a) for a in goal.pos], "neg": []},
           "names": {f"s{i}": steps[i] for i in range(n)}}
    return _item("dag_executability", seed, variant, prompt, label, "exec", wit, n)


# =========================================================================== numeric / temporal / causal
@category("numeric_constraints", "constraints")
def _numeric(seed, variant):
    rng = random.Random(seed)
    names = ["x", "y", "z"][: 2 + seed % 2]
    sol = {n: rng.randint(1, 12) for n in names}
    cons, tries = [], 0
    while tries < 200:
        tries += 1
        cons = []
        for _ in range(len(names)):
            coef = {n: rng.randint(-3, 4) for n in names}
            if all(v == 0 for v in coef.values()):
                continue
            lhs = " + ".join(f"{c}*{n}" for n, c in coef.items() if c != 0).replace("+ -", "- ")
            cons.append(f"{lhs} == {sum(c * sol[n] for n, c in coef.items())}")
        spec = {"vars": {n: [0, 30] for n in names}, "constraints": cons}
        uniq, val = C.unique_solution(spec, names[0])
        if uniq:
            allu = all(C.unique_solution(spec, n)[0] for n in names)
            if allu:
                break
    else:
        raise AssertionError("no unique numeric system")
    ask = names[seed % len(names)]
    vr = _vocab(seed, variant)
    story = nl.words(vr, len(names))
    legend = "; ".join(f"{n} = number of {story[i]}s" for i, n in enumerate(names))
    prompt = (f"Quantities ({legend}) are non-negative whole numbers not exceeding 30 and satisfy:\n" +
              "\n".join(f"  {c}" for c in cons) + f"\n\nWhat is the value of {ask}?")
    return _item("numeric_constraints", seed, variant, prompt, str(sol[ask]), "number",
                 {"kind": "constraints", "spec": spec, "ask": ask, "answer": sol[ask]}, len(names))


@category("numeric_feasibility", "constraints")
def _feasible(seed, variant):
    rng = random.Random(seed)
    names = ["x", "y"]
    for _ in range(300):
        cons = [f"{rng.randint(1, 3)}*x + {rng.randint(1, 3)}*y {rng.choice(['<=', '>=', '<', '>'])} {rng.randint(3, 20)}"
                for _ in range(rng.randint(3, 4))]
        spec = {"vars": {"x": [0, 15], "y": [0, 15]}, "constraints": cons}
        st = C.status(spec)[0]
        if st == ("sat" if seed % 2 == 0 else "unsat"):
            break
    else:
        raise AssertionError("no feasibility item")
    vr = _vocab(seed, variant)
    what = nl.words(vr, 2)
    story = f" (x counts the {what[0]}s, y counts the {what[1]}s)" if variant >= 2 else ""
    lead = [f"Whole numbers x and y{story} each lie between 0 and 15 inclusive and satisfy ALL of:",
            f"Consider integers x and y{story} with 0 <= x <= 15 and 0 <= y <= 15. They must meet every one of these conditions:"][variant % 2]
    tail = ["Is there any pair (x, y) that works?", "Does at least one pair (x, y) exist that meets all of them?"][variant % 2]
    prompt = lead + "\n" + "\n".join(f"  {c}" for c in cons) + "\n\n" + tail
    return _item("numeric_feasibility", seed, variant, prompt, "Yes" if st == "sat" else "No", "yesno",
                 {"kind": "constraints_status", "spec": spec}, 2)


_REL_TXT = {"before": "{a} finished before {b} started", "after": "{a} started after {b} finished",
            "during": "{a} took place entirely within the span of {b}", "overlaps": "{a} started first and overlapped the start of {b}, ending before {b} ended",
            "meets": "{a} ended at the exact moment {b} began"}


def _interval_relation(x, y):
    """Allen relation of intervals x=(s,e) and y=(s,e) with all endpoints distinct, expressed in the
    four relations the prompts can say: ``(rel, a_first)``; ``a_first`` False means args swap."""
    (xs, xe), (ys, ye) = x, y
    if xe < ys:
        return "before", True
    if ye < xs:
        return "before", False
    if ys < xs and xe < ye:
        return "during", True
    if xs < ys and ye < xe:
        return "during", False
    if xs < ys < xe < ye:
        return "overlaps", True
    return "overlaps", False                      # ys < xs < ye < xe


@category("temporal_reasoning", "constraints")
def _temporal(seed, variant):
    rng = random.Random(seed)
    vr = _vocab(seed, variant)
    ev = ["a", "b", "c", "d"][: 3 + seed % 2]
    nm = dict(zip(ev, [f"the {w} meeting" for w in nl.words(vr, len(ev))]))
    want = ["True", "False", "Unknown"][seed % 3]
    for _ in range(4000):
        pts = sorted(rng.sample(range(40), 2 * len(ev)))
        ivs = {}
        slots = list(range(len(ev)))
        rng.shuffle(slots)
        for e, k in zip(ev, slots):                           # random disjoint-endpoint intervals
            ivs[e] = None
        picks = rng.sample(pts, len(pts))
        for i, e in enumerate(ev):
            a, b = sorted(picks[2 * i: 2 * i + 2])
            ivs[e] = (a, b)
        facts = []
        pairs = list(itertools.combinations(ev, 2))
        rng.shuffle(pairs)
        for x, y in pairs[: rng.randint(2, 3)]:
            rel, first = _interval_relation(ivs[x], ivs[y])
            facts.append((rel, x, y) if first else (rel, y, x))
        spec = {"events": ev, "temporal": [f"{r}({x}, {y})" for r, x, y in facts]}
        qx, qy = rng.sample(ev, 2)
        qr = rng.choice(["before", "during", "overlaps"])
        claim = f"{qr}({qx}, {qy})"
        if C.three_way(spec, claim) == want:
            sents = [nl.sentence(_REL_TXT[r].format(a=nm[x], b=nm[y])) for r, x, y in facts]
            body = "\n".join(f"{i + 1}. {t}" for i, t in enumerate(sents))
            prompt = (f"Timeline facts (all on one time line; every event has positive duration and no two events "
                      f"share an exact start or end time):\n{body}\n\n"
                      f"Question: is it definitely true that {_REL_TXT[qr].format(a=nm[qx], b=nm[qy])}? "
                      "True = it must hold, False = it cannot hold, Unknown = it may or may not hold.")
            spec["constraints"] = [f"s_{a} != s_{b}" for a, b in itertools.combinations(ev, 2)] + \
                                  [f"e_{a} != e_{b}" for a, b in itertools.combinations(ev, 2)] + \
                                  [f"s_{a} != e_{b}" for a in ev for b in ev if a != b]
            if C.three_way(spec, claim) != want:               # the distinct-endpoint rule changed the answer: reject
                continue
            return _item("temporal_reasoning", seed, variant, prompt, want, "label3",
                         {"kind": "temporal", "spec": spec, "claim": claim}, len(facts))
    raise AssertionError(f"no temporal item for seed {seed}")


def _scm(seed: int):
    rng = random.Random(seed)
    nroots, nder = 3, 3
    vars_ = [f"v{i}" for i in range(nroots + nder)]
    mech: dict[str, tuple] = {}
    for i in range(nroots, nroots + nder):
        parents = rng.sample(vars_[:i], 2)
        mech[vars_[i]] = (rng.choice(["and", "or", "xor", "nor"]), parents[0], parents[1])
    return vars_, nroots, mech


def _run_scm(vars_, nroots, mech, roots: dict, do: dict | None = None) -> dict:
    """Evaluate in topological order; an intervened variable ignores its own rule (``do``)."""
    do = do or {}
    val: dict = {}
    for i, v in enumerate(vars_):
        if v in do:
            val[v] = do[v]
        elif i < nroots:
            val[v] = roots[v]
        else:
            op, a, b = mech[v]
            x, y = val[a], val[b]
            val[v] = {"and": x and y, "or": x or y, "xor": x != y, "nor": not (x or y)}[op]
    return val


_OPTXT = {"and": "{a} and {b} are both on", "or": "at least one of {a} and {b} is on",
          "xor": "exactly one of {a} and {b} is on", "nor": "neither {a} nor {b} is on"}


def _scm_text(vars_, nroots, mech, nm) -> str:
    out = [f"Each of {', '.join(nm[v] for v in vars_[:nroots])} is set from outside. The others follow fixed rules:"]
    for v in vars_[nroots:]:
        op, a, b = mech[v]
        out.append(f"- {nm[v]} is on exactly when " + _OPTXT[op].format(a=nm[a], b=nm[b]) + ".")
    return "\n".join(out)


@category("causal_intervention", "causal")
def _causal_do(seed, variant):
    rng = random.Random(seed)
    vars_, nroots, mech = _scm(seed)
    nm = dict(zip(vars_, [f"the {w}" for w in nl.words(_vocab(seed, variant), len(vars_))]))
    roots = {v: rng.random() < .5 for v in vars_[:nroots]}
    forced = vars_[nroots] if rng.random() < .5 else vars_[0]
    fv = rng.random() < .5
    target = vars_[-1]
    val = _run_scm(vars_, nroots, mech, roots, {forced: fv})
    base = _run_scm(vars_, nroots, mech, roots)
    obs = ", ".join(f"{nm[v]} is {'on' if roots[v] else 'off'}" for v in vars_[:nroots])
    prompt = (_scm_text(vars_, nroots, mech, nm) + f"\n\nCurrently: {obs}.\n\n"
              f"Now someone physically forces {nm[forced]} to be {'on' if fv else 'off'} regardless of its normal rule, "
              f"leaving everything else as it is. After the system settles, is {nm[target]} on? Answer True or False.")
    return _item("causal_intervention", seed, variant, prompt, "True" if val[target] else "False", "label2",
                 {"kind": "scm", "vars": vars_, "nroots": nroots, "mech": {k: list(v) for k, v in mech.items()},
                  "roots": roots, "do": {forced: fv}, "target": target, "baseline_target": base[target]}, 2)


@category("causal_consistency", "causal")
def _causal_cons(seed, variant):
    rng = random.Random(seed)
    vars_, nroots, mech = _scm(seed)
    nm = dict(zip(vars_, [f"the {w}" for w in nl.words(_vocab(seed, variant), len(vars_))]))
    roots = {v: rng.random() < .5 for v in vars_[:nroots]}
    full = _run_scm(vars_, nroots, mech, roots)
    obs = dict(full)
    consistent = seed % 2 == 0
    if not consistent:
        flip = rng.choice(vars_[nroots:])
        obs[flip] = not obs[flip]
    prompt = (_scm_text(vars_, nroots, mech, nm) + "\n\nAn observer reports: " +
              ", ".join(f"{nm[v]} is {'on' if obs[v] else 'off'}" for v in vars_) +
              ".\n\nIs this report consistent with the rules (assuming nobody tampered with anything)? Answer Yes or No.")
    label = "Yes" if all(obs[v] == full[v] for v in vars_) else "No"
    return _item("causal_consistency", seed, variant, prompt, label, "yesno",
                 {"kind": "scm_obs", "vars": vars_, "nroots": nroots, "mech": {k: list(v) for k, v in mech.items()},
                  "obs": obs}, 2)


# ============================================================================== induction / abduction
def _alt(a, d):
    out = [a]
    for i in range(6):
        out.append(out[-1] + (d if i % 2 == 0 else 1))
    return out


_SEQ = {
    "arith": lambda a, d: [a + d * i for i in range(7)],
    "geom": lambda a, d: [a * (d ** i) for i in range(7)],
    "square": lambda a, d: [(i + a) ** 2 + d for i in range(7)],
    "alt": _alt,
}


@category("inductive_sequence", "induction")
def _induct(seed, variant):
    for attempt in range(60):                       # same seed -> same item; attempts only resolve ambiguity
        rng = random.Random(seed * 1000 + attempt)
        fam = list(_SEQ)[seed % len(_SEQ)]
        a, d = rng.randint(1, 6), rng.randint(2, 4)
        seq = _SEQ[fam](a, d)
        prefix, nxt = seq[:5], seq[5]
        cands = {fn(a2, d2)[5] for fn in _SEQ.values() for a2 in range(0, 10) for d2 in range(1, 8)
                 if fn(a2, d2)[:5] == prefix}
        if cands == {nxt}:
            w = nl.words(_vocab(seed, variant), 1)[0]
            seq_txt = ", ".join(map(str, prefix))
            intro = [f"A rule generates the sequence {seq_txt}, ...",
                     f"The daily {w} counts were {seq_txt}, and the pattern continues."][variant % 2] if variant >= 2 else \
                    [f"A rule generates the sequence {seq_txt}, ...", f"Look at the sequence {seq_txt}, ... generated by a single fixed rule."][variant % 2]
            prompt = (f"{intro} The rule is one of: constant step, constant ratio, shifted perfect squares, "
                      "or alternating steps (+d, +1, +d, +1, ...). What is the next number?")
            return _item("inductive_sequence", seed, variant, prompt, str(nxt), "number",
                         {"kind": "sequence", "prefix": prefix, "answer": nxt, "family": fam}, 1)
    raise AssertionError(f"inductive seed {seed}: no unambiguous sequence")


@category("abductive_explanation", "induction")
def _abduct(seed, variant):
    rng = random.Random(seed)
    vr = _vocab(seed, variant)
    causes = nl.words(vr, 5)
    effects = nl.adjectives(vr, 4)
    links = {c: set(rng.sample(range(4), rng.randint(1, 2))) for c in range(5)}
    obs = set(rng.sample(range(4), rng.randint(2, 3)))
    opts = []
    for _ in range(4):
        opts.append(set(rng.sample(range(5), rng.randint(1, 2))))
    letters = "ABCD"
    ok = []
    for i, cs in enumerate(opts):
        produced = set().union(*[links[c] for c in cs])
        if obs <= produced:
            ok.append(letters[i])
    text = "\n".join(f"- A '{causes[c]}' event makes these happen: {', '.join(effects[e] for e in sorted(links[c]))}." for c in range(5))
    optt = "\n".join(f"  {letters[i]}. {' + '.join(causes[c] for c in sorted(cs))}" for i, cs in enumerate(opts))
    prompt = (f"Known causal links (an effect happens if at least one active cause produces it; nothing else produces effects):\n{text}\n\n"
              f"Observed: {', '.join(effects[e] for e in sorted(obs))} all happened.\n\n"
              f"Which candidate sets of active causes would FULLY explain the observation (every observed effect produced)?\n{optt}")
    return _item("abductive_explanation", seed, variant, prompt, ",".join(ok) if ok else "NONE", "choice_set",
                 {"kind": "abduction", "links": {str(k): sorted(v) for k, v in links.items()}, "obs": sorted(obs),
                  "options": [sorted(o) for o in opts], "answer": ok}, 2)


@category("hypothesis_evaluation", "induction")
def _hypothesis(seed, variant):
    rng = random.Random(seed)
    vr = _vocab(seed, variant)
    x, y = nl.words(vr, 2)
    n = 5 + seed % 4
    rows = []
    refuted = seed % 2 == 0
    for _ in range(n):
        px = rng.random() < .6
        py = True if px else rng.random() < .5
        rows.append([px, py])
    if refuted and not any(a and not b for a, b in rows):
        rows[rng.randrange(n)] = [True, False]
    if not refuted:
        rows = [[a, True if a else b] for a, b in rows]
        if not any(a for a, _b in rows):
            rows[0] = [True, True]
    label = "Refuted" if any(a and not b for a, b in rows) else "Not refuted"
    lines = "\n".join(f"  Trial {i + 1}: {x} {'present' if a else 'absent'}; {y} {'occurred' if b else 'did not occur'}." for i, (a, b) in enumerate(rows))
    prompt = (f"A researcher hypothesises: \"Whenever {x} is present, {y} occurs.\" The recorded trials are:\n{lines}\n\n"
              "Do these trials refute the hypothesis, or do they merely fail to refute it? "
              "Answer Refuted or Not refuted (a hypothesis is never *proved* by finitely many trials).")
    return _item("hypothesis_evaluation", seed, variant, prompt, label, "refute",
                 {"kind": "hypothesis", "rows": rows}, 1)


# =========================================================================================== public API
def generate(cat: str, seed: int, variant: int = 0) -> dict:
    _CTX["cat"] = cat
    return _GEN[cat](seed, variant)


def build(seeds: int = 24, variants: int = 3, cats: list[str] | None = None) -> list[dict]:
    out = []
    for cat in (cats or list(_GEN)):
        for s in range(seeds):
            for v in range(variants):
                out.append(generate(cat, s, v))
    return out


# --------------------------------------------------------------------------------------- verification
def verify_item(item: dict) -> tuple[bool, str]:
    """Re-derive the target from the witness with the formal engines. A mismatch is a *dataset* bug."""
    w, tgt = item["witness"], item["target"]
    kind = w["kind"]
    try:
        if kind == "propositional":
            lab = P.three_way([P.parse(x) for x in w["premises"]], P.parse(w["conclusion"])).label
            return lab == tgt, f"engine={lab} target={tgt}"
        if kind == "equivalence":
            lab = "Yes" if P.equivalent(P.parse(w["left"]), P.parse(w["right"])) else "No"
            return lab == tgt, f"engine={lab}"
        if kind == "evaluate":
            lab = "True" if P.evaluate(P.parse(w["formula"]), w["model"]) else "False"
            return lab == tgt, f"engine={lab}"
        if kind == "consistency":
            lab = "Yes" if P.satisfiable(*[P.parse(x) for x in w["premises"]]) is not None else "No"
            return lab == tgt, f"engine={lab}"
        if kind == "fol":
            lab = fol.three_way(w["premises"], w["conclusion"]).label
            return lab == tgt, f"z3={lab}"
        if kind in ("rules", "proof"):
            th = _theory_from_wit(w)
            lab, _d = R.answer(th, tuple(w["atom"]))
            return lab == tgt, f"closure={lab}"
        if kind == "plan":
            return _verify_plan(item)
        if kind == "constraints":
            ok, _bad = C.check_assignment(w["spec"], _unique_assignment(w["spec"]))
            uniq, val = C.unique_solution(w["spec"], w["ask"])
            return bool(ok and uniq and str(val) == tgt), f"z3 unique={uniq} value={val}"
        if kind == "constraints_status":
            lab = "Yes" if C.status(w["spec"])[0] == "sat" else "No"
            return lab == tgt, f"z3={lab}"
        if kind == "temporal":
            lab = C.three_way(w["spec"], w["claim"])
            return lab == tgt, f"z3={lab}"
        if kind == "scm":
            mech = {k: tuple(v) for k, v in w["mech"].items()}
            val = _run_scm(w["vars"], w["nroots"], mech, w["roots"], w["do"])
            return ("True" if val[w["target"]] else "False") == tgt, "scm"
        if kind == "scm_obs":
            mech = {k: tuple(v) for k, v in w["mech"].items()}
            roots = {v: w["obs"][v] for v in w["vars"][: w["nroots"]]}
            full = _run_scm(w["vars"], w["nroots"], mech, roots)
            lab = "Yes" if all(full[v] == w["obs"][v] for v in w["vars"]) else "No"
            return lab == tgt, "scm"
        if kind == "sequence":
            return str(w["answer"]) == tgt, "sequence"
        if kind == "abduction":
            links = {int(k): set(v) for k, v in w["links"].items()}
            ok = [("ABCD")[i] for i, cs in enumerate(w["options"]) if set(w["obs"]) <= set().union(*[links[c] for c in cs])]
            return (",".join(ok) if ok else "NONE") == tgt, "closure"
        if kind == "hypothesis":
            lab = "Refuted" if any(a and not b for a, b in w["rows"]) else "Not refuted"
            return lab == tgt, "rows"
        if kind == "set":
            return (", ".join(w["answer"]) if w["answer"] else "NONE") == tgt, "closure"
    except Exception as exc:                                       # a verifier crash is a failure, never a pass
        return False, f"verifier raised {type(exc).__name__}: {exc}"
    return False, f"no verifier for kind {kind!r}"


def _unique_assignment(spec):
    st, model = C.status(spec)
    return {k: v for k, v in (model or {}).items() if k in spec["vars"]}


def _theory_from_wit(w) -> R.Theory:
    facts = {k: (tuple(v[0]), v[1]) for k, v in w["facts"].items()}
    rules = {k: R.Rule(k, tuple((tuple(a), p) for a, p in r["body"]), (tuple(r["head"][0]), r["head"][1]))
             for k, r in w["rules"].items()}
    return R.Theory(facts, rules, w.get("semantics", "cwa"))


def _verify_plan(item) -> tuple[bool, str]:
    w, tgt, cat = item["witness"], item["target"], item["category"]
    dom = PL.domain_from_dict(w["domain"])
    init = [tuple(a) for a in w["init"]]
    goal = PL.Goal(pos=tuple(tuple(a) for a in w["goal"]["pos"]), neg=tuple(tuple(a) for a in w["goal"]["neg"]))
    if cat == "plan_generation":
        st, plan = PL.solve(dom, init, goal)
        ok = st == "solved" and plan is not None and len(plan) == w["optimal_length"]
        z3ok = PL.z3_reachable(dom, init, goal, horizon=len(plan)) is True if ok and len(plan) <= 8 else True
        return bool(ok and z3ok), f"bfs={st} len={len(plan) if plan else None}"
    if cat == "plan_validation":
        rep = PL.validate_plan(dom, init, [(n, tuple(a)) for n, a in w["candidate"]], goal)
        return ("Valid" if rep.valid else "Invalid") == tgt and rep.failed_step == w["failed_step"], f"valid={rep.valid}"
    if cat == "state_progression":
        rep = PL.validate_plan(dom, init, [(n, tuple(a)) for n, a in w["prefix"]], PL.Goal())
        return ("True" if tuple(w["probe"]) in rep.final_state else "False") == tgt, "simulated"
    if cat == "action_applicability":
        name, args = w["action"]
        sch = dom.by_name()[name]
        ok, _ = PL._applicable(sch, dict(zip(sch.params, args)), frozenset(init))
        return ("Yes" if ok else "No") == tgt, "applicable" if ok else "not applicable"
    if cat == "reachability":
        st, _p = PL.solve(dom, init, goal)
        z = PL.z3_reachable(dom, init, goal, horizon=8) if st == "unreachable" else True
        return (("Reachable" if st == "solved" else "Unreachable") == tgt) and z is not None and (st != "unreachable" or z is False), st
    if cat == "dag_executability":
        st, _p = PL.solve(dom, init, goal)
        return ("Executable" if st == "solved" else "Deadlock") == tgt, st
    return False, "unknown planning category"
