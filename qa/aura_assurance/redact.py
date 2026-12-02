"""Redaction of secrets and personal data from evidence.

Applied to every piece of text before it reaches a report or an artifact on disk. It is a
backstop: suites use synthetic users and runtime-generated secrets, so there should be nothing
real to find.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "[REDACTED:private-key]"),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]{0,}"), "[REDACTED:jwt]"),
    (re.compile(r"(?i)\b(bearer|token)\s+[A-Za-z0-9._~+/=-]{16,}"), r"\1 [REDACTED]"),
    (re.compile(r"\b(sk-[A-Za-z0-9_-]{16,}|gsk_[A-Za-z0-9]{16,}|hf_[A-Za-z0-9]{16,}|gh[pousr]_[A-Za-z0-9]{16,}"
                r"|AIza[A-Za-z0-9_-]{30,}|AKIA[A-Z0-9]{16})\b"), "[REDACTED:key]"),
    (re.compile(r"(?i)\b([a-z][a-z0-9+.-]*://)([^/\s:@'\"]+):([^/\s@'\"]+)@"), r"\1\2:[REDACTED]@"),
    # NAME=value / "name": "value" for anything that names itself a secret.
    (re.compile(r"""(?ix)
        \b([A-Z0-9_]*(?:password|passwd|secret|api[_-]?key|access[_-]?token|refresh[_-]?token|
            authorization|private[_-]?key|encryption[_-]?keys?)[A-Z0-9_]*)
        (["']?\s*[:=]\s*["']?)
        (?!\[REDACTED)([^\s"',;}\]]{6,})"""), r"\1\2[REDACTED]"),
    # Real-looking addresses; the synthetic domains tests use stay readable.
    (re.compile(r"\b[A-Za-z0-9._%+-]+@(?!(?:[A-Za-z0-9-]+\.)*(?:example\.(?:com|org|net)|test|invalid|localhost)\b)"
                r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED:email]"),
)

_TEXT_SUFFIXES = {".txt", ".xml", ".json", ".md", ".html", ".csv", ".har", ".yaml", ".yml", ".jsonl"}
_MAX_REWRITE_BYTES = 20 * 1024 * 1024


def redact(text: str) -> str:
    for pattern, replacement in _PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def redact_obj(value: Any) -> Any:
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redact_obj(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_obj(v) for v in value]
    return value


def redact_tree(root: Path) -> int:
    """Rewrite every text artifact under ``root`` in place. Returns how many changed."""
    changed = 0
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in _TEXT_SUFFIXES:
            continue
        if path.stat().st_size > _MAX_REWRITE_BYTES:
            continue
        original = path.read_text(encoding="utf-8", errors="replace")
        cleaned = redact(original)
        if cleaned != original:
            path.write_text(cleaned, encoding="utf-8")
            changed += 1
    return changed
