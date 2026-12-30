"""The questions file: what the team writes, and what is wrong with it.

A CSV with a header, as Excel or Google Sheets saves it (UTF-8): ``id,kind,question,author``.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

COLUMNS = ("id", "kind", "question", "author")

#: What the 300 are made of. Equal shares, so no single kind decides the result.
KINDS = {
    "everyday": "advice for daily life",
    "writing": "write or fix a message, an email or a post",
    "explain": "explain an idea simply",
    "egypt": "facts about Egypt: places, papers, customs, food",
    "work": "work and study",
    "chat": "ordinary talk, jokes and feelings",
}

SHORTEST, LONGEST = 8, 600
NEAR_DUPLICATE = 0.8

_ARABIC = re.compile(r"[\u0621-\u064a]")
_LATIN = re.compile(r"[A-Za-z]")
_MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u0640]")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_LETTERS = str.maketrans("أإآىة", "ااايه")
_PERSONAL = (
    ("an email address", re.compile(r"[\w.+-]+@[\w-]+\.\w+")),
    ("a link", re.compile(r"https?://|www\.", re.I)),
    # Phone, national ID and card numbers: ten digits or more, however they are spaced.
    ("a long number, like a phone, ID or card number", re.compile(r"(?:\d[ \-.()]?){10,}")),
)


class QuestionsError(Exception):
    """The file cannot be read as questions at all."""


@dataclass(frozen=True)
class Question:
    id: str
    kind: str
    text: str
    author: str


def load(path: Path) -> list[Question]:
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise QuestionsError(f"{path.name} is not UTF-8. In Excel, save it as 'CSV UTF-8'.") from exc
    reader = csv.DictReader(text.splitlines(keepends=True))
    header = [(name or "").strip().lower() for name in reader.fieldnames or []]
    missing = [name for name in COLUMNS if name not in header]
    if missing:
        raise QuestionsError(f"{path.name} needs the columns {', '.join(COLUMNS)}; missing: {', '.join(missing)}")
    reader.fieldnames = header
    rows = [{key: (row.get(key) or "").strip() for key in COLUMNS} for row in reader]
    return [Question(r["id"], r["kind"].lower(), r["question"], r["author"]) for r in rows if any(r.values())]


def _grams(text: str) -> set[str]:
    plain = re.sub(r"\W+", " ", _MARKS.sub("", text).translate(_LETTERS).lower()).strip()
    return {plain[i:i + 3] for i in range(max(1, len(plain) - 2))}


def problems(questions: list[Question], *, count: int = 300) -> list[str]:
    """Everything to fix before a cent is spent, in words the person who wrote the questions can use."""
    found: list[str] = []
    if len(questions) != count:
        found.append(f"there are {len(questions)} questions, and the test needs {count}")
    for name, times in Counter(q.id for q in questions).items():
        if not name:
            found.append(f"{times} question(s) have no id")
        elif times > 1:
            found.append(f"the id {name} is used {times} times")
    for q in questions:
        where = f"question {q.id or '(no id)'}"
        if q.kind not in KINDS:
            found.append(f"{where}: the kind '{q.kind}' is not one of {', '.join(KINDS)}")
        if not q.author:
            found.append(f"{where}: no author")
        if not SHORTEST <= len(q.text) <= LONGEST:
            found.append(f"{where}: {len(q.text)} characters; it should be {SHORTEST} to {LONGEST}")
        if len(_ARABIC.findall(q.text)) <= len(_LATIN.findall(q.text)):
            found.append(f"{where}: not mostly in Arabic letters")
        for what, pattern in _PERSONAL:
            if pattern.search(q.text.translate(_DIGITS)):
                found.append(f"{where}: it holds {what}")
    share = count / len(KINDS)
    for kind, times in sorted(Counter(q.kind for q in questions if q.kind in KINDS).items()):
        if times > share * 1.5:
            found.append(f"{times} of the questions are '{kind}'; at most {int(share * 1.5)}, or that kind decides the result")
    absent = [kind for kind in KINDS if not any(q.kind == kind for q in questions)]
    if absent:
        found.append(f"no questions of the kind: {', '.join(absent)}")
    if len({q.author for q in questions if q.author}) < 2:
        found.append("only one author; at least two people should write, or the test is about one person's way of asking")
    grams = [_grams(q.text) for q in questions]
    for i, a in enumerate(grams):
        for j in range(i):
            b = grams[j]
            if len(a & b) >= NEAR_DUPLICATE * len(a | b):
                found.append(f"question {questions[i].id} is almost the same as question {questions[j].id}")
    return found
