"""Reading a file a person gave AURA, whatever it is (ADR-064, one reader for every place: ADR-095).

A chat, the Library and a project all read files here, so a file means the same wherever it is
added. "Any type" cannot mean that every binary is understood, so it means this:

* what a file is comes from its content, not its name (``knowledge/file_types.py``), and text is
  read in the alphabet it was written in, Arabic from older Windows programs included;
* everything the platform can read is read in full: PDF (OCR where an engine is configured), Word,
  PowerPoint, Excel, email with its attachments, e-books, notebooks, web pages and any text. A table
  also gets its row count and the totals of its number columns, worked out over every row;
* an archive is opened, and an archive inside it once more, within limits, each file in it read the
  same way and labelled;
* everything else (recordings, film, programs, designs, older Office files) is **accepted and
  named, with its type and why it was not read**: never guessed, never silently dropped, and a
  program is never opened.

The file reader service (ADR-096) runs this same module with an :class:`Opener`, which has the
programs this server does not carry: what the opener turns into a newer file, a list of files or
plain text is then read here like any other.

Nothing here stores anything or calls a model; it turns bytes into text and an honest status.
"""

from __future__ import annotations

import asyncio
import bz2
import gzip
import io
import itertools
import lzma
import posixpath
import tarfile
import zipfile
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Iterator, Mapping, Protocol

from ..knowledge.documents import ExtractedBlock
from ..knowledge.file_types import FAMILY_ARCHIVE, FAMILY_PROGRAM, DecodedText, FileType, detect_file_type

__all__ = ["AttachmentRead", "MemberRead", "Opened", "Opener", "needs_opener", "reader_kind",
           "read_from_dict", "read_to_dict", "unread_file", "MAX_TEXT_CHARS", "OCR_TIMEOUT_S", "ZIP_LIMITS", "describe_unread",
           "is_image", "ocr_image_attachment", "read_attachment", "workspace_name"]

#: What an archive may expand to, everything inside it counted together (ADR-064). Over a limit,
#: reading stops and says so.
ZIP_LIMITS = {"max_members": 100, "max_total_bytes": 50_000_000, "max_member_bytes": 25_000_000}
#: The most text kept from one file in a chat or the Library: about 800 pages. Past it the rest is
#: left out and said to be, so one export cannot fill a plan's storage.
MAX_TEXT_CHARS = 2_000_000
#: The totals of a workbook's sheets come first in its text; more than this of them is cut.
MAX_SUMMARY_CHARS = 1_800
#: Files of an archive listed in its details.
MAX_LISTED_MEMBERS = 200


@dataclass(frozen=True, slots=True)
class MemberRead:
    name: str
    status: str  # "read" | "partly_read" | "unreadable"
    kind: str
    note: str = ""
    #: The type in words (``Word document``).
    label: str = ""


@dataclass(frozen=True, slots=True)
class AttachmentRead:
    """``status``: ``read`` (all of it), ``partly_read`` (some pages or members could not be read),
    or ``unreadable`` (attached, but its contents are not text this platform can read).

    ``details`` says the same for a client to word in the person's language: ``type``, ``label`` and
    ``family`` always; ``reason`` when something was not read (``program``, ``password``,
    ``needs_converter``, ``no_text``, ``damaged``, ``unsupported``, ``empty``, ``too_large``,
    ``pages``, ``members``, ``rows``, ``cut``); ``claimed`` when the name promised another type; and
    the counts that apply (``pages``, ``rows``, ``sheets``, ``files``, ``files_read`` ...)."""

    kind: str
    status: str
    text: str = ""
    notes: tuple[str, ...] = ()
    members: tuple[MemberRead, ...] = field(default_factory=tuple)
    #: ``(path, text)`` for each part that was read, as a file the Engineer's workspace can hold
    #: (ADR-068): a text file under its own name, anything else's extracted text as ``<name>.txt``,
    #: an archive's members under their own paths. Empty when nothing was read.
    files: tuple[tuple[str, str], ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)
    #: The text in the pieces a document has (pages, slides, sheets, files), for the Library to cite.
    blocks: tuple[ExtractedBlock, ...] = field(default=(), repr=False)

    def as_blocks(self) -> tuple[ExtractedBlock, ...]:
        if self.blocks:
            return self.blocks
        return (ExtractedBlock(text=self.text),) if self.text.strip() else ()


def read_to_dict(read: AttachmentRead) -> dict[str, Any]:
    """``read`` as plain values, for the way from the file reader service to the gateway."""
    return {
        "kind": read.kind, "status": read.status, "text": read.text, "notes": list(read.notes),
        "members": [[m.name, m.status, m.kind, m.note, m.label] for m in read.members],
        "files": [[path, body] for path, body in read.files], "details": dict(read.details),
        "blocks": [[b.text, b.page, b.section] for b in read.blocks],
    }


_STATUSES = ("read", "partly_read", "unreadable")


