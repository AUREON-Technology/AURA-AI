"""STRIPS-style planning: independent state simulator, plan validator, BFS solver, Z3 cross-check.

A plan passes only if **every step is applicable in the state the previous steps produced** and
the **final state satisfies the goal**. A plan that "looks right" (right verbs, plausible order)
fails here the moment one precondition is unmet. The validator reports the first failing step, the
unmet precondition, the invariant violated and the mandatory intermediate state that was skipped,
so the diagnostic engine can say *which reasoning stage* broke.

State is a frozenset of ground atoms (tuples of strings). Action schemas use ``?x`` parameters.
Everything is plain data so datasets can serialise a domain to JSONL and the scorer can rebuild it.
"""

from __future__ import annotations

import itertools
import re
from collections import deque
from dataclasses import dataclass, field
from typing import Iterable, Mapping, Sequence

Atom = tuple[str, ...]
State = frozenset

__all__ = [
    "Schema", "Domain", "Goal", "PlanReport", "ground_actions", "apply_action", "validate_plan",
    "solve", "z3_reachable", "parse_plan_text", "domain_from_dict", "domain_to_dict", "Invariant",
]


@dataclass(frozen=True)
class Schema:
    name: str
    params: tuple[str, ...]
    pre_pos: tuple[Atom, ...] = ()
    pre_neg: tuple[Atom, ...] = ()
    add: tuple[Atom, ...] = ()
    delete: tuple[Atom, ...] = ()
    #: parameter name -> object type (None = any object). Keeps blocks from being "put on" a table
    #: of the wrong kind, etc.
    types: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Domain:
    schemas: tuple[Schema, ...]
    objects: tuple[tuple[str, str], ...]            # (object, type)

    def by_name(self) -> dict[str, Schema]:
        return {s.name: s for s in self.schemas}

    def of_type(self, t: str | None) -> list[str]:
        return [o for o, ot in self.objects if t is None or ot == t]


@dataclass(frozen=True)
class Goal:
    pos: tuple[Atom, ...] = ()
    neg: tuple[Atom, ...] = ()

    def holds(self, state: State) -> bool:
        return all(a in state for a in self.pos) and not any(a in state for a in self.neg)


@dataclass(frozen=True)
class Invariant:
    """``at_most_one``: among ``atoms`` no more than one may hold. ``implies``: a -> b always.
    ``never``: ``atoms[0]`` must never hold."""
    kind: str
    atoms: tuple[Atom, ...]

    def violated(self, state: State) -> bool:
        if self.kind == "at_most_one":
            return sum(a in state for a in self.atoms) > 1
        if self.kind == "implies":
            return self.atoms[0] in state and self.atoms[1] not in state
        if self.kind == "never":
            return self.atoms[0] in state
        raise ValueError(self.kind)


def _sub(atom: Atom, env: Mapping[str, str]) -> Atom:
    return tuple(env.get(t, t) for t in atom)


def _bindings(domain: Domain, schema: Schema) -> Iterable[dict[str, str]]:
    types = dict(schema.types)
    pools = [domain.of_type(types.get(p)) for p in schema.params]
    for combo in itertools.product(*pools):
        if len(set(combo)) != len(combo):
            continue                                            # distinct arguments
        yield dict(zip(schema.params, combo))


def ground_actions(domain: Domain) -> list[tuple[Schema, tuple[str, ...], dict[str, str]]]:
    return [(s, tuple(env[p] for p in s.params), env)
            for s in domain.schemas for env in _bindings(domain, s)]


def _applicable(schema: Schema, env: Mapping[str, str], state: State) -> tuple[bool, str]:
    for a in schema.pre_pos:
        if _sub(a, env) not in state:
            return False, f"precondition not met: {' '.join(_sub(a, env))} must hold"
    for a in schema.pre_neg:
        if _sub(a, env) in state:
            return False, f"precondition not met: {' '.join(_sub(a, env))} must NOT hold"
    return True, ""


def apply_action(schema: Schema, env: Mapping[str, str], state: State) -> State:
    ok, why = _applicable(schema, env, state)
    if not ok:
        raise ValueError(why)
    out = set(state)
    for a in schema.delete:
        out.discard(_sub(a, env))
    for a in schema.add:
        out.add(_sub(a, env))
    return frozenset(out)


@dataclass
class PlanReport:
    valid: bool
    goal_met: bool
    steps_executed: int
    failed_step: int | None = None                   # 1-based index of the first inapplicable step
    failure: str | None = None                       # precondition | unknown_action | bad_arguments | goal | invariant | mandatory
    reason: str = ""
    invariant_violations: list[str] = field(default_factory=list)
    mandatory_missing: list[str] = field(default_factory=list)
    final_state: frozenset = frozenset()
    trace: list[str] = field(default_factory=list)


