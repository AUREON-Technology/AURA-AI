"""Reading a project plan the analyst wrote (ADR-061/062). Standard library only.

The analyst's prompt fixes a ``## Complexity`` section whose first word is ``low``, ``medium`` or
``high`` (owner decision D-3: the most complex tasks run on the strongest model). A model does not
always follow the format exactly, so this reads leniently -- any case, a ``Complexity:`` label
instead of a heading, words after the rating -- and gives ``None`` for anything it cannot place
rather than guessing a tier.
"""

from __future__ import annotations

import re

__all__ = ["COMPLEXITY_LEVELS", "plan_complexity"]

COMPLEXITY_LEVELS = ("low", "medium", "high")

#: ``## Complexity`` (any heading level, any trailing text on the heading line) or ``Complexity:``,
#: then the first word that follows, across blank lines.
_COMPLEXITY = re.compile(
    r"(?:^\s{0,3}#{1,6}\s*complexity\b[^\n]*\n|\bcomplexity\s*:)\s*\W*(?P<word>[A-Za-z]+)",
    re.I | re.M,
)


def plan_complexity(plan_text: str) -> str | None:
    """``low`` / ``medium`` / ``high`` from a plan's complexity section, or ``None``."""
    match = _COMPLEXITY.search(plan_text or "")
    if match is None:
        return None
    word = match.group("word").lower()
    return word if word in COMPLEXITY_LEVELS else None
