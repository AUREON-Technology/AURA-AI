"""Whether an answer's words come from a passage: a cheap, script-aware word overlap.

The groundedness guard asks it of a whole answer and all of its passages; the source cards
(``domain/answer_sources.py``) ask it of one passage at a time, to tell a source the answer used
from one it was only given. Stdlib only.
"""

from __future__ import annotations

import re

from .arabic import ARABIC_STOPWORDS, fold, is_arabic_token, light_stem

__all__ = ["content_words", "split_sentences", "supports"]

_STOPWORDS = frozenset(
    """the a an and or but of to in on at by for with from as is are was were be been being
    it its this that these those there here he she they them his her their we you your i me my our us
    not no yes do does did done have has had can could should would will shall may might must if then
    so than too very just also about into over more most some any each other such only own same when
    where what who which how why all""".split()
)
_WORD = re.compile(r"[a-z0-9']+|[\u0621-\u064A]+")
_SENTENCE = re.compile(r"(?<=[.!?\u061F\u06D4])\s+|\n+")


def content_words(text: str) -> set[str]:
    """The words that carry meaning, Arabic folded and light-stemmed so "الطلاب" meets "طلاب"."""
    words: set[str] = set()
    for word in _WORD.findall(fold(text.lower())):
        if len(word) <= 2:
            continue
        if is_arabic_token(word):
            if word in ARABIC_STOPWORDS:
                continue
            word = light_stem(word)
        elif word in _STOPWORDS:
            continue
        words.add(word)
    return words


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE.split(text or "") if s.strip()]


def supports(
    answer: str, passage: str, *, min_support: float = 0.4, min_words: int = 4, min_shared: int = 3,
) -> bool | None:
    """Whether some sentence of ``answer`` draws on ``passage``.

    True when at least ``min_support`` of one sentence's content words, and at least ``min_shared``
    of them, are in the passage. ``None`` when that cannot be told: the passage has no words, or
    the answer is written in a script the passage does not use (an Arabic answer from an English
    document shares no words with it however faithful it is).
    """
    source = content_words(passage)
    if not source:
        return None
    scripts = {is_arabic_token(w) for w in source}
    judged = False
    for sentence in split_sentences(answer):
        words = {w for w in content_words(sentence) if is_arabic_token(w) in scripts}
        if len(words) < min_words:
            # Too short to be evidence against the passage, but a short exact answer still counts
            # for it ("30 working days").
            if len(words) >= 2 and words <= source:
                return True
            continue
        judged = True
        shared = len(words & source)
        if shared >= min_shared and shared / len(words) >= min_support:
            return True
    if judged:
        return False
    # Nothing long enough to judge. In a shared script that is a short answer that used nothing;
    # with no word in a shared script there is nothing to compare.
    return False if any(is_arabic_token(w) in scripts for w in content_words(answer)) else None
