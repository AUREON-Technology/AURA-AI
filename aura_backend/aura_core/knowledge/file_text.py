"""The words a person sees in an email, an e-book or a notebook (ADR-095).

Each of these is a container of markup or JSON. Read as plain text, as they used to be, they come
out as code: encoded attachments, tags and metadata that fill a chat's room for files and the plan's
storage and answer nothing. Stdlib only, nothing fetched, nothing run, and every budget is the
caller's or stated here.
"""

from __future__ import annotations

import json
import posixpath
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

from .documents import extract_html
from .file_types import decode_text

__all__ = ["EmailText", "read_email", "read_epub", "read_notebook", "EpubText"]

#: Output kept from one notebook cell. A printed table is useful; a training log is not.
MAX_CELL_OUTPUT_CHARS = 2_000
MAX_EMAIL_HEADER_CHARS = 1_000
SIGNATURE_PICTURE_BYTES = 30_000
_ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


@dataclass(frozen=True, slots=True)
class EmailText:
    """A message's own words, and its attachments as ``(name, bytes)`` for the reader to open."""

    text: str
    subject: str = ""
    attachments: tuple[tuple[str, bytes], ...] = field(default=(), repr=False)


def _header(message: Any, name: str) -> str:
    try:
        value = message.get(name)
    except Exception:  # noqa: BLE001 - one broken header must not lose the message
        return ""
    return " ".join(str(value).split())[:MAX_EMAIL_HEADER_CHARS] if value else ""


def _part_text(part: Any) -> str:
    try:
        raw = part.get_payload(decode=True) or b""
    except Exception:  # noqa: BLE001
        return ""
    charset = (part.get_content_charset() or "").lower()
    if charset and charset not in ("us-ascii", "ascii"):
        try:
            return raw.decode(charset, "replace")
        except LookupError:
            pass
    decoded = decode_text(raw)
    return decoded.text if decoded is not None else raw.decode("utf-8", "replace")


def read_email(data: bytes) -> EmailText:
    """Sender, recipients, date, subject, the message and its attachments.

    The plain version of a message is used when there is one; otherwise the words of its HTML
    version. A forwarded message attached whole is handed back as an ``.eml`` attachment.
    """
    from email import policy
    from email.parser import BytesParser

    message = BytesParser(policy=policy.default).parsebytes(data)
    plain: list[str] = []
    rich: list[str] = []
    attachments: list[tuple[str, bytes]] = []

    def walk(part: Any, depth: int) -> None:
        kind = part.get_content_type()
        if kind == "message/rfc822":
            inner = part.get_payload()
            inner = inner[0] if isinstance(inner, list) and inner else None
            if inner is not None:
                subject = _header(inner, "Subject") or "forwarded message"
                try:
                    attachments.append((f"{subject[:80]}.eml", inner.as_bytes()))
                except Exception:  # noqa: BLE001 - a message the library cannot write back out
                    attachments.append((f"{subject[:80]}.eml", str(inner).encode("utf-8", "replace")))
            return
        if part.is_multipart() and depth < 20:
            for child in part.iter_parts() if hasattr(part, "iter_parts") else part.get_payload():
                walk(child, depth + 1)
            return
        try:
            name = part.get_filename()
        except Exception:  # noqa: BLE001
            name = None
        attached = name or part.get_content_disposition() == "attachment"
        if kind == "text/plain" and not attached:
            plain.append(_part_text(part))
        elif kind == "text/html" and not attached:
            rich.append(extract_html(_part_text(part)).text())
        elif part.get_content_disposition() == "inline" or part.get("Content-ID"):
            # A small picture inside the message is a signature's logo. A phone sends real photos
            # the same way, so a big one counts as attached.
            body = part.get_payload(decode=True) or b""
            if attached and (not kind.startswith("image/") or len(body) > SIGNATURE_PICTURE_BYTES):
                attachments.append((str(name or "attachment"), body))
        elif attached:
            attachments.append((str(name or "attachment"), part.get_payload(decode=True) or b""))

    walk(message, 0)
    body = "\n\n".join(t.strip() for t in plain if t.strip()) or "\n\n".join(t.strip() for t in rich if t.strip())
    subject = _header(message, "Subject")
    lines = [f"{label}: {value}" for label, value in (
        ("From", _header(message, "From")), ("To", _header(message, "To")), ("Cc", _header(message, "Cc")),
        ("Date", _header(message, "Date")), ("Subject", subject)) if value]
    if attachments:
        lines.append("Attachments: " + ", ".join(name for name, _ in attachments)[:MAX_EMAIL_HEADER_CHARS])
    text = "\n".join(lines) + (f"\n\n{body}" if body else "")
    return EmailText(text=text.strip(), subject=subject, attachments=tuple(attachments))