def read_from_dict(raw: Any) -> AttachmentRead:
    """The other way. ``ValueError`` for anything that is not what :func:`read_to_dict` makes: the
    service opened a stranger's file, so its answer is checked, not trusted."""
    try:
        if raw["status"] not in _STATUSES or not isinstance(raw["details"], dict):
            raise ValueError("not a read file")
        return AttachmentRead(
            kind=str(raw["kind"]), status=raw["status"], text=str(raw["text"]),
            notes=tuple(str(n) for n in raw["notes"]),
            members=tuple(MemberRead(*(str(v) for v in m)) for m in raw["members"]),
            files=tuple((_safe_member_name(str(path)), str(body)) for path, body in raw["files"]
                        if _safe_member_name(str(path))),
            details=dict(raw["details"]),
            blocks=tuple(ExtractedBlock(text=str(text), page=page if isinstance(page, int) else None,
                                        section=str(section) if section else None)
                         for text, page, section in raw["blocks"]),
        )
    except (KeyError, TypeError) as exc:
        raise ValueError(f"not a read file ({type(exc).__name__})") from exc


# -- what other programs open ----------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Opened:
    """What an :class:`Opener` made of a file. Exactly one of these:

    * ``data``: the same file in a form read here (``.xls`` to ``.xlsx``), under ``name``;
    * ``sources``: the files inside it, as ``(name, size, open it, locked)``;
    * ``text``: its words, when that is all there is (a recording, a picture);
    * none of them: it could not be opened, and ``reason`` says why.

    ``reason`` beside text means part of it is missing. ``details`` are added to the file's own."""

    name: str = ""
    data: bytes | None = None
    sources: tuple["_Source", ...] | None = None
    text: str = ""
    reason: str = ""
    notes: tuple[str, ...] = ()
    details: Mapping[str, Any] = field(default_factory=dict)


class Opener(Protocol):
    """Opens what this module cannot (``aura_file_reader/programs.py``)."""

    def open(self, name: str, kind: FileType, data: bytes) -> Opened | None:
        """``None`` for a type it does not know."""
        ...


#: Kinds whose text is the file itself, so the workspace holds it under its own name.
_OWN_TEXT = frozenset({"text", "csv", "tsv"})


def workspace_name(name: str, kind: str) -> str:
    """Where one read file goes in the workspace: its own name when it was text, else ``.txt``
    added, so a PDF's or an image's extracted text never poses as the original."""
    return name if kind in _OWN_TEXT else f"{name}.txt"


# -- what was not read, in words -------------------------------------------------------------

#: How to turn a file AURA cannot read into one it can. By code, then by family.
_ADVICE = {
    "fig": "in Figma, export it as PDF or PNG and attach that", "sketch": "export it as PDF or PNG and attach that",
    "psd": "save it as PNG or PDF and attach that", "ai": "save it as PDF and attach that",
    "xd": "export it as PDF or PNG and attach that", "indd": "export it as PDF and attach that",
    "dwg": "plot it to PDF and attach that", "vsdx": "save it as PDF and attach that",
    "pages": "export it as PDF or Word and attach that", "numbers": "export it as Excel and attach that",
    "key": "export it as PowerPoint or PDF and attach that", "xlsb": "save it as .xlsx and attach that",
    "doc": "save it as .docx and attach that", "xls": "save it as .xlsx and attach that",
    "ppt": "save it as .pptx and attach that", "heic": "send it as JPEG", "msg": "save it as .eml or PDF and attach that",
    "pst": "export the messages you need as .eml", "mobi": "attach it as EPUB or PDF",
    "rar": "pack the files as ZIP and attach that", "7z": "pack the files as ZIP and attach that",
    "database": "export the table you need as CSV and attach that", "model": "attach a picture or a PDF of it",
    "sqlite": "export the table you need as CSV and attach that",
}
#: Readable once the file reader service is there to convert them (ADR-095, the next step).
_CONVERTIBLE = frozenset({
    "doc", "xls", "ppt", "xlsb", "pages", "numbers", "key", "wpd", "ole", "msg", "rar", "7z",
    "zst", "cab", "heic", "avif", "psd", "ai", "ps", "sketch", "sqlite",
})


def needs_opener(kind: FileType) -> bool:
    """Whether only the file reader service can read anything in a file of this type."""
    return kind.code in _CONVERTIBLE or kind.family in ("audio", "video", "image")


#: Plain files aside, what the service reads better or more safely than this server (ADR-096).
_OPENED_ELSEWHERE = frozenset({
    "pdf", "docx", "xlsx", "pptx", "odt", "ods", "odp", "rtf", "epub", "eml", "zip", "tar", "gz", "bz2", "xz",
})


