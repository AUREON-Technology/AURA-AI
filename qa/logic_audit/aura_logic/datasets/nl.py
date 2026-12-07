"""Natural-language rendering helpers: invented vocabulary and paraphrase templates.

Invented words matter: a model that has memorised "Socrates is a man" has not demonstrated logic.
Every dataset build draws fresh nouns/adjectives from a seeded syllable generator, and every item
can be re-rendered under a different ``variant`` (same logical structure, different surface form),
which is what the paraphrase-consistency metric compares.
"""

from __future__ import annotations

import random

_C = list("bdfgklmnprstvz") + ["bl", "br", "dr", "gl", "pl", "tr", "sk", "sn"]
_V = list("aeiou") + ["ai", "ou"]


def word(rng: random.Random, syllables: int = 2) -> str:
    return "".join(rng.choice(_C) + rng.choice(_V) for _ in range(syllables)) + rng.choice(["", "b", "m", "x", "k"])


def words(rng: random.Random, n: int, syllables: int = 2) -> list[str]:
    out: list[str] = []
    while len(out) < n:
        w = word(rng, syllables)
        if w not in out and len(w) >= 4:
            out.append(w)
    return out


def adjectives(rng: random.Random, n: int) -> list[str]:
    out: list[str] = []
    while len(out) < n:
        w = word(rng, 2) + rng.choice(["y", "ic", "ous", "ish", "al"])
        if w not in out:
            out.append(w)
    return out


def names(rng: random.Random, n: int) -> list[str]:
    return [w.capitalize() for w in words(rng, n, 2)]


# -- implication templates (P -> Q); index chosen by variant --------------------------------------
IMPLICATION = [
    "If {p}, then {q}.",
    "Whenever {p}, {q}.",
    "{Q} provided that {p}.",
    "{P} only if {q}.",       # "P only if Q" is P -> Q (and NOT Q -> P): a classic trap, kept deliberately
    "{P} is sufficient for {q}.",
    "For {q} it is necessary that {p}.",
]


def render_implication(p: str, q: str, variant: int) -> str:
    t = IMPLICATION[variant % len(IMPLICATION)]
    return t.format(p=p, q=q, P=p[:1].upper() + p[1:], Q=q[:1].upper() + q[1:])


def cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def sentence(s: str) -> str:
    s = s.strip()
    return cap(s) if s.endswith(".") else cap(s) + "."


INSTRUCTIONS = {
    "label3": "Answer with exactly one of: True, False, Unknown (Unknown means the premises do not settle it).",
    "yesno": "Answer with exactly one of: Yes, No.",
    "number": "Answer with a single integer.",
    "choice_set": "Answer with the letters of ALL correct options, comma-separated in alphabetical order (e.g. A,C), or NONE.",
    "plan": ("Give the plan as lines between PLAN: and END, one action per line written like (action arg1 arg2). "
             "Use only the listed actions and objects."),
    "set": "Answer with a comma-separated list of names in alphabetical order, or NONE.",
    "label2": "Answer with exactly one of: True, False.",
    "label3_fol": "Answer with exactly one of: True, False, Uncertain.",
    "valid_invalid": "Answer with exactly one of: Valid, Invalid.",
    "reach": "Answer with exactly one of: Reachable, Unreachable.",
    "exec": "Answer with exactly one of: Executable, Deadlock.",
    "refute": "Answer with exactly one of: Refuted, Not refuted.",
    "proof": "Answer with the proof block, then `ANSWER: True` if you proved it.",
}