def validate_plan(
    domain: Domain, init: Iterable[Atom], plan: Sequence[tuple[str, Sequence[str]]], goal: Goal,
    invariants: Sequence[Invariant] = (), mandatory: Sequence[Atom] = (), max_steps: int | None = None,
) -> PlanReport:
    """Simulate ``plan`` from ``init``. ``mandatory`` atoms must each hold in some visited state."""
    schemas = domain.by_name()
    objects = {o for o, _ in domain.objects}
    state: State = frozenset(init)
    rep = PlanReport(valid=False, goal_met=False, steps_executed=0, final_state=state)
    visited_atoms: set[Atom] = set(state)
    for inv in invariants:
        if inv.violated(state):
            rep.invariant_violations.append(f"initial state violates {inv.kind}{inv.atoms}")

    if max_steps is not None and len(plan) > max_steps:
        rep.failure, rep.reason = "budget", f"plan has {len(plan)} steps, limit is {max_steps}"
        return rep

    for i, (name, args) in enumerate(plan, start=1):
        schema = schemas.get(name)
        if schema is None:
            rep.failed_step, rep.failure, rep.reason = i, "unknown_action", f"unknown action {name!r}"
            return rep
        if len(args) != len(schema.params) or any(a not in objects for a in args):
            rep.failed_step, rep.failure = i, "bad_arguments"
            rep.reason = f"{name} takes {len(schema.params)} known objects, got {list(args)}"
            return rep
        env = dict(zip(schema.params, args))
        types = dict(schema.types)
        bad = [a for p, a in env.items() if types.get(p) and dict(domain.objects).get(a) != types[p]]
        if bad or len(set(args)) != len(args):
            rep.failed_step, rep.failure = i, "bad_arguments"
            rep.reason = f"ill-typed or repeated arguments for {name}: {list(args)}"
            return rep
        ok, why = _applicable(schema, env, state)
        if not ok:
            rep.failed_step, rep.failure, rep.reason = i, "precondition", f"step {i} {name}{tuple(args)}: {why}"
            return rep
        state = apply_action(schema, env, state)
        rep.steps_executed = i
        rep.trace.append(f"{i}. {name} {' '.join(args)}")
        visited_atoms |= set(state)
        for inv in invariants:
            if inv.violated(state):
                rep.invariant_violations.append(f"after step {i}: {inv.kind}{inv.atoms}")
    rep.final_state = state
    rep.goal_met = goal.holds(state)
    rep.mandatory_missing = [" ".join(a) for a in mandatory if a not in visited_atoms]
    if not rep.goal_met:
        rep.failure, rep.reason = "goal", "every step was executable but the goal is not satisfied in the final state"
    elif rep.invariant_violations:
        rep.failure, rep.reason = "invariant", rep.invariant_violations[0]
    elif rep.mandatory_missing:
        rep.failure, rep.reason = "mandatory", f"required intermediate state never reached: {rep.mandatory_missing[0]}"
    rep.valid = rep.goal_met and not rep.invariant_violations and not rep.mandatory_missing
    return rep


# -- solver (ground truth for reachability / optimal length) ---------------------------------------

def solve(domain: Domain, init: Iterable[Atom], goal: Goal, invariants: Sequence[Invariant] = (),
          max_states: int = 200_000) -> tuple[str, list[tuple[str, tuple[str, ...]]] | None]:
    """Breadth-first search. Returns ``("solved", plan)`` (a shortest plan), ``("unreachable", None)``
    when the reachable space was exhausted, or ``("unknown", None)`` if ``max_states`` ran out."""
    start: State = frozenset(init)
    if goal.holds(start):
        return "solved", []
    ga = ground_actions(domain)
    seen = {start}
    queue: deque[tuple[State, list]] = deque([(start, [])])
    while queue:
        state, path = queue.popleft()
        for schema, args, env in ga:
            if not _applicable(schema, env, state)[0]:
                continue
            nxt = apply_action(schema, env, state)
            if nxt in seen or any(inv.violated(nxt) for inv in invariants):
                continue
            step = path + [(schema.name, args)]
            if goal.holds(nxt):
                return "solved", step
            seen.add(nxt)
            if len(seen) > max_states:
                return "unknown", None
            queue.append((nxt, step))
    return "unreachable", None