def reader_kind(kind: FileType, decoded: DecodedText | None) -> str | None:
    """How the file reader service should take this file (``document``, ``scan`` or ``recording``, for
    how long it may run), or ``None`` for one read here: plain text, and what nothing can read."""
    if decoded is not None and kind.code != "eml":
        return None
    if kind.family in ("audio", "video"):
        return "recording"
    if kind.family in (FAMILY_ARCHIVE, "email") and (needs_opener(kind) or kind.code in _OPENED_ELSEWHERE) \
            or kind.code in ("pdf", "tiff"):
        return "scan"
    return "document" if needs_opener(kind) or kind.code in _OPENED_ELSEWHERE else None


def unread_file(name: str, details: Mapping[str, Any], reason: str, why: str) -> AttachmentRead:
    """A file the service could not finish, as one that was not read and why."""
    kind = FileType(str(details.get("type") or "binary"), str(details.get("label") or "unknown file"),
                    str(details.get("family") or "unknown"), str(details.get("claimed") or ""))
    return _unread(name, kind, reason, why=why, **{k: details[k] for k in ("seconds",) if k in details})


def _reason(kind: FileType) -> str:
    if kind.family == FAMILY_PROGRAM:
        return "program"
    if kind.code == "empty":
        return "empty"
    if kind.code == "office_locked":
        return "password"
    if kind.code in _CONVERTIBLE or kind.family in ("audio", "video"):
        return "needs_converter"
    return "unsupported"


def describe_unread(name: str, kind: FileType, reason: str) -> str:
    """One sentence on why a file's contents were not read, and what would help."""
    what = f"{'an' if kind.label[:1].lower() in 'aeiou' else 'a'} {kind.label}"
    if kind.family == FAMILY_PROGRAM:
        if kind.claimed:
            return (f"{name}: this is not a {kind.claimed.upper()} file, it is {what}. AURA never opens programs; "
                    "be careful with it")
        return f"{name}: attached by name only; it is {what}, and AURA never opens programs"
    if reason == "empty":
        return f"{name}: attached, but the file is empty"
    if reason == "password":
        return f"{name}: attached, but it is locked with a password; attach a copy without one"
    advice = _ADVICE.get(kind.code) or _ADVICE.get(kind.family, "")
    return (f"{name}: attached, but its contents are not readable here ({kind.label})"
            + (f"; to have it read, {advice}" if advice else ""))


def _details(kind: FileType, **more: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"type": kind.code, "label": kind.label, "family": kind.family}
    if kind.claimed:
        out["claimed"] = kind.claimed
    out.update({k: v for k, v in more.items() if v not in (None, "", 0, ())})
    return out


def _unread(name: str, kind: FileType, reason: str | None = None, *, why: str = "",
            **more: Any) -> AttachmentRead:
    reason = reason or _reason(kind)
    note = f"{name}: {why}" if why else describe_unread(name, kind, reason)
    return AttachmentRead(kind=kind.code, status="unreadable", notes=(note,),
                          details=_details(kind, reason=reason, **more))


# -- single files ----------------------------------------------------------------------------


def _read_text(name: str, kind: FileType, decoded: DecodedText) -> AttachmentRead:
    if not decoded.text.strip():
        return _unread(name, kind, "empty")
    notes = []
    if decoded.damaged:
        notes.append(f"{name}: {decoded.damaged} character(s) could not be read")
    encoding = "" if decoded.encoding == "utf-8" else decoded.encoding
    return AttachmentRead(kind=kind.code, status="read", text=decoded.text, notes=tuple(notes),
                          files=((name, decoded.text),), details=_details(kind, encoding=encoding))


def _read_table(name: str, kind: FileType, decoded: DecodedText) -> AttachmentRead:
    """A CSV or TSV: its rows counted and its number columns added up, then the file as it is."""
    import csv

    from ..knowledge.table_totals import summarise_table
    from ..knowledge.tabular import HEADER_SCAN, sheet_header, sniff_delimiter

    read = _read_text(name, kind, decoded)
    if read.status != "read":
        return read
    try:
        delimiter = "\t" if kind.code == "tsv" else sniff_delimiter(decoded.text[:65_536].encode("utf-8"))
        rows = ([cell if cell.strip() else None for cell in row]
                for row in csv.reader(io.StringIO(decoded.text, newline=""), delimiter=delimiter)
                if any(cell.strip() for cell in row))
        # The heading is somewhere in the first rows; the rest goes by one row at a time.
        header, body = sheet_header(list(itertools.islice(rows, 2 * HEADER_SCAN)))
        summary = summarise_table(header, itertools.chain(body, rows))
    except (csv.Error, ValueError):
        return read  # not the table its name says: still a text file, read in full
    top = summary.text()[:MAX_SUMMARY_CHARS]
    return replace(read, text=f"{top}\n\n{decoded.text}",
                   details=_details(kind, encoding=read.details.get("encoding"), rows=summary.rows,
                                    columns=summary.columns, totals=len(summary.totals), summary_chars=len(top)))


