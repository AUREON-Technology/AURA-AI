"""The words of an RTF file and of OpenDocument files (ODT, ODS, ODP), standard library only (ADR-095).

Both used to be read as if their markup were the document: a 385 KB sheet came out as 12 million
characters of tags. They are open formats whose text is simple to reach, so they are read here,
without the converter older Office files need.

OpenDocument goes through the guarded package reader Word files use (``ooxml.Package``): hard
limits on sizes, and XML that cannot expand or fetch anything.
"""

from __future__ import annotations

import re
from typing import Any

from .ooxml import OoxmlLimits, Package, Sheet

__all__ = ["rtf_text", "odf_text", "odf_sheets"]

# -- RTF --------------------------------------------------------------------------------------

_RTF = re.compile(rb"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z'])|([{}])|[\r\n]+|([^\\{}\r\n]+)")
#: Groups that hold something other than the document's words.
_RTF_SKIPPED = frozenset({
    "fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "objdata", "themedata", "colorschememapping",
    "datastore", "latentstyles", "listtable", "listoverridetable", "rsidtbl", "generator", "xmlnstbl", "fldinst",
    "header", "headerl", "headerr", "footer", "footerl", "footerr", "pnseclvl", "filetbl", "revtbl", "mmathPr",
    "bkmkstart", "bkmkend", "nonshppict", "sp",
})
#: Word nests a few dozen at most.
_MAX_GROUPS = 2_000
_RTF_BREAKS = {"par": "\n", "line": "\n", "sect": "\n", "page": "\n", "row": "\n", "tab": "\t", "cell": "\t",
               "emdash": "\u2014", "endash": "\u2013", "bullet": "\u2022", "lquote": "\u2018", "rquote": "\u2019",
               "ldblquote": "\u201c", "rdblquote": "\u201d", "emspace": " ", "enspace": " "}
#: ``\fcharsetN``: the alphabet a font is for, which wins over the document's own.
_RTF_CHARSETS = {178: "windows-1256", 204: "windows-1251", 161: "windows-1253", 162: "windows-1254",
                 177: "windows-1255", 186: "windows-1257", 238: "windows-1250", 128: "shift_jis", 134: "gbk",
                 129: "cp949", 136: "big5", 0: "windows-1252"}