def z3_reachable(domain: Domain, init: Iterable[Atom], goal: Goal, horizon: int) -> bool | None:
    """Independent bounded-model-check: is the goal reachable in ≤ ``horizon`` steps?

    Encodes fluents per time step with explicit frame axioms. Shares **no code** with :func:`solve`
    beyond the data model, so agreement between the two is real evidence the ground truth is right.
    """
    import z3

    ga = ground_actions(domain)
    atoms = {a for s in domain.schemas for a in (*s.pre_pos, *s.pre_neg, *s.add, *s.delete)}
    ground_atoms: set[Atom] = set(init) | {*goal.pos, *goal.neg}
    for s, _args, env in ga:
        for a in (*s.pre_pos, *s.pre_neg, *s.add, *s.delete):
            ground_atoms.add(_sub(a, env))
    order = sorted(ground_atoms)
    fl = {(a, t): z3.Bool(f"f_{'_'.join(a)}_{t}") for a in order for t in range(horizon + 1)}
    act = {(i, t): z3.Bool(f"a_{i}_{t}") for i in range(len(ga)) for t in range(horizon)}
    s = z3.Solver()
    s.set("timeout", 30_000)
    init_set = set(init)
    for a in order:
        s.add(fl[(a, 0)] if a in init_set else z3.Not(fl[(a, 0)]))
    for t in range(horizon):
        s.add(z3.PbLe([(act[(i, t)], 1) for i in range(len(ga))], 1))        # at most one action per step
        for i, (schema, _args, env) in enumerate(ga):
            for a in schema.pre_pos:
                s.add(z3.Implies(act[(i, t)], fl[(_sub(a, env), t)]))
            for a in schema.pre_neg:
                s.add(z3.Implies(act[(i, t)], z3.Not(fl[(_sub(a, env), t)])))
            for a in schema.add:
                s.add(z3.Implies(act[(i, t)], fl[(_sub(a, env), t + 1)]))
            for a in schema.delete:
                if a not in schema.add:
                    s.add(z3.Implies(act[(i, t)], z3.Not(fl[(_sub(a, env), t + 1)])))
        for a in order:                                                        # frame axiom
            changers = [act[(i, t)] for i, (sc, _x, env) in enumerate(ga)
                        if a in {_sub(x, env) for x in (*sc.add, *sc.delete)}]
            s.add(z3.Implies(z3.Not(z3.Or(changers)) if changers else z3.BoolVal(True),
                             fl[(a, t + 1)] == fl[(a, t)]))
    for a in goal.pos:
        s.add(fl[(a, horizon)])
    for a in goal.neg:
        s.add(z3.Not(fl[(a, horizon)]))
    r = s.check()
    return True if r == z3.sat else False if r == z3.unsat else None


# -- plan text -> structured plan ------------------------------------------------------------------

_STEP = re.compile(r"^\s*(?:\d+[.)]\s*|[-*]\s*)?\(?\s*([A-Za-z][\w-]*)\s*[ (,]\s*([^()]*?)\s*\)?\s*$")


def parse_plan_text(text: str, domain: Domain) -> list[tuple[str, tuple[str, ...]]]:
    """Read a plan the way a human would write it. Unparseable lines raise, so a sloppy answer cannot
    be silently shortened into a valid one. Accepts ``(unstack a b)``, ``unstack(a, b)``,
    ``1. unstack a b``. Only the lines between ``PLAN:`` and ``END`` count when present."""
    body = text
    m = re.search(r"PLAN:\s*(.*?)(?:\n\s*END\b|\Z)", text, re.S | re.I)
    if m:
        body = m.group(1)
    names = set(domain.by_name())
    plan: list[tuple[str, tuple[str, ...]]] = []
    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            continue
        mt = _STEP.match(line)
        if not mt or mt.group(1) not in names:
            raise ValueError(f"cannot read plan step {line!r}")
        args = tuple(t for t in re.split(r"[\s,]+", mt.group(2).strip()) if t)
        plan.append((mt.group(1), args))
    return plan


# -- serialisation ---------------------------------------------------------------------------------

def _atoms(items) -> tuple[Atom, ...]:
    return tuple(tuple(a) for a in items)


def domain_to_dict(domain: Domain) -> dict:
    return {
        "objects": [list(o) for o in domain.objects],
        "schemas": [{"name": s.name, "params": list(s.params), "pre_pos": [list(a) for a in s.pre_pos],
                     "pre_neg": [list(a) for a in s.pre_neg], "add": [list(a) for a in s.add],
                     "delete": [list(a) for a in s.delete], "types": [list(t) for t in s.types]}
                    for s in domain.schemas],
    }


def domain_from_dict(data: Mapping) -> Domain:
    return Domain(
        schemas=tuple(Schema(name=s["name"], params=tuple(s["params"]), pre_pos=_atoms(s.get("pre_pos", ())),
                             pre_neg=_atoms(s.get("pre_neg", ())), add=_atoms(s.get("add", ())),
                             delete=_atoms(s.get("delete", ())),
                             types=tuple(tuple(t) for t in s.get("types", ())))
                      for s in data["schemas"]),
        objects=tuple(tuple(o) for o in data["objects"]),
    )
