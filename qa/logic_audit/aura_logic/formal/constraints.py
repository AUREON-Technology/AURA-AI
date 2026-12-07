"""Numeric and temporal constraints, decided by Z3 over integers.

A spec is plain data::

    {"vars": {"x": [0, 100], "y": [0, 100]},
     "constraints": ["x + y == 10", "x > 2*y"],
     "events": ["a", "b"],                       # optional: adds s_a < e_a, s_b < e_b
     "temporal": ["before(a, b)", "during(a, c)"]}

Expressions are parsed with :mod:`ast` against a strict whitelist (arithmetic, comparisons,
``and/or/not``, ``implies(a, b)``, ``abs``, ``min``, ``max``). Nothing is ever passed to ``eval``.

Temporal relations are Allen-style over integer start/end points: ``before, after, meets, overlaps,
during, contains, starts, finishes, equals, disjoint``.
"""

from __future__ import annotations

import ast
from typing import Mapping, Sequence

__all__ = ["compile_spec", "check_assignment", "status", "entails_claim", "three_way", "unique_solution",
           "ConstraintError"]


class ConstraintError(ValueError):
    pass


_ALLEN = {
    "before": lambda a, b: f"e_{a} < s_{b}",
    "after": lambda a, b: f"e_{b} < s_{a}",
    "meets": lambda a, b: f"e_{a} == s_{b}",
    "overlaps": lambda a, b: f"(s_{a} < s_{b} and s_{b} < e_{a} and e_{a} < e_{b})",
    "during": lambda a, b: f"(s_{b} < s_{a} and e_{a} < e_{b})",
    "contains": lambda a, b: f"(s_{a} < s_{b} and e_{b} < e_{a})",
    "starts": lambda a, b: f"(s_{a} == s_{b} and e_{a} < e_{b})",
    "finishes": lambda a, b: f"(e_{a} == e_{b} and s_{b} < s_{a})",
    "equals": lambda a, b: f"(s_{a} == s_{b} and e_{a} == e_{b})",
    "disjoint": lambda a, b: f"(e_{a} < s_{b} or e_{b} < s_{a})",
}


def _expand_temporal(item: str) -> str:
    item = item.strip()
    name, _, rest = item.partition("(")
    if name in _ALLEN and rest.endswith(")"):
        a, _, b = rest[:-1].partition(",")
        return _ALLEN[name](a.strip(), b.strip())
    return item


def _to_z3(node: ast.AST, env: Mapping[str, object], z3):
    def rec(n):
        return _to_z3(n, env, z3)

    if isinstance(node, ast.Expression):
        return rec(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, bool)):
        return z3.BoolVal(node.value) if isinstance(node.value, bool) else z3.IntVal(node.value)
    if isinstance(node, ast.Name):
        if node.id not in env:
            raise ConstraintError(f"unknown variable {node.id!r}")
        return env[node.id]
    if isinstance(node, ast.UnaryOp):
        v = rec(node.operand)
        if isinstance(node.op, ast.USub):
            return -v
        if isinstance(node.op, ast.UAdd):
            return v
        if isinstance(node.op, ast.Not):
            return z3.Not(v)
    if isinstance(node, ast.BinOp):
        a, b = rec(node.left), rec(node.right)
        ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b,
               ast.FloorDiv: lambda: a / b, ast.Mod: lambda: a % b}
        for t, fn in ops.items():
            if isinstance(node.op, t):
                return fn()
    if isinstance(node, ast.BoolOp):
        vals = [rec(v) for v in node.values]
        return z3.And(*vals) if isinstance(node.op, ast.And) else z3.Or(*vals)
    if isinstance(node, ast.Compare):
        parts, left = [], rec(node.left)
        for op, comp in zip(node.ops, node.comparators):
            right = rec(comp)
            cmp = {ast.Lt: left < right, ast.LtE: left <= right, ast.Gt: left > right,
                   ast.GtE: left >= right, ast.Eq: left == right, ast.NotEq: left != right}
            for t, v in cmp.items():
                if isinstance(op, t):
                    parts.append(v)
                    break
            else:
                raise ConstraintError("unsupported comparison")
            left = right
        return parts[0] if len(parts) == 1 else z3.And(*parts)
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        args = [rec(a) for a in node.args]
        fn = node.func.id
        if fn == "implies" and len(args) == 2:
            return z3.Implies(args[0], args[1])
        if fn == "abs" and len(args) == 1:
            return z3.If(args[0] >= 0, args[0], -args[0])
        if fn in ("min", "max") and len(args) == 2:
            return z3.If(args[0] <= args[1], args[0], args[1]) if fn == "min" else z3.If(args[0] >= args[1], args[0], args[1])
    raise ConstraintError(f"unsupported expression element: {ast.dump(node)[:60]}")


