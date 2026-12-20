"""Verbatim anchors: what a conversation summary must never lose, kept outside the model's prose.

A session summary is a model's rewrite of older turns, folded into the previous summary each time
the window overflows. That is lossy twice over: a model drops figures it judges unimportant, and a
summary of a summary drops them again. In a live chat the gold price from message one was gone by
message fifteen, and the model computed a gram price from an invented "example" ounce price instead.

So the session keeps a short block of *deterministic* anchors beside the prose, built from the
messages themselves with no model involved, and re-built, never re-summarised:

* the first thing the person said in the session (pinned, so it cannot be pushed out), and
* the most recent sentences that carry a figure, a date, a link or a cited source -- with a figure
  that has a unit or a source outliving a bare number, so chatter cannot push a retrieved price out.

The block rides inside the summary string (after :data:`ANCHOR_HEADER`), so no stored shape changes
and a summary written before this existed still loads: it simply has no anchors yet. Everything
here is pure and synchronous.
"""

from __future__ import annotations

import re
from typing import Sequence

from ..domain.messages import Message, Role

__all__ = [
    "ANCHOR_HEADER",
    "FALLBACK_SUMMARY_MARKER",
    "MAX_ANCHORS",
    "merge_anchors",
    "render_summary",
    "split_anchors",
]

ANCHOR_HEADER = "[Verbatim anchors from earlier turns]"
#: Leads every summary that is raw transcript rather than a model's summary (KAN-101), including a
#: rendered one: the anchors go *after* it, so a reader that checks the first line still sees it.
FALLBACK_SUMMARY_MARKER = "[unsummarised transcript excerpt]"
#: Anchors kept in total, the pinned first message included. Bounded so the block stays a few
#: dozen tokens a turn; older figures fall out first, never the first message.
MAX_ANCHORS = 14
_FIRST_CHARS = 240
_ANCHOR_CHARS = 130
#: How much of the sentence around a figure is kept on each side: enough to say what the number
#: is ("الذهب سبوت 3,685.10 دولار للأونصة"), not the whole sentence -- a prompt cut to a tight token
#: cap should hold more facts, not longer ones.
_AROUND = 36
_FIRST_TAG = "first message"

# A figure worth keeping: a number with at least two digits (so "21", "54.10", "3,685.10", "٢١",
# a year, a date part), a link, or a source marker the answer cited.
_FIGURE = re.compile(r"\d[\d.,٬٫]*\d|https?://\S+|【[^】]{1,80}】", re.UNICODE)
# What makes an anchor worth outliving chatter: a cited source or link, or a number with a unit or
# currency next to it ("3,685.10 دولار", "$54", "12%"). A bare number ("question 12") is kept while
# there is room, but is the first to go.
_STRONG = re.compile(
    r"https?://|【|\d[\d.,٬٫]*\s*(?:usd|egp|sar|aed|eur|gbp|[$€£%]|دولار|جنيه|ريال|درهم|يورو|"
    r"جرام|غرام|كيلو|مليون|مليار|million|billion|kg|km)|(?:usd|egp|[$€£])\s*\d",
    re.IGNORECASE | re.UNICODE,
)
_SENTENCES = re.compile(r"(?<=[.!?؟۔])\s+|\n+")
_MARKUP = re.compile(r"[*_`#>|]+")


def _around_figures(sentence: str) -> str:
    """The parts of ``sentence`` within :data:`_AROUND` characters of a figure, overlaps merged."""
    spans: list[list[int]] = []
    for match in _FIGURE.finditer(sentence):
        start, end = max(match.start() - _AROUND, 0), min(match.end() + _AROUND, len(sentence))
        if spans and start <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([start, end])
    return " … ".join(sentence[a:b].strip() for a, b in spans)


def _clip(text: str, limit: int) -> str:
    flat = " ".join(_MARKUP.sub(" ", text).split())
    return flat if len(flat) <= limit else flat[: limit - 1].rstrip() + "…"