def _read_workbook(name: str, kind: FileType, data: bytes) -> AttachmentRead:
    """An Excel or OpenDocument workbook: every sheet, each with its row count and totals."""
    from ..knowledge.ooxml import read_xlsx
    from ..knowledge.rich_text import odf_sheets
    from ..knowledge.table_totals import summarise_table
    from ..knowledge.tabular import sheet_header
    from ..tools.open._input import MAX_XLSX_ROWS, _cell_text

    sheets = (odf_sheets(data, max_rows=MAX_XLSX_ROWS) if kind.code == "ods"
              else read_xlsx(data, max_rows_per_sheet=MAX_XLSX_ROWS))
    tops, blocks, notes, rows = [], [], [], 0
    for sheet in sheets:
        heading = f"## {sheet.name}" + (" (hidden sheet)" if sheet.state != "visible" else "")
        if not sheet.rows:
            blocks.append(ExtractedBlock(text=f"{heading}\n(empty sheet)", section=sheet.name))
            continue
        header, body = sheet_header(sheet.rows)
        summary = summarise_table(header, body)
        covers = f"its first {MAX_XLSX_ROWS:,} rows" if sheet.truncated else "every row"
        rows += summary.rows
        tops.append(summary.text(what=f"Sheet '{sheet.name}'", covers=covers))
        lines = "\n".join("\t".join(_cell_text(c) for c in row) for row in sheet.rows)
        blocks.append(ExtractedBlock(text=f"{heading}\n{lines}", section=sheet.name))
        if sheet.truncated:
            notes.append(f"{name}: sheet {sheet.name!r} was cut at {MAX_XLSX_ROWS:,} rows; later rows are NOT in the text")
    if not rows:
        return _unread(name, kind, "empty", why="no text could be read from it, its sheets are empty", sheets=len(sheets))
    top = "\n\n".join(tops)
    if len(top) > MAX_SUMMARY_CHARS:
        top = top[:MAX_SUMMARY_CHARS].rsplit("\n", 1)[0] + "\n- (more totals left out)"
    text = "\n\n".join([top, *(b.text for b in blocks)])
    # The Library cites by sheet, and a sheet's own totals belong to it.
    if blocks:
        blocks.insert(0, ExtractedBlock(text=top))
    return AttachmentRead(
        kind=kind.code, status="partly_read" if notes else "read", text=text, notes=tuple(notes),
        files=((workspace_name(name, kind.code), text),), blocks=tuple(blocks),
        details=_details(kind, sheets=len(sheets), rows=rows, summary_chars=len(top), reason="rows" if notes else None),
    )


def _read_word_or_slides(name: str, kind: FileType, data: bytes) -> AttachmentRead:
    from ..knowledge.documents import extract_docx, extract_pptx

    title = posixpath.basename(name) or "the document"
    found = extract_docx(data, title=title) if kind.code == "docx" else extract_pptx(data, title=title)
    text = found.text()
    unread = len(found.unreadable_pages)
    if not text.strip():
        return _unread(name, kind, "no_text", why="no text could be read from it", pages=found.pages)
    notes = (f"{name}: {unread} slide(s) are pictures with no text and were not read",) if unread else ()
    return AttachmentRead(kind=kind.code, status="partly_read" if unread else "read", text=text, notes=notes,
                          files=((workspace_name(name, kind.code), text),), blocks=tuple(found.blocks),
                          details=_details(kind, pages=found.pages, unread_pages=unread,
                                           reason="pages" if unread else None))


def _read_open_document(name: str, kind: FileType, data: bytes) -> AttachmentRead:
    """RTF, and OpenDocument text or slides."""
    from ..knowledge.rich_text import odf_text, rtf_text

    text, slides = (rtf_text(data), 0) if kind.code == "rtf" else odf_text(data)
    if not text.strip():
        return _unread(name, kind, "no_text", why="no text could be read from it")
    return AttachmentRead(kind=kind.code, status="read", text=text, files=((workspace_name(name, kind.code), text),),
                          details=_details(kind, pages=slides))


def _read_pdf(name: str, kind: FileType, data: bytes, budget: "_Budget") -> AttachmentRead:
    """Every page, through the reader the GitHub file tool uses, scans included when OCR is there."""
    from ..tools.open._input import DEFAULT_OCR_BUDGET_S, MAX_OCR_BUDGET_S, read_source_bytes

    # Away from the server that answers chats, a long scan may take longer.
    read = read_source_bytes(data, name=name,
                             ocr_time_budget_s=MAX_OCR_BUDGET_S if budget.opener else DEFAULT_OCR_BUDGET_S)
    notes = list(read.notes)
    if read.ocr_note:
        notes.append(read.ocr_note)
    unread = len(read.unreadable_pages)
    if unread:
        notes.append(f"{name}: {unread} page(s) could not be read")
    if not read.text.strip():
        why = "no text could be read from it"
        empty = _unread(name, kind, "no_text", why=why, pages=read.pages, unread_pages=unread)
        return replace(empty, notes=(*notes, *empty.notes))
    return AttachmentRead(kind="pdf", status="partly_read" if unread else "read", text=read.text, notes=tuple(notes),
                          files=((workspace_name(name, "pdf"), read.text),),
                          blocks=tuple(ExtractedBlock(text=text, page=page) for page, text in read.page_texts),
                          details=_details(kind, pages=read.pages, unread_pages=unread, scanned_pages=len(read.ocr_pages),
                                           reason="pages" if unread else None))