def rtf_text(data: bytes) -> str:
    """The words of an RTF document, in order. Pictures, fonts, headers and fields' codes are left out."""
    out: list[str] = []
    pending = bytearray()           # \'hh bytes: a letter can take two
    page = re.search(rb"\\ansicpg(\d{3,5})", data[:4096])
    default = f"cp{page.group(1).decode()}" if page else "windows-1252"
    fonts = {int(n): _RTF_CHARSETS[int(c)] for n, c in
             re.findall(rb"\\f(\d{1,5})(?:\\[a-z]+-?\d*){0,12}?\\fcharset(\d{1,3})", data[:200_000])
             if int(c) in _RTF_CHARSETS and int(c)}
    # skipping, characters to drop after \u, codec
    state: list[Any] = [False, 1, default]
    stack: list[list[Any]] = []
    drop = 0
    opened = False                  # the last token was "{" (a destination is named right after it)

    def flush() -> None:
        if pending:
            try:
                out.append(pending.decode(state[2], "replace"))
            except LookupError:
                out.append(pending.decode("windows-1252", "replace"))
            pending.clear()

    for token in _RTF.finditer(data):
        word, number, hexed, symbol, brace, plain = token.groups()
        if hexed is not None:
            if drop:
                drop -= 1
            elif not state[0]:
                pending.append(int(hexed, 16))
            opened = False
            continue
        flush()
        if brace == b"{":
            if len(stack) >= _MAX_GROUPS:
                raise ValueError("the RTF nests its groups too deep")
            stack.append(list(state))
            opened = True
            continue
        if brace == b"}":
            if stack:
                state = stack.pop()
            opened = drop = 0
            continue
        if word is not None:
            name = word.decode()
            if opened and name in _RTF_SKIPPED:
                state[0] = True
            elif name == "uc" and number:
                state[1] = max(0, int(number))
            elif name == "u" and number and not state[0]:
                code = int(number) % 65_536
                out.append(chr(code))
                drop = state[1]
            elif name == "f" and number:
                state[2] = fonts.get(int(number), default)
            elif name == "bin" and number:
                drop = 0
            elif not state[0] and name in _RTF_BREAKS:
                out.append(_RTF_BREAKS[name])
        elif symbol is not None:
            if symbol == b"*" and opened:
                state[0] = True
                continue
            if not state[0]:
                out.append({b"~": "\u00a0", b"_": "-", b"-": ""}.get(symbol, symbol.decode("latin-1")))
        elif plain is not None and not state[0]:
            text = plain[drop:] if drop else plain
            drop = max(0, drop - len(plain))
            try:
                out.append(text.decode(state[2], "replace"))
            except LookupError:
                out.append(text.decode("windows-1252", "replace"))
        opened = False
    flush()
    # \u writes letters beyond the first plane as two halves.
    joined = "".join(out).encode("utf-16-le", "surrogatepass").decode("utf-16-le", "replace").replace("\x00", "")
    lines = (line.rstrip() for line in joined.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


# -- OpenDocument -----------------------------------------------------------------------------

_MIB = 1024 * 1024
_LIMITS = OoxmlLimits(max_member_bytes=64 * _MIB, max_total_bytes=128 * _MIB)
#: Words that are not the document's: its history and the notes of its reviewers' tool.
_ODF_SKIPPED = frozenset({"tracked-changes", "annotation", "forms", "sequence-decls", "title", "desc"})


def odf_text(data: bytes) -> tuple[str, int]:
    """An ODT's or ODP's paragraphs, headings and table rows in reading order, and, for a
    presentation, how many slides it has."""
    package = Package(data, limits=_LIMITS)
    lines: list[str] = []
    buffer: list[str] = []
    cells: list[str] = []
    inside = skipping = in_cell = slides = 0

    def start(tag: str, attrs: dict[str, str]) -> None:
        nonlocal inside, skipping, in_cell, slides
        if skipping or tag in _ODF_SKIPPED:
            skipping += 1
            return
        if tag in ("p", "h"):
            inside += 1
        elif tag == "table-cell":
            in_cell += 1
            if in_cell == 1:
                cells.append("")
        elif tag == "page":
            slides += 1
            lines.append(f"## Slide {slides}")
        elif inside and tag in ("tab", "line-break", "s"):
            buffer.append({"tab": "\t", "line-break": "\n", "s": " "}[tag])

    def end(tag: str) -> None:
        nonlocal inside, skipping, in_cell
        if skipping:
            skipping -= 1
            return
        if tag in ("p", "h") and inside:
            inside -= 1
            if inside:
                return
            text = "".join(buffer).strip()
            buffer.clear()
            if in_cell and cells:
                cells[-1] = f"{cells[-1]} {text}".strip()
            elif text:
                lines.append(text)
        elif tag == "table-cell" and in_cell:
            in_cell -= 1
        elif tag == "table-row" and not in_cell:
            if any(cells):
                lines.append(" | ".join(cells))
            cells.clear()

    def text(chunk: str) -> None:
        if inside and not skipping:
            buffer.append(chunk)

    package.stream("content.xml", start, end, text)
    return "\n".join(lines), slides


def odf_sheets(data: bytes, *, max_rows: int, max_cells: int = 5_000_000) -> list[Sheet]:
    """An ODS's sheets with typed cells, like :func:`ooxml.read_xlsx`.

    A sheet writes "this empty row, a million times" to say where it ends, so an empty stretch is
    never expanded, and a repeated value only as far as the row and cell limits.
    """
    package = Package(data, limits=_LIMITS)
    sheets: list[Sheet] = []
    rows: list[tuple[Any, ...]] = []
    row: list[Any] = []
    words: list[str] = []
    name, value, budget = "", None, max_cells
    repeat_cell = repeat_row = 1
    depth = inside = skipping = 0
    truncated = False

    def times(attrs: dict[str, str], key: str) -> int:
        found = next((v for k, v in attrs.items() if k.endswith(key)), "1")
        return max(1, int(found)) if found.isdigit() else 1

    def start(tag: str, attrs: dict[str, str]) -> None:
        nonlocal name, value, repeat_cell, repeat_row, depth, inside, skipping, truncated
        if skipping or tag in _ODF_SKIPPED:
            skipping += 1
            return
        if tag == "table":
            depth += 1
            if depth == 1:
                name = next((v for k, v in attrs.items() if k.endswith("name") and "style" not in k), "") or \
                    f"Sheet{len(sheets) + 1}"
                rows.clear()
                truncated = False
        elif tag == "table-row" and depth == 1:
            row.clear()
            repeat_row = times(attrs, "number-rows-repeated")
        elif tag in ("table-cell", "covered-table-cell") and depth == 1:
            words.clear()
            repeat_cell = times(attrs, "number-columns-repeated")
            kind = next((v for k, v in attrs.items() if k.endswith("value-type")), "")
            raw = next((v for k, v in attrs.items() if k.rpartition(" ")[2] == "value"), None)
            value = None
            if kind in ("float", "currency", "percentage") and raw is not None:
                try:
                    number = float(raw)
                    value = int(number) if number.is_integer() and abs(number) < 1e15 else number
                except ValueError:
                    value = None
            elif kind == "date":
                value = next((v for k, v in attrs.items() if k.endswith("date-value")), None)
        elif tag == "p" and depth == 1:
            inside += 1

    def end(tag: str) -> None:
        nonlocal depth, inside, skipping, budget, truncated
        if skipping:
            skipping -= 1
            return
        if tag == "table":
            if depth == 1:
                sheets.append(Sheet(name, tuple(rows), truncated))
            depth = max(0, depth - 1)
        elif tag == "p" and depth == 1:
            inside = max(0, inside - 1)
            words.append("\n")
        elif tag in ("table-cell", "covered-table-cell") and depth == 1:
            shown = value if value is not None else ("".join(words).strip() or None)
            count = repeat_cell if shown is not None else min(repeat_cell, 1_024)
            row.extend([shown] * min(count, 16_384 - len(row) if len(row) < 16_384 else 0))
        elif tag == "table-row" and depth == 1:
            while row and row[-1] is None:
                row.pop()
            if not row:
                return
            for _ in range(repeat_row):
                if len(rows) >= max_rows or budget < len(row):
                    truncated = True
                    break
                rows.append(tuple(row))
                budget -= len(row)

    def text(chunk: str) -> None:
        if inside and not skipping:
            words.append(chunk)

    package.stream("content.xml", start, end, text)
    return sheets