def split_anchors(summary: str) -> tuple[str, list[str]]:
    """``(prose, anchor lines)`` of a rendered summary; no block means no anchors."""
    if not summary:
        return "", []
    lead = ""
    text = summary
    if text.startswith(FALLBACK_SUMMARY_MARKER):
        lead, text = FALLBACK_SUMMARY_MARKER, text[len(FALLBACK_SUMMARY_MARKER):].lstrip("\n")
    if not text.startswith(ANCHOR_HEADER):
        return summary, []
    block, _, prose = text[len(ANCHOR_HEADER):].partition("\n\n")
    lines = [ln[2:].strip() for ln in block.splitlines() if ln.startswith("- ") and ln[2:].strip()]
    prose = prose.strip()
    return (f"{lead}\n{prose}" if lead else prose), lines


def _is_strong(anchor: str) -> bool:
    return bool(_STRONG.search(anchor))


def render_summary(prose: str, anchors: Sequence[str]) -> str:
    """What the prompt reads: the anchors, then the model's prose.

    Anchors lead because a prompt cut to a tight token cap loses the *end* of the summary first,
    and a verbatim figure is worth more per token than the gist. Within the block: the pinned
    first message, then cited or unit-bearing figures newest first, then bare numbers newest first
    -- so the cut takes the least valuable lines first. Storage order (oldest first) is untouched.
    """
    if not anchors:
        return prose
    pinned = [a for a in anchors if a.startswith(f"{_FIRST_TAG}:")]
    rest = [a for a in anchors if not a.startswith(f"{_FIRST_TAG}:")][::-1]
    ordered = [*pinned, *(a for a in rest if _is_strong(a)), *(a for a in rest if not _is_strong(a))]
    block = "\n".join(f"- {a}" for a in ordered)
    lead = ""
    if prose.startswith(FALLBACK_SUMMARY_MARKER):
        lead, prose = f"{FALLBACK_SUMMARY_MARKER}\n", prose[len(FALLBACK_SUMMARY_MARKER):].lstrip("\n")
    body = f"{ANCHOR_HEADER}\n{block}"
    return f"{lead}{body}\n\n{prose.strip()}" if prose.strip() else f"{lead}{body}"


def _role(message: Message) -> str:
    return "assistant" if message.role is Role.ASSISTANT else "user"


def merge_anchors(
    previous: Sequence[str], folded: Sequence[Message], *, first_session: bool
) -> list[str]:
    """``previous`` anchors plus those in the messages being folded now, capped at :data:`MAX_ANCHORS`.

    ``first_session`` is true when nothing has been folded yet, so the first user message in
    ``folded`` is the session's first and is pinned. Once pinned it stays first in the list and is
    never dropped for age. Duplicates (the same sentence said twice) keep their newest position.
    """
    pinned = [a for a in previous if a.startswith(f"{_FIRST_TAG}:")]
    rest = [a for a in previous if not a.startswith(f"{_FIRST_TAG}:")]

    if first_session and not pinned:
        first = next((m for m in folded if m.role is Role.USER and m.content.strip()), None)
        if first is not None:
            pinned = [f"{_FIRST_TAG}: {_clip(first.content, _FIRST_CHARS)}"]

    for message in folded:
        if message.role is Role.SYSTEM:
            continue
        for sentence in _SENTENCES.split(message.content or ""):
            if not _FIGURE.search(sentence):
                continue
            anchor = f"{_role(message)}: {_clip(_around_figures(sentence), _ANCHOR_CHARS)}"
            if anchor in rest:
                rest.remove(anchor)
            rest.append(anchor)

    room = max(MAX_ANCHORS - len(pinned), 0)
    while len(rest) > room:
        # Oldest first, but a weak anchor (a bare number) before any strong one (a cited figure).
        del rest[next((i for i, a in enumerate(rest) if not _STRONG.search(a)), 0)]
    return [*pinned, *rest]
