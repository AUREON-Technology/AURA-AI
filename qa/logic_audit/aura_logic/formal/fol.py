"""First-order logic over one sort, decided by Z3.

Syntax::

    forall x. (Dog(x) -> Animal(x))        ∀ x . …   also accepted
    exists x y. (Likes(x, y) & ~Likes(y, x))
    Dog(rex)   ~Black(rex)   rex = fido
    P -> Q   P <-> Q   P & Q   P | Q   P ^ Q

Lower-case-initial bare identifiers that are not bound by a quantifier are constants; predicate
names start with an upper-case letter. Predicate arity is inferred from first use and must stay
consistent (an arity clash is a ParseError, not a silent redeclaration).

Verdicts mirror FOLIO: ``True`` (entailed), ``False`` (negation entailed), ``Uncertain`` (neither).
A solver that cannot decide returns ``Unknown`` and the caller must treat the item as *ungradable*
rather than guess. Z3 is complete for many but not all first-order problems; a timeout is surfaced,
never converted into ``Uncertain``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Sequence

__all__ = ["FolParseError", "FolVerdict", "compile_formulas", "three_way", "entails"]


class FolParseError(ValueError):
    pass


_TOK = re.compile(r"\s*(<->|↔|->|→|¬|∧|∨|⊕|∀|∃|[~!&|^().,=]|[A-Za-z_][A-Za-z_0-9']*)")
_ALIAS = {"↔": "<->", "→": "->", "¬": "~", "!": "~", "∧": "&", "∨": "|", "⊕": "^",
          "∀": "forall", "∃": "exists"}


def _tokens(text: str) -> list[str]:
    out, pos, text = [], 0, text.strip()
    while pos < len(text):
        m = _TOK.match(text, pos)
        if not m:
            raise FolParseError(f"unexpected character: {text[pos:pos + 12]!r}")
        out.append(_ALIAS.get(m.group(1), m.group(1)))
        pos = m.end()
    return out


@dataclass
class _Ctx:
    z3: object
    sort: object
    preds: dict
    consts: dict

    def pred(self, name: str, arity: int):
        known = self.preds.get(name)
        if known is not None:
            if known[1] != arity:
                raise FolParseError(f"predicate {name} used with arity {known[1]} and {arity}")
            return known[0]
        z3 = self.z3
        fn = z3.Function(name, *([self.sort] * arity), z3.BoolSort())
        self.preds[name] = (fn, arity)
        return fn

    def const(self, name: str):
        if name not in self.consts:
            self.consts[name] = self.z3.Const(name, self.sort)
        return self.consts[name]


class _P:
    def __init__(self, toks: list[str], ctx: _Ctx) -> None:
        self.t, self.i, self.c = toks, 0, ctx

    def peek(self):
        return self.t[self.i] if self.i < len(self.t) else None

    def eat(self, exp=None):
        tok = self.peek()
        if tok is None or (exp is not None and tok != exp):
            raise FolParseError(f"expected {exp or 'token'}, found {tok!r}")
        self.i += 1
        return tok

    def expr(self, env):
        return self.iff(env)

    def iff(self, env):
        left = self.imp(env)
        while self.peek() == "<->":
            self.eat()
            left = left == self.imp(env)
        return left

    def imp(self, env):
        z3 = self.c.z3
        left = self.or_(env)
        if self.peek() == "->":
            self.eat()
            return z3.Implies(left, self.imp(env))
        return left

    def or_(self, env):
        z3 = self.c.z3
        left = self.xor(env)
        while self.peek() == "|":
            self.eat()
            left = z3.Or(left, self.xor(env))
        return left

    def xor(self, env):
        z3 = self.c.z3
        left = self.and_(env)
        while self.peek() == "^":
            self.eat()
            left = z3.Xor(left, self.and_(env))
        return left

    def and_(self, env):
        z3 = self.c.z3
        left = self.un(env)
        while self.peek() == "&":
            self.eat()
            left = z3.And(left, self.un(env))
        return left

    def un(self, env):
        z3 = self.c.z3
        tok = self.peek()
        if tok == "~":
            self.eat()
            return z3.Not(self.un(env))
        if tok in ("forall", "exists"):
            self.eat()
            names = []
            while self.peek() not in (".", None) and re.fullmatch(r"[a-z_][A-Za-z_0-9']*", self.peek() or ""):
                names.append(self.eat())
                if self.peek() == ",":
                    self.eat()
            if not names:
                raise FolParseError("quantifier binds no variable")
            if self.peek() == ".":
                self.eat()
            bound = {n: z3.Const(f"v_{n}_{len(env)}", self.c.sort) for n in names}
            body = self.un_or_scope({**env, **bound})
            ctor = z3.ForAll if tok == "forall" else z3.Exists
            return ctor(list(bound.values()), body)
        return self.atom(env)

    def un_or_scope(self, env):
        # A quantifier's body extends as far right as possible (standard convention).
        return self.expr(env)

    def term(self, env):
        tok = self.eat()
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9']*", tok):
            raise FolParseError(f"bad term {tok!r}")
        if tok in env:
            return env[tok]
        return self.c.const(tok)

    def atom(self, env):
        z3 = self.c.z3
        tok = self.peek()
        if tok == "(":
            self.eat()
            inner = self.expr(env)
            self.eat(")")
            return inner
        if tok is None:
            raise FolParseError("unexpected end of input")
        # Predicate application or equality between terms.
        if re.fullmatch(r"[A-Z][A-Za-z_0-9']*", tok):
            name = self.eat()
            if self.peek() == "(":
                self.eat()
                args = [self.term(env)]
                while self.peek() == ",":
                    self.eat()
                    args.append(self.term(env))
                self.eat(")")
                return self.c.pred(name, len(args))(*args)
            return self.c.pred(name, 0)()                      # a 0-ary predicate (proposition)
        left = self.term(env)
        if self.peek() == "=":
            self.eat()
            return left == self.term(env)
        raise FolParseError(f"expected '=' after term {tok!r}")


def _ctx():
    import z3

    return _Ctx(z3=z3, sort=z3.DeclareSort("Obj"), preds={}, consts={})


def compile_formulas(texts: Sequence[str]):
    """Parse every formula against one shared signature. Returns ``(z3_exprs, ctx)``."""
    ctx = _ctx()
    out = []
    for text in texts:
        p = _P(_tokens(text), ctx)
        node = p.expr({})
        if p.peek() is not None:
            raise FolParseError(f"trailing input near {p.peek()!r} in {text!r}")
        out.append(node)
    return out, ctx


@dataclass(frozen=True)
class FolVerdict:
    label: str            # True | False | Uncertain | Unknown | Inconsistent
    detail: str = ""


def _check(z3, exprs, timeout_ms: int) -> str:
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    for e in exprs:
        s.add(e)
    r = s.check()
    return "sat" if r == z3.sat else "unsat" if r == z3.unsat else "unknown"


def three_way(premises: Sequence[str], conclusion: str, timeout_ms: int = 15_000) -> FolVerdict:
    (*pe, ce), ctx = compile_formulas([*premises, conclusion])
    z3 = ctx.z3
    base = _check(z3, pe, timeout_ms)
    if base == "unsat":
        return FolVerdict("Inconsistent", "the premises are contradictory")
    if base == "unknown":
        return FolVerdict("Unknown", "solver could not decide premise consistency")
    pos = _check(z3, [*pe, ce], timeout_ms)
    neg = _check(z3, [*pe, z3.Not(ce)], timeout_ms)
    if neg == "unsat":
        return FolVerdict("True")
    if pos == "unsat":
        return FolVerdict("False")
    if pos == "sat" and neg == "sat":
        return FolVerdict("Uncertain")
    return FolVerdict("Unknown", f"conclusion check: pos={pos} neg={neg}")


def entails(premises: Sequence[str], conclusion: str, timeout_ms: int = 15_000) -> bool | None:
    """True/False when decided, None when the solver could not decide."""
    (*pe, ce), ctx = compile_formulas([*premises, conclusion])
    r = _check(ctx.z3, [*pe, ctx.z3.Not(ce)], timeout_ms)
    return True if r == "unsat" else False if r == "sat" else None