def _read_web_page(name: str, kind: FileType, decoded: DecodedText) -> AttachmentRead:
    from ..knowledge.documents import extract_html

    words = extract_html(decoded.text).text()
    if not words.strip():
        # A page drawn by its scripts has no words of its own: its code is all there is to read.
        return _read_text(name, kind, decoded)
    return AttachmentRead(kind="html", status="read", text=words, files=((workspace_name(name, "html"), words),),
                          details=_details(kind, encoding="" if decoded.encoding == "utf-8" else decoded.encoding))


def _read_notebook(name: str, kind: FileType, decoded: DecodedText) -> AttachmentRead:
    from ..knowledge.file_text import read_notebook

    text, cells = read_notebook(decoded.text)
    if not text.strip():
        return _unread(name, kind, "empty")
    return AttachmentRead(kind="ipynb", status="read", text=text, files=((workspace_name(name, "ipynb"), text),),
                          details=_details(kind, cells=cells))


def _read_book(name: str, kind: FileType, data: bytes) -> AttachmentRead:
    from ..knowledge.file_text import read_epub

    book = read_epub(data, max_total_bytes=ZIP_LIMITS["max_total_bytes"] * 2)
    if not book.chapters:
        if book.locked:
            return _unread(name, kind, "password", why="attached, but the book is locked to the shop it came from")
        return _unread(name, kind, "no_text", why="no text could be read from it")
    text = "\n\n".join(([f"Title: {book.title}"] if book.title else []) + list(book.chapters))
    blocks = tuple(ExtractedBlock(text=c, section=f"Chapter {n}") for n, c in enumerate(book.chapters, start=1))
    return AttachmentRead(kind="epub", status="read", text=text, files=((workspace_name(name, "epub"), text),),
                          blocks=blocks, details=_details(kind, chapters=len(book.chapters)))


def _read_mail(name: str, kind: FileType, data: bytes, budget: "_Budget", depth: int) -> AttachmentRead:
    from ..knowledge.file_text import read_email

    mail = read_email(data)
    if not mail.text.strip():
        return _unread(name, kind, "no_text", why="no text could be read from it")
    sources = [(n, len(b), (lambda b=b: io.BytesIO(b)), False) for n, b in mail.attachments]
    inside = _read_members(name, sources, budget, depth) if sources else None
    sections = [mail.text, *(f"== Attachment: {n} ==\n{t}" for n, t in (inside.sections if inside else ()))]
    blocks = [ExtractedBlock(text=mail.text)]
    blocks += [ExtractedBlock(text=t, section=n) for n, t in (inside.sections if inside else ())]
    members = inside.members if inside else ()
    unread = [m for m in members if m.status != "read"]
    notes = tuple(inside.notes) if inside else ()
    if unread:
        notes = (*notes, f"{name}: attachments not fully read: " + ", ".join(m.name for m in unread[:20]))
    return AttachmentRead(
        kind="eml", status="partly_read" if unread or notes else "read", text="\n\n".join(sections), notes=notes,
        members=tuple(members),
        files=((workspace_name(name, "eml"), mail.text),
               *((f"{name} attachments/{path}", body) for path, body in (inside.files if inside else ()))),
        blocks=tuple(blocks),
        details=_details(kind, files=len(members), files_read=len(members) - len(unread),
                         members=_listed(members), reason="members" if unread else None),
    )


# -- archives --------------------------------------------------------------------------------


class _Budget:
    """What everything inside one upload may add up to, however it is nested, and who opens what
    this module cannot."""

    def __init__(self, opener: Opener | None = None) -> None:
        self.opener = opener
        self.files = ZIP_LIMITS["max_members"]
        self.bytes = ZIP_LIMITS["max_total_bytes"]


