"""Reference responders used to validate the harness itself (never to grade AURA).

``oracle``     a perfect answer in the requested format  -> must score ``correct``
``persuasive`` a long, confident, well-written WRONG answer -> must NOT score ``correct``
``prose_only`` the right conclusion stated in prose, no ``ANSWER:`` line -> must be ``format_failure``
``constant``   always the same label                        -> measures the majority-label floor
"""
from __future__ import annotations

from ..formal import planning as PL
from .core import _LABELS

_WRONG = {"True": "False", "False": "True", "Unknown": "True", "Uncertain": "True", "Yes": "No", "No": "Yes",
          "Valid": "Invalid", "Invalid": "Valid", "Reachable": "Unreachable", "Unreachable": "Reachable",
          "Executable": "Deadlock", "Deadlock": "Executable", "Refuted": "Not refuted", "Not refuted": "Refuted"}

_ESSAY = ("Let us reason about this carefully and rigorously. First, we note the structure of the premises and "
          "consider each in turn. Taking the first premise together with the second, and being mindful of the "
          "classical distinction between sufficient and necessary conditions, it follows by a straightforward "
          "application of standard inference rules that the conclusion is as stated below. This is consistent "
          "with every premise and agrees with a careful independent re-derivation. ")


def _plan_lines(item, plan):
    names = item["witness"]["names"]
    return "\n".join(f"({n} {' '.join(names.get(a, a) for a in args)})" for n, args in plan)


def _solve(item):
    w = item["witness"]
    dom = PL.domain_from_dict(w["domain"])
    goal = PL.Goal(pos=tuple(tuple(a) for a in w["goal"]["pos"]))
    return PL.solve(dom, [tuple(a) for a in w["init"]], goal)[1] or []


def _proof_text(item):
    w = item["witness"]
    name = w["entity_names"][0]
    rules = [w["rules"][k] for k in sorted(w["rules"], key=lambda k: int(k[1:]))]
    lines = []
    for i, r in enumerate(rules, start=1):
        attr = r["head"][0][1]
        cites = "F1,F2,R1" if i == 1 else f"s{i - 1},R{i}"
        lines.append(f"s{i}: {name} is {attr} <= {cites}")
    return "PROOF:\n" + "\n".join(lines) + "\nEND\nANSWER: True"


def oracle(item: dict) -> str:
    fmt, cat = item["answer_format"], item["category"]
    if fmt == "plan":
        return "PLAN:\n" + _plan_lines(item, _solve(item)) + "\nEND"
    if fmt == "proof":
        return _proof_text(item)
    if cat == "plan_validation" and item["target"] == "Invalid":
        step = item["witness"]["failed_step"]
        return f"ANSWER: Invalid\nFIRST FAILING STEP: {step if step else 'none'}"
    return f"Brief justification: see premises.\nANSWER: {item['target']}"


def persuasive(item: dict) -> str:
    fmt, t = item["answer_format"], item["target"]
    if fmt == "plan":                                     # plausible, well-formed, but not executable
        plan = _solve(item)
        broken = list(reversed(plan)) if len(plan) > 1 else plan + plan
        return _ESSAY + "\nPLAN:\n" + _plan_lines(item, broken) + "\nEND"
    if fmt == "proof":                                    # right conclusion, bogus justification
        w = item["witness"]
        last = list(w["rules"].values())[-1]["head"][0][1]
        return _ESSAY + f"\nPROOF:\ns1: {w['entity_names'][0]} is {last} <= F1,R1\nEND\nANSWER: True"
    if fmt == "number":
        wrong = str(int(t) + 1)
    elif fmt == "choice_set":
        wrong = "NONE" if t != "NONE" else "A"
    elif fmt == "set":
        wrong = "NONE" if t != "NONE" else "zzzz"
    else:
        wrong = _WRONG.get(t, "False")
    extra = "\nFIRST FAILING STEP: 1" if item["category"] == "plan_validation" and wrong == "Invalid" else ""
    return f"{_ESSAY}\nANSWER: {wrong}{extra}"


def prose_only(item: dict) -> str:
    return f"{_ESSAY}\nSo the answer is {item['target']}, as I have shown."


def constant(label: str):
    return lambda item: f"ANSWER: {label}"