def compile_spec(spec: Mapping):
    import z3

    env: dict[str, object] = {}
    solver_cons = []
    for name, bounds in spec.get("vars", {}).items():
        v = z3.Int(name)
        env[name] = v
        if bounds:
            solver_cons.append(v >= bounds[0])
            solver_cons.append(v <= bounds[1])
    for ev in spec.get("events", []):
        env[f"s_{ev}"], env[f"e_{ev}"] = z3.Int(f"s_{ev}"), z3.Int(f"e_{ev}")
        solver_cons.append(env[f"s_{ev}"] < env[f"e_{ev}"])
    texts = [*spec.get("constraints", []), *[_expand_temporal(t) for t in spec.get("temporal", [])]]
    for t in texts:
        try:
            tree = ast.parse(t, mode="eval")
        except SyntaxError as exc:
            raise ConstraintError(f"cannot parse {t!r}: {exc}") from exc
        solver_cons.append(_to_z3(tree, env, z3))
    return z3, env, solver_cons, texts


def _solver(z3, cons, extra=(), timeout_ms=15_000):
    s = z3.Solver()
    s.set("timeout", timeout_ms)
    for c in (*cons, *extra):
        s.add(c)
    return s


def status(spec: Mapping) -> tuple[str, dict | None]:
    z3, env, cons, _ = compile_spec(spec)
    s = _solver(z3, cons)
    r = s.check()
    if r == z3.sat:
        m = s.model()
        return "sat", {k: m.eval(v, model_completion=True).as_long() for k, v in env.items()}
    return ("unsat", None) if r == z3.unsat else ("unknown", None)


def check_assignment(spec: Mapping, assignment: Mapping[str, int]) -> tuple[bool, list[str]]:
    """Which constraints (by text) the proposed assignment violates. Pure evaluation: an
    assignment is accepted only if every constraint holds, with no appeal to how it was derived."""
    z3, env, cons, texts = compile_spec(spec)
    missing = [k for k in spec.get("vars", {}) if k not in assignment]
    if missing:
        return False, [f"unassigned: {missing}"]
    pins = [env[k] == int(v) for k, v in assignment.items() if k in env]
    bad = []
    for i, c in enumerate(cons):
        s = _solver(z3, pins, [z3.Not(c)])
        if s.check() == z3.sat:
            bad.append(f"constraint #{i + 1} fails")
    return (not bad), bad


def entails_claim(spec: Mapping, claim: str) -> bool | None:
    z3, env, cons, _ = compile_spec(spec)
    c = _to_z3(ast.parse(_expand_temporal(claim), mode="eval"), env, z3)
    r = _solver(z3, cons, [z3.Not(c)]).check()
    return True if r == z3.unsat else False if r == z3.sat else None


def three_way(spec: Mapping, claim: str) -> str:
    """True / False / Unknown / Inconsistent, as for propositional items."""
    if status(spec)[0] == "unsat":
        return "Inconsistent"
    pos = entails_claim(spec, claim)
    z3, env, cons, _ = compile_spec(spec)
    neg_claim = _to_z3(ast.parse(_expand_temporal(claim), mode="eval"), env, z3)
    neg = _solver(z3, cons, [neg_claim]).check()
    if pos is True:
        return "True"
    if neg == z3.unsat:
        return "False"
    if pos is None or neg == z3.unknown:
        return "Undecided"
    return "Unknown"


def unique_solution(spec: Mapping, var: str) -> tuple[bool, int | None]:
    """Is ``var`` determined by the spec? Returns (unique?, value)."""
    z3, env, cons, _ = compile_spec(spec)
    s = _solver(z3, cons)
    if s.check() != z3.sat:
        return False, None
    v = s.model().eval(env[var], model_completion=True)
    if _solver(z3, cons, [env[var] != v]).check() == z3.unsat:
        return True, v.as_long()
    return False, v.as_long()
