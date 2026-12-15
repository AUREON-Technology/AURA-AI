"""Propositional logic: parser, exact evaluator, three-way entailment and witnesses.

This module is the *independent* source of truth for propositional items. It never trusts a
model's explanation: an expected label is computed here, and a model-supplied counter-model is
accepted only if :func:`evaluate` confirms it.

Syntax (ASCII or Unicode, case-sensitive identifiers)::

    ~p  !p  ¬p          negation
    p & q   p ∧ q       conjunction
    p | q   p ∨ q       disjunction
    p ^ q   p ⊕ q       exclusive or
    p -> q  p → q       implication (right associative)
    p <-> q p ↔ q       biconditional
    T F  true false     constants

Two engines answer every query and must agree: an exact truth table (≤ ``MAX_TABLE_VARS``
variables) and Z3 (always available when ``z3`` imports). Disagreement raises, because a verifier
that cannot agree with itself must not grade anything.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

MAX_TABLE_VARS = 18

__all__ = [
    "Formula", "parse", "evaluate", "variables", "Verdict", "entails", "equivalent",
    "satisfiable", "tautology", "contradiction", "three_way", "check_countermodel",
    "ParseError", "to_text",
]


class ParseError(ValueError):
    pass


# -- AST ------------------------------------------------------------------------------------

@dataclass(frozen=True)
class Formula:
    op: str                       # var | const | not | and | or | xor | imp | iff
    args: tuple = ()
    name: str | None = None
    value: bool | None = None

    def __str__(self) -> str:  # pragma: no cover - debugging aid
        return to_text(self)


def _var(name: str) -> Formula:
    return Formula("var", name=name)


def _const(value: bool) -> Formula:
    return Formula("const", value=value)


_TOKEN = re.compile(
    r"\s*(<->|↔|->|→|¬|∧|∨|⊕|[~!&|^()]|[A-Za-z_][A-Za-z_0-9']*)"
)
_ALIASES = {"↔": "<->", "→": "->", "¬": "~", "!": "~", "∧": "&", "∨": "|", "⊕": "^"}
_CONSTS = {"T": True, "true": True, "True": True, "F": False, "false": False, "False": False}


def _tokenize(text: str) -> list[str]:
    pos, out = 0, []
    text = text.strip()
    while pos < len(text):
        m = _TOKEN.match(text, pos)
        if not m:
            raise ParseError(f"unexpected character at {pos}: {text[pos:pos + 10]!r}")
        out.append(_ALIASES.get(m.group(1), m.group(1)))
        pos = m.end()
    return out


class _Parser:
    def __init__(self, tokens: list[str]) -> None:
        self.t, self.i = tokens, 0

    def peek(self) -> str | None:
        return self.t[self.i] if self.i < len(self.t) else None

    def eat(self, expected: str | None = None) -> str:
        tok = self.peek()
        if tok is None or (expected is not None and tok != expected):
            raise ParseError(f"expected {expected or 'token'}, found {tok!r}")
        self.i += 1
        return tok

    # precedence (low -> high): <->, ->, |, ^, &, ~
    def iff(self) -> Formula:
        left = self.imp()
        while self.peek() == "<->":
            self.eat()
            left = Formula("iff", (left, self.imp()))
        return left

    def imp(self) -> Formula:
        left = self.or_()
        if self.peek() == "->":
            self.eat()
            return Formula("imp", (left, self.imp()))
        return left

    def or_(self) -> Formula:
        left = self.xor()
        while self.peek() == "|":
            self.eat()
            left = Formula("or", (left, self.xor()))
        return left

    def xor(self) -> Formula:
        left = self.and_()
        while self.peek() == "^":
            self.eat()
            left = Formula("xor", (left, self.and_()))
        return left

    def and_(self) -> Formula:
        left = self.not_()
        while self.peek() == "&":
            self.eat()
            left = Formula("and", (left, self.not_()))
        return left

    def not_(self) -> Formula:
        if self.peek() == "~":
            self.eat()
            return Formula("not", (self.not_(),))
        return self.atom()

    def atom(self) -> Formula:
        tok = self.eat()
        if tok == "(":
            inner = self.iff()
            self.eat(")")
            return inner
        if tok in _CONSTS:
            return _const(_CONSTS[tok])
        if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9']*", tok):
            return _var(tok)
        raise ParseError(f"unexpected token {tok!r}")


def parse(text: str) -> Formula:
    p = _Parser(_tokenize(text))
    node = p.iff()
    if p.peek() is not None:
        raise ParseError(f"trailing input at token {p.peek()!r}")
    return node


def to_text(f: Formula) -> str:
    if f.op == "var":
        return f.name or ""
    if f.op == "const":
        return "T" if f.value else "F"
    if f.op == "not":
        return f"~{to_text(f.args[0])}"
    sym = {"and": "&", "or": "|", "xor": "^", "imp": "->", "iff": "<->"}[f.op]
    return f"({to_text(f.args[0])} {sym} {to_text(f.args[1])})"


def variables(*formulas: Formula) -> list[str]:
    seen: dict[str, None] = {}

    def walk(f: Formula) -> None:
        if f.op == "var":
            seen.setdefault(f.name or "", None)
        for a in f.args:
            walk(a)

    for f in formulas:
        walk(f)
    return sorted(seen)


def evaluate(f: Formula, model: Mapping[str, bool]) -> bool:
    op = f.op
    if op == "var":
        if f.name not in model:
            raise KeyError(f"model leaves {f.name!r} unassigned")
        return bool(model[f.name])
    if op == "const":
        return bool(f.value)
    if op == "not":
        return not evaluate(f.args[0], model)
    a, b = evaluate(f.args[0], model), evaluate(f.args[1], model)
    return {"and": a and b, "or": a or b, "xor": a != b, "imp": (not a) or b, "iff": a == b}[op]


# -- engines --------------------------------------------------------------------------------

def _models(names: Sequence[str]) -> Iterable[dict[str, bool]]:
    for bits in itertools.product((False, True), repeat=len(names)):
        yield dict(zip(names, bits))


def _table_find(constraints: Sequence[Formula], names: Sequence[str]) -> dict[str, bool] | None:
    for m in _models(names):
        if all(evaluate(c, m) for c in constraints):
            return m
    return None


def _z3_find(constraints: Sequence[Formula], names: Sequence[str]):
    import z3  # local: the table engine works without it

    zv = {n: z3.Bool(n) for n in names}

    def conv(f: Formula):
        if f.op == "var":
            return zv[f.name]
        if f.op == "const":
            return z3.BoolVal(bool(f.value))
        if f.op == "not":
            return z3.Not(conv(f.args[0]))
        a, b = conv(f.args[0]), conv(f.args[1])
        return {"and": z3.And(a, b), "or": z3.Or(a, b), "xor": z3.Xor(a, b),
                "imp": z3.Implies(a, b), "iff": a == b}[f.op]

    s = z3.Solver()
    s.set("timeout", 20_000)
    for c in constraints:
        s.add(conv(c))
    r = s.check()
    if r == z3.unsat:
        return None
    if r != z3.sat:
        raise RuntimeError("z3 returned unknown on a propositional query")
    m = s.model()
    return {n: bool(z3.is_true(m.eval(zv[n], model_completion=True))) for n in names}


def _find(constraints: Sequence[Formula]) -> dict[str, bool] | None:
    """A model of every constraint, or None. Both engines run when they can, and must agree."""
    names = variables(*constraints)
    table = _table_find(constraints, names) if len(names) <= MAX_TABLE_VARS else "skip"
    try:
        z3m = _z3_find(constraints, names)
        z3_ok = True
    except ImportError:
        z3m, z3_ok = None, False
    if table == "skip":
        if not z3_ok:
            raise RuntimeError(f"{len(names)} variables exceed the table limit and z3 is missing")
        return z3m
    if z3_ok and (table is None) != (z3m is None):
        raise RuntimeError("truth table and z3 disagree: a verifier bug, refusing to grade")
    if table is not None and z3_ok and z3m is not None:
        assert all(evaluate(c, z3m) for c in constraints), "z3 model fails evaluation"
    return table


def satisfiable(*fs: Formula) -> dict[str, bool] | None:
    return _find(list(fs))


def tautology(f: Formula) -> bool:
    return _find([Formula("not", (f,))]) is None


def contradiction(f: Formula) -> bool:
    return _find([f]) is None


def entails(premises: Sequence[Formula], conclusion: Formula) -> bool:
    return _find([*premises, Formula("not", (conclusion,))]) is None


def equivalent(a: Formula, b: Formula) -> bool:
    return tautology(Formula("iff", (a, b)))


# -- three-way verdict ------------------------------------------------------------------------

@dataclass(frozen=True)
class Verdict:
    label: str                                  # True | False | Unknown | Inconsistent
    model_for_conclusion: dict | None = None    # premises ∧ c
    model_for_negation: dict | None = None      # premises ∧ ¬c


def three_way(premises: Sequence[Formula], conclusion: Formula) -> Verdict:
    """``True`` = entailed, ``False`` = the negation is entailed, ``Unknown`` = both consistent,
    ``Inconsistent`` = the premises themselves have no model (everything follows; a well-formed
    item avoids this, and generators reject it)."""
    if satisfiable(*premises) is None:
        return Verdict("Inconsistent")
    with_c = satisfiable(*premises, conclusion)
    with_not = satisfiable(*premises, Formula("not", (conclusion,)))
    if with_not is None:
        return Verdict("True", with_c, None)
    if with_c is None:
        return Verdict("False", None, with_not)
    return Verdict("Unknown", with_c, with_not)


def check_countermodel(premises: Sequence[Formula], conclusion: Formula,
                       model: Mapping[str, bool]) -> tuple[bool, str]:
    """Is ``model`` a genuine counter-model (all premises true, conclusion false)?"""
    needed = set(variables(*premises, conclusion))
    missing = needed - set(model)
    if missing:
        return False, f"model leaves {sorted(missing)} unassigned"
    for i, p in enumerate(premises):
        if not evaluate(p, model):
            return False, f"premise {i + 1} is false in the proposed model"
    if evaluate(conclusion, model):
        return False, "the conclusion is true in the proposed model, so it is not a counter-model"
    return True, "valid counter-model"
