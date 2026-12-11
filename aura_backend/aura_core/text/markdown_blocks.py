"""The small Markdown subset an agent may write a document in (``create_pdf``, ADR-074).

Our own parser, not a library: there is no HTML pass-through to forget to disable, and every loop
here is linear in the input. Accepted: headings (``#`` to ``###``, deeper levels become ``###``),
paragraphs, ``**bold**``, ``*italic*``, inline and fenced code, bullet and numbered lists (two
levels), pipe tables, block quotes and ``---`` rules. A link is written out as its text followed by
its address; nothing is ever clickable. Images and block-level HTML are refused (the caller turns the
refusal into a message the agent can act on); a stray ``<`` elsewhere is just text.
"""

from __future__ import annotations

import re
import unicodedata

from ..domain.documents import (
    Block,
    CodeBlock,
    Heading,
    ListItem,
    Paragraph,
    Quote,
    Rule,
    Span,
    Table,
)
from ..domain.errors import ValidationError

__all__ = ["UnsupportedElementError", "detect_language", "parse_markdown", "plain_text"]


class UnsupportedElementError(ValidationError):
    """The text holds an image or raw HTML. Nothing is rendered."""


_FENCE = re.compile(r"^\s{0,3}(```|~~~)")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
_RULE = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_BULLET = re.compile(r"^(\s*)[-*+•]\s+(.*)$")
_NUMBERED = re.compile(r"^(\s*)(\d{1,4})[.)]\s+(.*)$")
_QUOTE = re.compile(r"^\s{0,3}>\s?(.*)$")
_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_SEP = re.compile(r"^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)*\|?\s*$")
_HTML_LINE = re.compile(r"^\s{0,3}</?[A-Za-z!?][^>]*>")
_SPECIAL_START = re.compile(r"^\s{0,3}(#{1,6}\s|>|```|~~~)")

_MAX_DEPTH = 1
_MAX_TABLE_COLS = 12


