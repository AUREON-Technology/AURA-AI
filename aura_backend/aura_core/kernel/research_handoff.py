"""When a tool came back without the information, hand the question to research (once).

The pre-answer assessment (``planning/evidence.py``) judges the evidence a turn *starts* with. A tool
the planner then runs can still come back with nothing: a knowledge search that finds no document,
a lookup that answers "not found". Left alone the model is told "that step produced no output" and
says it does not know. Only the Research Agent searches the open web, and an empty tool result is
exactly when the question may be a public one that it can answer, so the kernel hands the question to
it -- one research pass per turn, shared with the assessment, never after a write, and never for a
question the assessment judged to be about the person's own data.

This module is the deterministic half: what counts as "the tool had nothing". Pure, stdlib only.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Mapping, Sequence

from ..domain.planning import StepKind, StepStatus
from ..domain.text import fold_arabic

__all__ = ["lacking_steps", "result_is_empty"]

#: Result keys that hold the rows of an answer; all empty means "found nothing".
_ROW_KEYS = ("results", "items", "matches", "rows", "records", "chunks", "hits", "documents", "entries")
_NO_INFO = re.compile(
    r"\b(?:no\s+(?:results?|matches|data|records?|information|documents?)(?:\s+found)?|"
    r"not\s+found|nothing\s+found|0\s+results?)\b|لا\s+توجد\s+نتائج|لا\s+يوجد|لم\s+(?:يتم|اجد|نجد)|غير\s+موجود",
    re.IGNORECASE,
)
_WEB_TOOLS = frozenset({"web_search", "fetch_url", "research_topic"})
#: Failures that mean "there is nothing there" rather than "the tool broke".
_NOT_THERE = frozenset({"not_found"})
_MAX_PLAIN_CHARS = 200


def result_is_empty(text: str | None) -> bool:
    """Whether a tool's result says it found nothing: empty, an empty list or rows object, a zero
    count, or a short plain "no results / not found" sentence."""
    body = (text or "").strip()
    if not body:
        return True
    try:
        value = json.loads(body)
    except ValueError:
        return len(body) <= _MAX_PLAIN_CHARS and bool(_NO_INFO.search(fold_arabic(body)) or _NO_INFO.search(body))
    if isinstance(value, list):
        return not value
    if isinstance(value, Mapping):
        if value.get("count") == 0 or value.get("total") == 0:
            return True
        rows = [value[k] for k in _ROW_KEYS if isinstance(value.get(k), list)]
        return bool(rows) and all(not r for r in rows)
    return False


def lacking_steps(outcome: Any, is_side_effecting: Callable[[str], bool]) -> list[str]:
    """Descriptions of the read-only, non-web tool steps that ended with nothing to show.

    A step that wrote something is never listed (a write that returned "nothing" is not missing
    information), and neither is a web step: research does not recurse.
    """
    plan = getattr(outcome, "plan", None)
    results: Mapping[str, str] = getattr(outcome, "results", None) or {}
    if plan is None:
        return []
    found: list[str] = []
    for step in plan.steps:
        tool = step.tool
        if step.kind is not StepKind.TOOL or not tool or tool in _WEB_TOOLS or is_side_effecting(tool):
            continue
        empty = step.status is StepStatus.SUCCEEDED and result_is_empty(results.get(step.id.value))
        absent = step.status is StepStatus.FAILED and (step.error_kind or "") in _NOT_THERE
        if empty or absent:
            found.append(f"{tool}: {' '.join(str(step.description).split())[:120]}")
    return found
