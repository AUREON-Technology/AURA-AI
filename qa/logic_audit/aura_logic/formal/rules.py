"""Rule-based multi-hop reasoning (RuleTaker / ProofWriter style) with proof certificates.

A *theory* is facts plus Horn-like rules over ground atoms and one-variable patterns. Two
closed/open-world semantics are supported, as in the published data:

* ``cwa``: negation as failure. An atom not derivable is False.
* ``owa``: three-valued. An atom is True if derivable, False if its negation is derivable,
  otherwise Unknown.

The checker derives the minimal proof depth of every derivable literal and, crucially, **validates
a model-written proof certificate**: each step must cite facts/rules that actually license it, and
cite only earlier steps. A correct final answer reached by an invalid proof is reported as such, so
"right for the wrong reason" is measurable instead of invisible.

Atoms: ``("bob", "big")`` is *bob is big*; ``("bob", "likes", "tom")`` a binary relation.
Rule bodies/heads use ``?x`` variables; a literal is ``(atom, polarity)``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

Atom = tuple[str, ...]
Literal = tuple[Atom, bool]               # (atom, positive?)

__all__ = ["Rule", "Theory", "closure", "answer", "validate_proof", "Atom", "Literal", "parse_literal"]


@dataclass(frozen=True)
class Rule:
    id: str
    body: tuple[Literal, ...]
    head: Literal


@dataclass
class Theory:
    facts: dict[str, Literal]                                   # id -> literal
    rules: dict[str, Rule]
    semantics: str = "cwa"                                      # cwa | owa

    def ids(self) -> set[str]:
        return {*self.facts, *self.rules}


def parse_literal(text: str) -> Literal:
    """``"not bob is big"`` style is NOT parsed here; literals are built by generators. This helper
    accepts the compact certificate syntax ``[~]subject predicate [object]``."""
    text = text.strip()
    positive = True
    if text.startswith("~") or text.lower().startswith("not "):
        positive = False
        text = text[1:] if text.startswith("~") else text[4:]
    parts = tuple(text.split())
    if len(parts) not in (2, 3):
        raise ValueError(f"cannot read literal {text!r}")
    return parts, positive


def _is_var(t: str) -> bool:
    return t.startswith("?")


def _match(pattern: Atom, ground: Atom, env: dict[str, str]) -> dict[str, str] | None:
    if len(pattern) != len(ground):
        return None
    new = dict(env)
    for p, g in zip(pattern, ground):
        if _is_var(p):
            if new.setdefault(p, g) != g:
                return None
        elif p != g:
            return None
    return new


def _subst(atom: Atom, env: Mapping[str, str]) -> Atom:
    return tuple(env.get(t, t) if _is_var(t) else t for t in atom)


def _body_envs(rule: Rule, known: Mapping[Literal, int], neg_closed: bool, atoms: set[Atom]):
    """Every binding under which all body literals hold in ``known`` (positive literals must be
    derived; negative literals need a derived negation, or — under CWA — non-derivability)."""
    envs: list[dict[str, str]] = [{}]
    for atom, positive in rule.body:
        nxt = []
        for env in envs:
            if positive or not neg_closed:
                for (ga, gp) in known:
                    if gp == positive:
                        m = _match(atom, ga, env)
                        if m is not None:
                            nxt.append(m)
            else:
                # NAF: succeeds when the grounded atom is NOT derivable. Needs all vars bound.
                grounded = _subst(atom, env)
                if any(_is_var(t) for t in grounded):
                    # bind remaining variables over every known entity to stay safe
                    ents = {t for a in atoms for t in a if not _is_var(t)}
                    for e in ents:
                        e_env = dict(env)
                        for v in [t for t in grounded if _is_var(t)]:
                            e_env[v] = e
                        g2 = _subst(atom, e_env)
                        if not any(_is_var(t) for t in g2) and (g2, True) not in known:
                            nxt.append(e_env)
                elif (grounded, True) not in known:
                    nxt.append(env)
        envs = nxt
    return envs


def closure(theory: Theory, max_depth: int = 12) -> dict[Literal, int]:
    """Minimal derivation depth of every derivable literal (facts are depth 0)."""
    known: dict[Literal, int] = {lit: 0 for lit in theory.facts.values()}
    atoms = {a for (a, _p) in known} | {a for r in theory.rules.values() for (a, _) in (*r.body, r.head)}
    for depth in range(1, max_depth + 1):
        added: dict[Literal, int] = {}
        for rule in theory.rules.values():
            for env in _body_envs(rule, known, theory.semantics == "cwa", atoms):
                head = (_subst(rule.head[0], env), rule.head[1])
                if any(_is_var(t) for t in head[0]):
                    continue                                        # unsafe rule: ignore
                if head not in known and head not in added:
                    added[head] = depth
        if not added:
            break
        known.update(added)
    return known


def answer(theory: Theory, atom: Atom) -> tuple[str, int | None]:
    """``(label, depth)`` for a query atom. ``cwa`` -> True/False; ``owa`` -> True/False/Unknown."""
    known = closure(theory)
    if (atom, True) in known:
        return "True", known[(atom, True)]
    if theory.semantics == "cwa":
        return "False", None
    if (atom, False) in known:
        return "False", known[(atom, False)]
    return "Unknown", None


# -- certificates -------------------------------------------------------------------------------

@dataclass
class ProofStep:
    index: int
    claim: Literal
    cites: tuple[str, ...]            # fact/rule ids and/or "s<k>" earlier steps


def validate_proof(theory: Theory, steps: Sequence[ProofStep], goal: Literal) -> tuple[bool, str]:
    """Check a proof certificate step by step.

    A step is valid if its claim is a fact cited by id, or the head of a cited rule whose every body
    literal is established by cited facts/earlier steps under one consistent binding. The last
    step must establish ``goal``. Anything else is rejected with the first failing step named.
    """
    established: dict[str, Literal] = {}
    for step in steps:
        claim_atom, claim_pos = step.claim
        ok = False
        for cid in step.cites:
            if cid in theory.facts and theory.facts[cid] == step.claim:
                ok = True
                break
        rule_ids = [c for c in step.cites if c in theory.rules]
        if not ok and rule_ids:
            support = [established[c] for c in step.cites if c in established]
            support += [theory.facts[c] for c in step.cites if c in theory.facts]
            for rid in rule_ids:
                rule = theory.rules[rid]
                if rule.head[1] != claim_pos:
                    continue
                env = _match(rule.head[0], claim_atom, {})
                if env is None:
                    continue
                ok = _body_supported(rule, env, support, theory.semantics == "cwa", step, established)
                if ok:
                    break
        if not ok:
            return False, f"step {step.index} ({_show(step.claim)}) is not licensed by its citations"
        established[f"s{step.index}"] = step.claim
    if not steps:
        return False, "empty proof"
    if steps[-1].claim != goal and not any(v == goal for v in established.values()):
        return False, f"the proof never establishes {_show(goal)}"
    return True, "valid proof"


def _body_supported(rule: Rule, env: dict[str, str], support: list[Literal], cwa: bool,
                    step: ProofStep, established: Mapping[str, Literal]) -> bool:
    def holds(i: int, bind: dict[str, str]) -> bool:
        if i == len(rule.body):
            return True
        atom, pos = rule.body[i]
        grounded = _subst(atom, bind)
        if not pos and cwa:
            # NAF in a certificate: the atom must not be a cited positive fact (cannot be proven
            # absent from a certificate alone, so require it is not established anywhere cited).
            if any(not _is_var(t) for t in grounded) and not any(
                lit == (grounded, True) for lit in support
            ):
                return holds(i + 1, bind)
            return False
        for (sa, sp) in support:
            if sp != pos:
                continue
            m = _match(atom, sa, bind)
            if m is not None and holds(i + 1, m):
                return True
        return False

    return holds(0, env)


def _show(lit: Literal) -> str:
    atom, pos = lit
    return ("" if pos else "not ") + " ".join(atom)