def parse_markdown(text: str) -> list[Block]:
    """Blocks in reading order. Raises :class:`UnsupportedElementError` for an image or block HTML."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[Block] = []
    paragraph: list[str] = []

    def flush() -> None:
        if paragraph:
            blocks.append(Paragraph(_inline(" ".join(s.strip() for s in paragraph))))
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        fence = _FENCE.match(line)
        if fence:
            flush()
            marker = fence.group(1)
            body: list[str] = []
            i += 1
            while i < len(lines) and not lines[i].lstrip().startswith(marker):
                body.append(lines[i])
                i += 1
            i += 1  # the closing fence, or past the end for an unterminated block
            blocks.append(CodeBlock("\n".join(body)))
            continue
        if not line.strip():
            flush()
            i += 1
            continue
        if _HTML_LINE.match(line):
            raise UnsupportedElementError("raw HTML is not supported")
        if _has_image(line):
            raise UnsupportedElementError("images are not supported")
        heading = _HEADING.match(line)
        if heading:
            flush()
            blocks.append(Heading(min(len(heading.group(1)), 3), _inline(heading.group(2).strip().rstrip("#").rstrip())))
            i += 1
            continue
        if _RULE.match(line):
            flush()
            blocks.append(Rule())
            i += 1
            continue
        if _QUOTE.match(line):
            flush()
            quoted: list[str] = []
            while i < len(lines) and (m := _QUOTE.match(lines[i])):
                if _has_image(lines[i]) or _HTML_LINE.match(m.group(1)):
                    raise UnsupportedElementError("images and raw HTML are not supported")
                quoted.append(m.group(1))
                i += 1
            for chunk in _split_blank("\n".join(quoted)):
                blocks.append(Quote(_inline(chunk)))
            continue
        if (
            _TABLE_ROW.match(line)
            and i + 1 < len(lines)
            and _TABLE_SEP.match(lines[i + 1])
            and "-" in lines[i + 1]
        ):
            flush()
            header = _cells(line)
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and _TABLE_ROW.match(lines[i]):
                rows.append(_cells(lines[i]))
                i += 1
            blocks.append(_table(header, rows))
            continue
        item = _list_item(line)
        if item is not None:
            flush()
            blocks.append(item)
            i += 1
            continue
        paragraph.append(line)
        i += 1
    flush()
    return blocks


def _split_blank(text: str) -> list[str]:
    parts = [" ".join(p.split()) for p in re.split(r"\n\s*\n", text)]
    return [p for p in parts if p]


def _list_item(line: str) -> ListItem | None:
    bullet = _BULLET.match(line)
    if bullet:
        indent, body, marker = bullet.group(1), bullet.group(2), "•"
    else:
        numbered = _NUMBERED.match(line)
        if not numbered:
            return None
        indent, body, marker = numbered.group(1), numbered.group(3), f"{numbered.group(2)}."
    width = len(indent.replace("\t", "    "))
    # Two spaces (or a tab) start the second level. Anything deeper is flattened onto it, so a
    # hostile run of ever-deeper indentation costs nothing.
    depth = min(1 if width >= 2 else 0, _MAX_DEPTH)
    return ListItem(_inline(body.strip()), depth, marker)


def _cells(line: str) -> list[str]:
    body = line.strip()
    if body.startswith("|"):
        body = body[1:]
    if body.endswith("|") and not body.endswith("\\|"):
        body = body[:-1]
    cells: list[str] = []
    current: list[str] = []
    escaped = False
    for ch in body:
        if escaped:
            current.append(ch)
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == "|":
            cells.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
    cells.append("".join(current).strip())
    return cells


def _table(header: list[str], rows: list[list[str]]) -> Table:
    width = min(max([len(header)] + [len(r) for r in rows]), _MAX_TABLE_COLS)

    def fit(cells: list[str]) -> tuple[tuple[Span, ...], ...]:
        padded = (cells + [""] * width)[:width]
        return tuple(_inline(c) for c in padded)

    return Table(fit(header), tuple(fit(r) for r in rows))


# --- links and images -----------------------------------------------------------------------
# Hand-written, not a regex: ``[a](`` repeated makes any backtracking pattern quadratic, and the
# input is hostile by assumption. Every ``find`` below is bounded, so each "](" costs a constant.

_LABEL_MAX = 300
_TARGET_MAX = 2000


def _has_image(line: str) -> bool:
    i = 0
    while True:
        bang = line.find("![", i)
        if bang < 0:
            return False
        mid = line.find("](", bang + 2, bang + 2 + _LABEL_MAX + 2)
        if mid >= 0 and "]" not in line[bang + 2:mid] \
                and line.find(")", mid + 2, mid + 2 + _TARGET_MAX + 1) >= 0:
            return True
        i = bang + 2


def _flatten_links(text: str) -> str:
    """``[label](target "title")`` becomes ``label (target)``; nothing is ever a live link."""
    out: list[str] = []
    pos = i = 0
    while True:
        mid = text.find("](", i)
        if mid < 0:
            break
        i = mid + 2
        start = text.rfind("[", max(pos, mid - _LABEL_MAX - 1), mid)
        end = text.find(")", mid + 2, mid + 2 + _TARGET_MAX + 1)
        if start < 0 or end < 0 or mid == start + 1 or "]" in text[start + 1:mid]:
            continue
        label = text[start + 1:mid]
        target = text[mid + 2:end].split(None, 1)
        out.append(text[pos:start])
        out.append(f"{label} ({target[0]})" if target else label)
        pos = i = end + 1
    out.append(text[pos:])
    return "".join(out)


# --- inline ---------------------------------------------------------------------------------

_ESCAPABLE = set("\\`*_{}[]()#+-.!|>~")


def _inline(text: str) -> tuple[Span, ...]:
    text = _flatten_links(text)
    spans: list[Span] = []
    _scan(text, False, False, spans)
    merged: list[Span] = []
    for span in spans:
        if not span.text:
            continue
        if merged and merged[-1].bold == span.bold and merged[-1].italic == span.italic \
                and merged[-1].code == span.code:
            merged[-1] = Span(merged[-1].text + span.text, span.bold, span.italic, span.code)
        else:
            merged.append(span)
    return tuple(merged)


def _scan(text: str, bold: bool, italic: bool, out: list[Span]) -> None:
    buf: list[str] = []

    def emit() -> None:
        if buf:
            out.append(Span("".join(buf), bold, italic, False))
            buf.clear()

    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n and text[i + 1] in _ESCAPABLE:
            buf.append(text[i + 1])
            i += 2
            continue
        if ch == "`":
            end = text.find("`", i + 1)
            if end > i + 1:
                emit()
                out.append(Span(text[i + 1:end], bold, italic, True))
                i = end + 1
                continue
        if ch in "*_" and text.startswith(ch * 2, i):
            end = text.find(ch * 2, i + 2)
            if end > i + 2 and _may_open(text, i, ch):
                emit()
                _scan(text[i + 2:end], True, italic, out)
                i = end + 2
                continue
        if ch in "*_":
            end = text.find(ch, i + 1)
            # An italic run needs text inside it and, for an underscore, word boundaries so that
            # snake_case_names stay as written.
            if end > i + 1 and not text[i + 1].isspace() and _may_open(text, i, ch) \
                    and not text[end - 1].isspace() and (ch == "*" or _closes(text, end)):
                emit()
                _scan(text[i + 1:end], bold, True, out)
                i = end + 1
                continue
        buf.append(ch)
        i += 1
    emit()


def _may_open(text: str, i: int, ch: str) -> bool:
    return ch == "*" or i == 0 or not text[i - 1].isalnum()


def _closes(text: str, end: int) -> bool:
    return end + 1 >= len(text) or not text[end + 1].isalnum()


# --- plain text and language ----------------------------------------------------------------


def plain_text(spans: tuple[Span, ...]) -> str:
    return "".join(s.text for s in spans)


def detect_language(text: str) -> str:
    """``ar`` when Arabic-script letters are at least a third of the letters, else ``en``.

    A rule of thumb for the page direction of a document whose caller said ``auto``. A sentence
    that is mostly Arabic with a few English words is Arabic; a mostly English one with an Arabic
    word or two is not.
    """
    arabic = latin = 0
    for ch in text[:20_000]:
        if not ch.isalpha():
            continue
        if unicodedata.bidirectional(ch) == "AL":
            arabic += 1
        else:
            latin += 1
    total = arabic + latin
    return "ar" if total and arabic * 3 >= total else "en"