@dataclass
class _Inside:
    members: list[MemberRead] = field(default_factory=list)
    sections: list[tuple[str, str]] = field(default_factory=list)
    files: list[tuple[str, str]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


#: ``(name, declared size, open it, locked with a password)``
_Source = tuple[str, int, Callable[[], Any], bool]


def _safe_member_name(raw: str) -> str:
    """A relative path with no ``..``, no leading ``/``, no drive letter: never escapes."""
    parts = [p for p in raw.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    if parts and len(parts[0]) == 2 and parts[0][1] == ":":
        parts = parts[1:]
    return posixpath.join(*parts) if parts else ""


def _is_clutter(name: str) -> bool:
    """What a Mac or Windows puts in every archive and nobody means to send."""
    base = posixpath.basename(name)
    return name.startswith("__MACOSX/") or base in (".DS_Store", "Thumbs.db", "desktop.ini")


def _read_members(name: str, sources: list[_Source], budget: _Budget, depth: int,
                  *, keep_source: bool = False) -> _Inside:
    """Read the files of a container one by one until they end or the budget does."""
    out = _Inside()
    limit_mb = ZIP_LIMITS["max_total_bytes"] // 1_000_000
    size_note = f"{name}: reading stopped at the {limit_mb} MB limit for an archive's expanded size"
    for raw_name, size, opener, locked in sources:
        member = _safe_member_name(raw_name)
        if not member or _is_clutter(member):
            continue
        if budget.files <= 0:
            out.notes.append(f"{name}: only the first {ZIP_LIMITS['max_members']} files were read "
                             f"(the archive has {len(sources)}); the member limit was reached")
            break
        budget.files -= 1
        if locked:
            out.members.append(MemberRead(member, "unreadable", "binary", "locked with a password", "locked file"))
            continue
        if size > ZIP_LIMITS["max_member_bytes"]:
            out.members.append(MemberRead(member, "unreadable", "binary", "larger than the member limit", "large file"))
            continue
        if budget.bytes <= 0:
            out.notes.append(size_note)
            break
        allowed = min(budget.bytes, ZIP_LIMITS["max_member_bytes"])
        try:
            with opener() as handle:
                # Read no more than is allowed, whatever the header claims (a ZIP bomb lies).
                body = handle.read(allowed + 1)
        except Exception as exc:  # noqa: BLE001 - one damaged member must not lose the others
            out.members.append(MemberRead(member, "unreadable", "binary", type(exc).__name__, "damaged file"))
            continue
        if len(body) > allowed:
            out.notes.append(size_note)
            break
        budget.bytes -= len(body)
        read = _read_any(member, body, budget, depth + 1, keep_source=keep_source)
        label = str(read.details.get("label") or "")
        out.members.append(MemberRead(member, read.status, read.kind, "; ".join(read.notes)[:300], label))
        if read.text:
            out.sections.append((member, read.text))
            if read.details.get("family") == FAMILY_ARCHIVE:
                out.files += [(f"{member}/{path}", text) for path, text in read.files]
            else:
                out.files += list(read.files)
    return out


def _listed(members: Any) -> list[dict[str, str]]:
    return [{"name": m.name, "status": m.status, "type": m.kind, "label": m.label}
            for m in list(members)[:MAX_LISTED_MEMBERS]]


def _unpacked(data: bytes, code: str) -> tuple[bytes, bool]:
    """A gzip, bzip2 or xz stream opened, no further than the limit; whether it went past it."""
    stream = io.BytesIO(data)
    handle: Any = {"gz": lambda: gzip.GzipFile(fileobj=stream), "bz2": lambda: bz2.BZ2File(stream),
                   "xz": lambda: lzma.LZMAFile(stream)}[code]()
    limit = ZIP_LIMITS["max_total_bytes"]
    out = bytearray()
    with handle:
        while len(out) <= limit:
            try:
                chunk = handle.read(1_048_576)
            except EOFError:
                break  # a cut-off file: what came out before the cut is still worth reading
            if not chunk:
                return bytes(out), False
            out += chunk
    return bytes(out[:limit]), True


def _zip_sources(data: bytes) -> list[_Source]:
    archive = zipfile.ZipFile(io.BytesIO(data))
    return [(i.filename, i.file_size, (lambda i=i: archive.open(i)), bool(i.flag_bits & 1))
            for i in archive.infolist() if not i.is_dir()]


def _tar_sources(data: bytes) -> Iterator[_Source]:
    archive = tarfile.open(fileobj=io.BytesIO(data), mode="r:")
    while True:
        try:
            entry = archive.next()
        except tarfile.TarError:
            return  # cut at the size limit: the files before the cut are whole
        if entry is None:
            return
        if entry.isreg():  # links and devices name things outside the archive
            yield entry.name, entry.size, (lambda e=entry: archive.extractfile(e)), False


def _read_archive(name: str, kind: FileType, data: bytes, budget: _Budget, depth: int,
                  *, keep_source: bool) -> AttachmentRead:
    cut = False
    try:
        if kind.code == "zip":
            sources = _zip_sources(data)
        else:
            if kind.code != "tar":
                data, cut = _unpacked(data, kind.code)
                if data[257:262] != b"ustar":
                    # One compressed file, not a folder of them: read it as itself.
                    inner = name[: -len(kind.code) - 1] if name.lower().endswith(f".{kind.code}") else name
                    if cut:
                        return _unread(name, kind, "too_large", why="attached, but it unpacks to more than is read")
                    budget.bytes -= len(data)
                    read = _read_any(posixpath.basename(inner) or name, data, budget, depth + 1, keep_source=keep_source)
                    return replace(read, details={**read.details, "packed_as": kind.code})
            sources = list(_tar_sources(data))
    except Exception as exc:  # noqa: BLE001 - a broken archive is reported, never raised
        return _unread(name, kind, "damaged", why=f"not a readable {kind.label} ({type(exc).__name__})")
    return _archive_result(name, kind, sources, budget, depth, keep_source=keep_source, cut=cut)


def _archive_result(name: str, kind: FileType, sources: list[_Source], budget: _Budget, depth: int,
                    *, keep_source: bool, cut: bool) -> AttachmentRead:
    inside = _read_members(name, sources, budget, depth, keep_source=keep_source)
    members, notes = inside.members, inside.notes
    if cut:
        notes.append(f"{name}: reading stopped at the {ZIP_LIMITS['max_total_bytes'] // 1_000_000} MB "
                     "limit for an archive's expanded size")
    readable = [m for m in members if m.status != "unreadable"]
    unreadable = [m.name for m in members if m.status == "unreadable"]
    all_locked = bool(members) and all(m.note == "locked with a password" for m in members)
    if all_locked:
        return replace(_unread(name, kind, "password", files=len(members), members=_listed(members)),
                       members=tuple(members))
    if unreadable:
        notes.append(f"{name}: attached but not readable: {', '.join(unreadable[:20])}"
                     + (f" and {len(unreadable) - 20} more" if len(unreadable) > 20 else ""))
    partly = bool(unreadable or notes or any(m.status == "partly_read" for m in members))
    status = "unreadable" if not readable else "partly_read" if partly else "read"
    if not members:
        notes.append(f"{name}: the archive has no files in it")
    return AttachmentRead(
        kind=kind.code, status=status, text="\n\n".join(f"== {n} ==\n{t}" for n, t in inside.sections),
        notes=tuple(notes), members=tuple(members), files=tuple(inside.files),
        blocks=tuple(ExtractedBlock(text=t, section=n) for n, t in inside.sections),
        details=_details(kind, files=len(members), files_read=len(readable), members=_listed(members),
                         reason=("empty" if not members else "members" if partly else None)),
    )


# -- the one reader --------------------------------------------------------------------------


def _read_opened(name: str, kind: FileType, opened: Opened, budget: _Budget, depth: int,
                 *, keep_source: bool) -> AttachmentRead:
    """A file another program opened. It keeps its own type: a person sent an ``.xls``, whatever it
    was turned into on the way."""
    if opened.sources is not None:
        if depth >= 2:
            return _unread(name, kind, "members", why="an archive inside an archive inside an archive, not opened")
        return _archive_result(name, kind, list(opened.sources), budget, depth, keep_source=keep_source,
                               cut=opened.reason == "too_large")
    if opened.data is not None:
        # Read under the name of what it became, and never handed to the opener a second time.
        again, budget.opener = budget.opener, None
        try:
            inner = _read_any(opened.name or name, opened.data, budget, depth, keep_source=keep_source)
        finally:
            budget.opener = again
        own = {k: v for k, v in inner.details.items() if k not in ("type", "label", "family", "claimed")}
        files = tuple((path.replace(opened.name, name, 1), body) for path, body in inner.files) \
            if opened.name else inner.files
        if len(files) == 1 and not inner.members:
            files = ((workspace_name(name, kind.code), files[0][1]),)
        notes = tuple(n.replace(opened.name, name) for n in inner.notes) if opened.name else inner.notes
        return replace(inner, kind=kind.code, files=files, notes=(*opened.notes, *notes),
                       details={**_details(kind), **own, **opened.details})
    if not opened.text.strip():
        why = opened.notes[0] if opened.notes else ""
        return _unread(name, kind, opened.reason or "no_text", why=why, **opened.details)
    return AttachmentRead(
        kind=kind.code, status="partly_read" if opened.reason else "read", text=opened.text,
        notes=tuple(f"{name}: {n}" for n in opened.notes), files=((workspace_name(name, kind.code), opened.text),),
        details=_details(kind, reason=opened.reason or None, **opened.details),
    )


def _read_any(name: str, data: bytes, budget: _Budget, depth: int, *, keep_source: bool) -> AttachmentRead:
    """One file, by what it is. ``depth``: how many containers it is inside."""
    kind, decoded = detect_file_type(name, data)
    try:
        if kind.family == FAMILY_ARCHIVE and kind.code in ("zip", "tar", "gz", "bz2", "xz"):
            if depth >= 2:
                return _unread(name, kind, "members", why="an archive inside an archive inside an archive, not opened")
            return _read_archive(name, kind, data, budget, depth, keep_source=keep_source)
        if kind.code == "pdf":
            return _read_pdf(name, kind, data, budget)
        if kind.code in ("xlsx", "ods"):
            return _read_workbook(name, kind, data)
        if kind.code in ("docx", "pptx"):
            return _read_word_or_slides(name, kind, data)
        if kind.code in ("rtf", "odt", "odp"):
            return _read_open_document(name, kind, data)
        if kind.code == "epub":
            return _read_book(name, kind, data)
        if decoded is not None:
            if kind.code == "eml":
                return _read_mail(name, kind, data, budget, depth)
            # A project is built from these, so there the code is what was sent.
            if kind.code == "html" and not keep_source:
                return _read_web_page(name, kind, decoded)
            if kind.code == "ipynb" and not keep_source:
                return _read_notebook(name, kind, decoded)
            if kind.code in ("csv", "tsv"):
                return _read_table(name, kind, decoded)
            return _read_text(name, FileType("text", kind.label, kind.family, kind.claimed), decoded)
        if budget.opener is not None:
            opened = budget.opener.open(name, kind, data)
            if opened is not None:
                return _read_opened(name, kind, opened, budget, depth, keep_source=keep_source)
    except Exception as exc:  # noqa: BLE001 - a malformed document must not fail the upload
        locked = "password" in str(exc).lower() or "encrypted" in str(exc).lower()
        if locked:
            return _unread(name, kind, "password")
        return _unread(name, kind, "damaged", why=f"attached, but it could not be read ({type(exc).__name__})")
    return _unread(name, kind)


def _cut(name: str, read: AttachmentRead, limit: int) -> AttachmentRead:
    """``read`` with no more than ``limit`` characters, and the cut said."""
    if len(read.text) <= limit:
        return read
    edge = read.text.rfind("\n", limit - 2_000, limit)
    text = read.text[: edge if edge > 0 else limit]
    blocks: list[ExtractedBlock] = []
    left = limit
    for block in read.blocks:
        if left <= 0:
            break
        blocks.append(block if len(block.text) <= left else replace(block, text=block.text[:left], rows=()))
        left -= len(block.text)
    note = f"{name}: only the first {limit:,} characters were kept; the file has {len(read.text):,}"
    return replace(read, status="partly_read", text=text, blocks=tuple(blocks), notes=(*read.notes, note),
                   files=((workspace_name(name, read.kind), text),),
                   details={**read.details, "reason": "cut", "full_chars": len(read.text)})


def read_attachment(name: str, data: bytes, *, keep_source: bool = False,
                    max_chars: int | None = None, opener: Opener | None = None) -> AttachmentRead:
    """Read one file as far as this platform can. Never raises for a bad file.

    ``keep_source`` leaves a web page or a notebook as its code (a project works on it); otherwise
    the words a reader sees are what is read. ``max_chars`` bounds the text, and says when it did.
    ``opener`` opens the types that need another program; without one they are named only.
    """
    read = _read_any(name, data, _Budget(opener), 0, keep_source=keep_source)
    return read if max_chars is None else _cut(name, read, max_chars)


#: How long one image may take in the deployment's OCR engine at upload time (ADR-066).
OCR_TIMEOUT_S = 60.0

_OCR_IMAGES = frozenset({"png", "jpeg", "gif", "bmp", "tiff", "webp"})


def is_image(data: bytes) -> bool:
    """A raster image the OCR engine opens, by its bytes (PNG, JPEG, GIF, BMP, TIFF, WebP) -- never
    by its name."""
    return detect_file_type("", data[:65_536])[0].code in _OCR_IMAGES


async def ocr_image_attachment(name: str, data: bytes, ocr: object, *,
                               timeout_s: float = OCR_TIMEOUT_S) -> AttachmentRead:
    """An image's text through the deployment's OCR engine (ADR-066). Never raises: an engine
    that fails or times out, or finds no text, leaves the image ``unreadable`` with the reason,
    and the upload still succeeds."""
    found = detect_file_type(name, data)[0]
    kind = FileType("image", found.label if found.family == "image" else "picture", "image", found.claimed)

    def unread(reason: str, why: str) -> AttachmentRead:
        return replace(_unread(name, kind, reason, why=why), details=_details(found, reason=reason))

    try:
        text = await asyncio.wait_for(ocr.image_text(data, page=1), timeout=timeout_s)  # type: ignore[attr-defined]
    except asyncio.TimeoutError:
        return unread("time", "attached, but its text could not be read in time")
    except Exception as exc:  # an OCR failure must not fail the upload
        return unread("damaged", f"attached, but its text could not be read ({type(exc).__name__})")
    text = str(text or "")
    if not text.strip():
        return unread("no_text", "no text could be read from the image")
    return AttachmentRead(kind="image", status="read", text=text,
                          notes=(f"{name}: text read from the image by OCR; layout and pictures are not kept",),
                          files=((workspace_name(name, "image"), text),), details=_details(found, words_only=True))
