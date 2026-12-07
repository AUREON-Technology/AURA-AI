"""Scoring for the domain evaluation (stdlib only; imported by evaluate.py and by the tests).

Task files are JSONL, one task per line:

    {"id": "m1", "type": "math", "lang": "en", "prompt": "...", "answer": "42"}
    {"id": "c1", "type": "code", "lang": "ar", "prompt": "...", "tests": "assert f(2) == 4"}
    {"id": "g1", "type": "exact", "lang": "en", "prompt": "...", "answer": "Paris"}   # general probe

``math``  the final answer in the reply must equal ``answer`` (numbers by value, else normalised text);
``code``  the reply's code, followed by ``tests`` (plain Python asserts), must run clean;
``exact`` the normalised ``answer`` must appear in the reply (the general-capability probe).

Code execution runs model-written code. It is isolated only as far as a child interpreter with
resource limits and a scratch directory can be: run it where that is acceptable (the kit's README
says: a throwaway GPU container, evaluating with ``--network none``). It is never run by the gateway.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping, Sequence

from aura_core.learning.domain_dataset import arabic_ratio, prose_of

__all__ = [
    "extract_final_answer",
    "answers_match",
    "extract_code",
    "run_code_tests",
    "score_task",
    "run_eval",
    "load_tasks",
    "summarise",
]

_ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")
_BOXED = re.compile(r"\\boxed\s*\{")
_MARKERS = re.compile(
    r"(?:####|final answer\s*(?:is)?|the answer is|answer\s*:|الإجابة النهائية\s*(?:هي)?|"
    r"الاجابة النهائية\s*(?:هي)?|الإجابة\s*:|الجواب\s*:|الناتج\s*:)\s*[:：]?\s*(.+)",
    re.IGNORECASE,
)
_NUMBER = re.compile(r"-?\d[\d,]*(?:\.\d+)?(?:\s*/\s*\d+)?|-?\.\d+")


def _boxed(text: str) -> str | None:
    found = None
    for m in _BOXED.finditer(text):
        depth, i = 1, m.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        if depth == 0:
            found = text[m.end():i - 1]
    return found


def extract_final_answer(reply: str) -> str:
    """The answer a reply commits to: last \\boxed{}, else an explicit marker, else the last number."""
    text = reply.translate(_ARABIC_DIGITS)
    boxed = _boxed(text)
    if boxed is not None:
        return boxed.strip()
    marked = None
    for line in text.splitlines():
        m = _MARKERS.search(line)
        if m:
            marked = m.group(1).strip()
    if marked:
        return marked.strip(" .$*`")
    numbers = _NUMBER.findall(prose_of(text) or text)
    return numbers[-1].strip() if numbers else text.strip().splitlines()[-1].strip() if text.strip() else ""


def _to_fraction(text: str) -> Fraction | None:
    t = text.translate(_ARABIC_DIGITS).strip().strip("$ ").replace("\\!", "").replace(",", "")
    t = re.sub(r"\\[dt]?frac\s*\{\s*(-?\d+)\s*\}\s*\{\s*(\d+)\s*\}", r"\1/\2", t)
    t = t.replace("\\%", "").replace("%", "").replace(" ", "")
    try:
        return Fraction(t)
    except (ValueError, ZeroDivisionError):
        return None


def _norm_text(text: str) -> str:
    t = text.translate(_ARABIC_DIGITS).lower()
    t = re.sub(r"\\(?:left|right|,|;|!|text|mathrm)\b|[\\{}$]", "", t)
    return re.sub(r"[\s.،,;:*`]+", "", t)


def answers_match(predicted: str, gold: str) -> bool:
    a, b = _to_fraction(predicted), _to_fraction(gold)
    if a is not None and b is not None:
        if a == b:
            return True
        return abs(float(a) - float(b)) <= 1e-6 * max(1.0, abs(float(b)))
    return bool(_norm_text(gold)) and _norm_text(predicted) == _norm_text(gold)


_FENCE_BLOCK = re.compile(r"```[ \t]*([\w+-]*)[ \t]*\n(.*?)```", re.DOTALL)


def extract_code(reply: str) -> str:
    """The last Python (or unlabelled) fenced block of a reply, else the reply itself."""
    blocks = [(lang.lower(), body) for lang, body in _FENCE_BLOCK.findall(reply)]
    python = [b for lang, b in blocks if lang in {"python", "py", "python3", ""}]
    if python:
        return python[-1]
    return blocks[-1][1] if blocks else reply


def _limits(cpu_seconds: int, memory_bytes: int) -> Callable[[], None]:
    def apply() -> None:  # runs in the child, POSIX only
        import resource
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        resource.setrlimit(resource.RLIMIT_AS, (memory_bytes, memory_bytes))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))
        os.setsid()
    return apply


def run_code_tests(code: str, tests: str, *, timeout_s: float = 10.0,
                   memory_bytes: int = 1 << 30) -> tuple[bool, str]:
    """Run ``code`` then ``tests`` in a child interpreter. Returns (passed, stderr tail)."""
    with tempfile.TemporaryDirectory(prefix="alexu-eval-") as scratch:
        script = Path(scratch) / "run.py"
        script.write_text(code + "\n\n" + tests + "\n", encoding="utf-8")
        kwargs: dict[str, Any] = {}
        if os.name == "posix":
            kwargs["preexec_fn"] = _limits(max(1, int(timeout_s) + 1), memory_bytes)
        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(script)], cwd=scratch, env={"PATH": "/usr/bin:/bin"},
                capture_output=True, text=True, timeout=timeout_s, stdin=subprocess.DEVNULL,
                **kwargs,
            )
        except subprocess.TimeoutExpired:
            return False, "timeout"
        return proc.returncode == 0, proc.stderr[-400:]


def score_task(task: Mapping[str, Any], reply: str, *, timeout_s: float = 10.0) -> dict[str, Any]:
    kind = task["type"]
    out: dict[str, Any] = {"id": task["id"], "type": kind, "lang": task.get("lang", "en")}
    if kind == "math":
        pred = extract_final_answer(reply)
        out.update(passed=answers_match(pred, str(task["answer"])), predicted=pred)
    elif kind == "code":
        ok, err = run_code_tests(extract_code(reply), str(task["tests"]), timeout_s=timeout_s)
        out.update(passed=ok, error="" if ok else err)
    elif kind == "exact":
        out.update(passed=_norm_text(str(task["answer"])) in _norm_text(reply))
    else:
        raise ValueError(f"unknown task type {kind!r}")
    ratio, letters = arabic_ratio(prose_of(reply))
    lang = out["lang"]
    if letters < 20:
        out["language_ok"] = None  # mostly code or maths: not judged
    elif lang == "ar":
        out["language_ok"] = ratio >= 0.5
    else:
        out["language_ok"] = ratio <= 0.05
    return out


def load_tasks(path: str | Path) -> list[dict[str, Any]]:
    tasks = [json.loads(l) for l in Path(path).read_text(encoding="utf-8").splitlines() if l.strip()]
    seen: set[str] = set()
    for t in tasks:
        if t.get("type") not in {"math", "code", "exact"} or not t.get("id") or not t.get("prompt"):
            raise ValueError(f"bad task: {t!r}")
        if t["type"] == "code" and not t.get("tests"):
            raise ValueError(f"code task {t['id']} has no tests")
        if t["type"] in {"math", "exact"} and "answer" not in t:
            raise ValueError(f"task {t['id']} has no answer")
        if t["id"] in seen:
            raise ValueError(f"duplicate task id {t['id']}")
        seen.add(t["id"])
    return tasks


def summarise(results: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    results = list(results)

    def rate(rows: Sequence[Mapping[str, Any]], key: str = "passed") -> float | None:
        judged = [r for r in rows if r.get(key) is not None]
        return round(sum(1 for r in judged if r[key]) / len(judged), 4) if judged else None

    by_type = {t: [r for r in results if r["type"] == t] for t in ("math", "code", "exact")}
    return {
        "n": len(results),
        "math_exact_match": rate(by_type["math"]),
        "code_pass_at_1": rate(by_type["code"]),
        "general_probe": rate(by_type["exact"]),
        "language_fidelity": rate(results, "language_ok"),
        "counts": {t: len(v) for t, v in by_type.items()},
    }


def run_eval(tasks: Sequence[Mapping[str, Any]], generate: Callable[[str], str], *,
             timeout_s: float = 10.0) -> dict[str, Any]:
    """Generate a reply for every task and score it. ``generate`` maps a prompt to a reply."""
    results = [score_task(t, generate(str(t["prompt"])), timeout_s=timeout_s) for t in tasks]
    return {"summary": summarise(results), "results": results}
