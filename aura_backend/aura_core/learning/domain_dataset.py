"""Checks and splits for a domain fine-tuning dataset (stdlib only).

The owner prepares a ChatML JSONL (one ``{"messages": [...]}`` object per line). This module never
edits those rows. It reports what is wrong with them, and it splits them deterministically into
train / validation / test so the three sets share no problem, no near-duplicate and no group.

What it checks, per line:

* the row is a ChatML conversation: optional ``system``, then alternating ``user``/``assistant``,
  ending in a non-empty ``assistant`` turn;
* code fences are balanced and ``$$``, ``\\(...\\)`` and ``\\[...\\]`` maths are balanced;
* language: with ``language="ar"`` the prose (everything outside code and maths) of the assistant
  turn should be mostly Arabic, and code should not itself be translated; with ``language="en"``
  the prose should contain almost no Arabic;
* exact and near duplicates across the file.

Rows are judged on prose only: fenced code, inline code and maths are removed before the script is
measured, so an Arabic explanation around English code (the intended shape) passes, and a fully
English answer in the Arabic file does not.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

__all__ = [
    "Issue",
    "ValidationReport",
    "validate_jsonl",
    "split_jsonl",
    "prose_of",
    "arabic_ratio",
]

_FENCE = re.compile(r"```.*?```", re.DOTALL)
_INLINE_CODE = re.compile(r"`[^`\n]+`")
_DISPLAY_MATH = re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]", re.DOTALL)
_INLINE_MATH = re.compile(r"\\\(.*?\\\)|(?<![\\$\w])\$[^$\n]+\$(?!\w)")
_ARABIC = re.compile(r"[؀-ۿݐ-ݿࢠ-ࣿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"\w+", re.UNICODE)
_ROLES = {"system", "user", "assistant"}

#: Below this many letters of prose a turn is "mostly code or maths" and its language is not judged.
_MIN_PROSE_LETTERS = 20


@dataclass(frozen=True, slots=True)
class Issue:
    line: int
    severity: str  # "error" | "warning"
    code: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"line": self.line, "severity": self.severity, "code": self.code,
                "message": self.message}


@dataclass(slots=True)
class ValidationReport:
    language: str
    rows: int = 0
    valid_rows: int = 0
    issues: list[Issue] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def ok(self) -> bool:
        return self.rows > 0 and not self.errors

    def as_dict(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for i in self.issues:
            counts[i.code] = counts.get(i.code, 0) + 1
        return {"language": self.language, "rows": self.rows, "valid_rows": self.valid_rows,
                "ok": self.ok, "issue_counts": counts, "stats": self.stats,
                "issues": [i.as_dict() for i in self.issues]}


def prose_of(text: str) -> str:
    """``text`` with fenced code, inline code and maths removed."""
    for pattern in (_FENCE, _DISPLAY_MATH, _INLINE_MATH, _INLINE_CODE):
        text = pattern.sub(" ", text)
    return text


def arabic_ratio(text: str) -> tuple[float, int]:
    """(share of Arabic among Arabic+Latin letters, number of such letters)."""
    arabic = len(_ARABIC.findall(text))
    latin = len(_LATIN.findall(text))
    total = arabic + latin
    return (arabic / total if total else 0.0), total


def _messages(row: Any) -> list[dict[str, str]] | None:
    if not isinstance(row, dict) or not isinstance(row.get("messages"), list):
        return None
    out = []
    for m in row["messages"]:
        if not isinstance(m, dict) or not isinstance(m.get("content"), str):
            return None
        out.append({"role": str(m.get("role", "")), "content": m["content"]})
    return out


def _structure_problem(msgs: Sequence[Mapping[str, str]]) -> str | None:
    if any(m["role"] not in _ROLES for m in msgs):
        return "a message has a role other than system/user/assistant"
    body = list(msgs[1:] if msgs and msgs[0]["role"] == "system" else msgs)
    if len(body) < 2:
        return "needs at least one user turn and one assistant turn"
    for index, m in enumerate(body):
        if m["role"] != ("user" if index % 2 == 0 else "assistant"):
            return "turns must alternate user, assistant after an optional system message"
    if body[-1]["role"] != "assistant" or not body[-1]["content"].strip():
        return "the last turn must be a non-empty assistant message"
    return None


def _balance_problems(text: str) -> list[str]:
    problems = []
    if text.count("```") % 2:
        problems.append("unbalanced ``` code fence")
    stripped = _FENCE.sub(" ", text)
    if stripped.count("$$") % 2:
        problems.append("unbalanced $$ maths delimiter")
    if stripped.count("\\(") != stripped.count("\\)"):
        problems.append("unbalanced \\( \\) maths delimiter")
    if stripped.count("\\[") != stripped.count("\\]"):
        problems.append("unbalanced \\[ \\] maths delimiter")
    return problems


def _norm(text: str) -> str:
    return " ".join(_WORD.findall(text.lower()))


def _shingles(norm: str, k: int = 3) -> set[int]:
    words = norm.split()
    if len(words) <= k:
        return {int.from_bytes(hashlib.blake2b(norm.encode(), digest_size=8).digest(), "big")}
    return {
        int.from_bytes(hashlib.blake2b(" ".join(words[i:i + k]).encode(), digest_size=8).digest(),
                       "big")
        for i in range(len(words) - k + 1)
    }


def _user_text(msgs: Sequence[Mapping[str, str]]) -> str:
    return "\n".join(m["content"] for m in msgs if m["role"] == "user")


def _near_duplicates(norms: Sequence[str], threshold: float) -> dict[int, int]:
    """Map each later row to the earlier row it nearly repeats (word 3-shingle Jaccard)."""
    sets = [_shingles(n) if n else set() for n in norms]
    index: dict[int, list[int]] = {}
    found: dict[int, int] = {}
    for i, sh in enumerate(sets):
        if not sh:
            continue
        sketch = sorted(sh)[:8]
        candidates = {j for h in sketch for j in index.get(h, ())}
        for j in sorted(candidates):
            union = len(sh | sets[j])
            if union and len(sh & sets[j]) / union >= threshold:
                found[i] = j
                break
        for h in sketch:
            index.setdefault(h, []).append(i)
    return found


def _parse(lines: Iterable[str]) -> list[tuple[int, Any]]:
    out = []
    for number, line in enumerate(lines, start=1):
        if line.strip():
            try:
                out.append((number, json.loads(line)))
            except json.JSONDecodeError:
                out.append((number, ValueError("not valid JSON")))
    return out


def validate_jsonl(
    text: str,
    *,
    language: str,
    max_chars: int = 24000,
    near_duplicate_threshold: float = 0.9,
    min_arabic_ratio: float = 0.5,
    max_arabic_ratio_in_english: float = 0.05,
) -> ValidationReport:
    """Check a ChatML JSONL file. ``language`` is ``"ar"`` or ``"en"``."""
    if language not in {"ar", "en"}:
        raise ValueError("language must be 'ar' or 'en'")
    report = ValidationReport(language=language)
    parsed = _parse(text.splitlines())
    report.rows = len(parsed)
    norms: list[str] = []
    numbers: list[int] = []
    bad: set[int] = set()
    seen_users: dict[str, int] = {}
    total_chars = 0
    for number, row in parsed:
        def add(severity: str, code: str, message: str) -> None:
            report.issues.append(Issue(number, severity, code, message))
            if severity == "error":
                bad.add(number)

        if isinstance(row, ValueError):
            add("error", "not_json", "line is not valid JSON")
            continue
        msgs = _messages(row)
        if msgs is None:
            add("error", "not_chatml", 'row must be {"messages": [{"role", "content"}, ...]}')
            continue
        problem = _structure_problem(msgs)
        if problem:
            add("error", "structure", problem)
            continue
        size = sum(len(m["content"]) for m in msgs)
        total_chars += size
        if size > max_chars:
            add("warning", "too_long", f"{size} characters; it may be truncated at training")
        for m in msgs:
            for p in _balance_problems(m["content"]):
                add("error", "unbalanced", f"{m['role']}: {p}")
        answer = msgs[-1]["content"]
        ratio, letters = arabic_ratio(prose_of(answer))
        if letters >= _MIN_PROSE_LETTERS:
            if language == "ar" and ratio < min_arabic_ratio:
                add("error", "language", f"assistant prose is {ratio:.0%} Arabic; expected "
                    f">= {min_arabic_ratio:.0%} in the Arabic set")
            if language == "en" and ratio > max_arabic_ratio_in_english:
                add("error", "language", f"assistant prose is {ratio:.0%} Arabic in the "
                    "English set")
        if language == "ar":
            for block in _FENCE.findall(answer):
                code_ratio, code_letters = arabic_ratio(block)
                if code_letters >= _MIN_PROSE_LETTERS and code_ratio > 0.5:
                    add("warning", "code_translated",
                        "a code block is mostly Arabic letters; code and identifiers should "
                        "stay English")
        norms.append(_norm(_user_text(msgs) + " \n " + answer))
        numbers.append(number)
        user_norm = _norm(_user_text(msgs))
        if user_norm and user_norm in seen_users:
            add("warning", "repeated_question", f"same question as line {seen_users[user_norm]}")
        elif user_norm:
            seen_users[user_norm] = number
    exact: dict[str, int] = {}
    for n, norm in zip(numbers, norms):
        if norm in exact:
            report.issues.append(Issue(n, "error", "duplicate", f"identical to line {exact[norm]}"))
            bad.add(n)
        else:
            exact[norm] = n
    for i, j in _near_duplicates(norms, near_duplicate_threshold).items():
        if norms[i] != norms[j]:
            report.issues.append(Issue(numbers[i], "warning", "near_duplicate",
                                       f"nearly identical to line {numbers[j]}"))
    report.valid_rows = report.rows - len(bad)
    report.stats = {"total_characters": total_chars,
                    "mean_characters": round(total_chars / max(1, len(numbers)), 1)}
    return report


def _group_key(row: Mapping[str, Any], msgs: Sequence[Mapping[str, str]]) -> str:
    for key in ("group", "problem_id", "id"):
        value = row.get(key)
        if value not in (None, ""):
            return f"{key}:{value}"
    meta = row.get("metadata")
    if isinstance(meta, dict) and meta.get("group") not in (None, ""):
        return f"group:{meta['group']}"
    return "q:" + _norm(_user_text(msgs))


def split_jsonl(
    text: str,
    *,
    seed: int = 0,
    validation: float = 0.05,
    test: float = 0.05,
    near_duplicate_threshold: float = 0.9,
) -> dict[str, list[str]]:
    """Deterministic train/validation/test split by *group*.

    A group is the row's ``group`` / ``problem_id`` / ``id`` field (or ``metadata.group``), else its
    normalised question. Rows that are near-duplicates of each other are merged into one group.
    Returns the original JSONL lines (byte for byte) per split; a split with a zero fraction is
    empty. Whole groups move together, so the realised fractions are approximate.
    """
    if not (0.0 <= validation < 1.0 and 0.0 <= test < 1.0 and validation + test < 1.0):
        raise ValueError("validation and test fractions must be >= 0 and sum to < 1")
    entries: list[tuple[str, str, str]] = []  # (line, group key, normalised text)
    for line in text.splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        msgs = _messages(row)
        if msgs is None:
            raise ValueError("every row must be ChatML; run validate_jsonl first")
        entries.append((line, _group_key(row, msgs), _norm(_user_text(msgs))))

    parent = list(range(len(entries)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    first_of: dict[str, int] = {}
    for i, (_l, key, _n) in enumerate(entries):
        if key in first_of:
            parent[find(i)] = find(first_of[key])
        else:
            first_of[key] = i
    for i, j in _near_duplicates([e[2] for e in entries], near_duplicate_threshold).items():
        parent[find(i)] = find(j)

    groups: dict[int, list[int]] = {}
    for i in range(len(entries)):
        groups.setdefault(find(i), []).append(i)
    ordered = sorted(
        groups.values(),
        key=lambda idx: hashlib.sha256(f"{seed}:{entries[idx[0]][1]}".encode()).digest(),
    )
    n = len(entries)
    want_val, want_test = round(n * validation), round(n * test)
    out: dict[str, list[str]] = {"train": [], "validation": [], "test": []}
    taken_test = taken_val = 0
    for idx in ordered:
        if taken_test < want_test:
            name = "test"
            taken_test += len(idx)
        elif taken_val < want_val:
            name = "validation"
            taken_val += len(idx)
        else:
            name = "train"
        out[name].extend(entries[i][0] for i in sorted(idx))
    return out