@dataclass(frozen=True, slots=True)
class EpubText:
    title: str
    #: One entry per chapter file, in reading order.
    chapters: tuple[str, ...]
    #: The book is locked to a shop's own reader.
    locked: bool = False


def read_epub(data: bytes, *, max_total_bytes: int = 50_000_000) -> EpubText:
    """An e-book's chapters in reading order, as the words on the page.

    Uses the same guarded package reader as Word files: hard limits on members and sizes, and XML
    that cannot expand or fetch anything. A book whose index cannot be read still gives its pages,
    in file order.
    """
    from .ooxml import OoxmlError, OoxmlLimits, Package

    package = Package(data, limits=OoxmlLimits(max_total_bytes=max_total_bytes))
    title, order = "", []
    try:
        container = package.tree("META-INF/container.xml")
        rootfiles = next(c for c in container.children if c.tag == "rootfiles")
        index = next(c.attr("full-path") for c in rootfiles.children if c.attr("full-path"))
        book = package.tree(index)
        folder = posixpath.dirname(index)
        places: dict[str, str] = {}
        for section in book.children:
            if section.tag == "metadata":
                title = next((" ".join(c.text.split()) for c in section.children if c.tag == "title"), "")
            elif section.tag == "manifest":
                places = {c.attr("id") or "": posixpath.normpath(posixpath.join(folder, unquote(c.attr("href") or "")))
                          for c in section.children}
            elif section.tag == "spine":
                order = [places.get(c.attr("idref") or "", "") for c in section.children]
    except (OoxmlError, StopIteration):
        order = []
    pages = [p for p in order if p and package.has(p)] or \
        [n for n in package.names() if n.lower().endswith((".xhtml", ".html", ".htm"))]
    chapters: list[str] = []
    for page in pages:
        try:
            decoded = decode_text(package.read(page))
        except OoxmlError:
            continue
        text = extract_html(decoded.text).text() if decoded is not None else ""
        if text:
            chapters.append(text)
    return EpubText(title=title, chapters=tuple(chapters),
                    locked=not chapters and package.has("META-INF/encryption.xml"))


def _joined(value: Any) -> str:
    if isinstance(value, list):
        return "".join(v if isinstance(v, str) else str(v) for v in value)
    return value if isinstance(value, str) else ""


def read_notebook(text: str) -> tuple[str, int]:
    """A notebook as its notes, code and printed results, in order, and how many cells it has.
    Pictures in the results are left out. Raises ``ValueError`` for JSON that is not a notebook."""
    notebook = json.loads(text)
    cells = notebook.get("cells") if isinstance(notebook, dict) else None
    if not isinstance(cells, list):
        raise ValueError("not a notebook")
    out: list[str] = []
    for cell in cells:
        if not isinstance(cell, dict):
            continue
        source = _joined(cell.get("source")).strip()
        if cell.get("cell_type") != "code":
            if source:
                out.append(source)
            continue
        if source:
            out.append(f"```\n{source}\n```")
        for output in cell.get("outputs") or ():
            if not isinstance(output, dict):
                continue
            shown = _joined(output.get("text")) or _joined((output.get("data") or {}).get("text/plain")
                                                           if isinstance(output.get("data"), dict) else "")
            if output.get("output_type") == "error":
                shown = f"{output.get('ename', 'Error')}: {output.get('evalue', '')}"
            shown = _ANSI.sub("", shown).strip()
            if shown:
                cut = len(shown) > MAX_CELL_OUTPUT_CHARS
                out.append(f"Result:\n{shown[:MAX_CELL_OUTPUT_CHARS]}{' …' if cut else ''}")
    return "\n\n".join(out), len(cells)
