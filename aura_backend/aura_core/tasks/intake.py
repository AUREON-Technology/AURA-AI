"""Reading a project attachment of any type (owner decision D-5, audit COMP-006, ADR-064).

"All types and formats" cannot mean that every binary is understood, so it means this:

* everything the platform already reads is read in full -- PDF (OCR where an engine is configured),
  Word, PowerPoint, Excel, and any text: Markdown, code, JSON, YAML, CSV, HTML ...
  (``tools/open/_input.read_source_bytes``, the same reader the GitHub file tool uses);
* a ZIP is opened one level deep, within limits, each member read the same way and labelled;
* everything else -- images, audio, video, executables, nested archives -- is **accepted and
  named, with its contents reported unreadable**, never guessed and never silently dropped.

Nothing here stores anything or calls a model; it turns bytes into text and an honest status.
"""

from __future__ import annotations

import io
import posixpath
import zipfile
from dataclasses import dataclass, field

__all__ = ["AttachmentRead", "MemberRead", "ZIP_LIMITS", "read_attachment"]

#: What a ZIP may expand to (ADR-064). Over a limit, reading stops and says so.
ZIP_LIMITS = {"max_members": 100, "max_total_bytes": 50_000_000, "max_member_bytes": 25_000_000}


@dataclass(frozen=True, slots=True)
class MemberRead:
    name: str
    status: str  # "read" | "partly_read" | "unreadable"
    kind: str
    note: str = ""


@dataclass(frozen=True, slots=True)
class AttachmentRead:
    """``status``: ``read`` (all of it), ``partly_read`` (some pages or members could not be read),
    or ``unreadable`` (attached, but its contents are not text this platform can read)."""

    kind: str
    status: str
    text: str = ""
    notes: tuple[str, ...] = ()
    members: tuple[MemberRead, ...] = field(default_factory=tuple)


def _is_zip(data: bytes) -> bool:
    return data[:4] == b"PK\x03\x04"


def _read_single(name: str, data: bytes) -> AttachmentRead:
    """One non-archive file, through the shared source reader."""
    from ..tools.open._input import SourceReadError, read_source_bytes

    try:
        read = read_source_bytes(data, name=name)
    except SourceReadError as exc:
        return AttachmentRead(kind="binary", status="unreadable",
                              notes=(f"{name}: attached, but its contents are not readable text ({exc})",))
    except Exception as exc:  # a malformed document must not fail the upload
        return AttachmentRead(kind="binary", status="unreadable",
                              notes=(f"{name}: attached, but it could not be read ({type(exc).__name__})",))
    notes = list(read.notes)
    if read.ocr_note:
        notes.append(read.ocr_note)
    partly = bool(read.unreadable_pages)
    if partly:
        notes.append(f"{name}: {len(read.unreadable_pages)} page(s) could not be read")
    if not read.text.strip():
        return AttachmentRead(kind=read.kind, status="unreadable",
                              notes=(*notes, f"{name}: no text could be read from it"))
    return AttachmentRead(kind=read.kind, status="partly_read" if partly else "read",
                          text=read.text, notes=tuple(notes))


def _safe_member_name(raw: str) -> str:
    """A relative path with no ``..``, no leading ``/``, no drive letter: never escapes."""
    parts = [p for p in raw.replace("\\", "/").split("/") if p not in ("", ".", "..")]
    if parts and len(parts[0]) == 2 and parts[0][1] == ":":
        parts = parts[1:]
    return posixpath.join(*parts) if parts else ""


def _read_zip(name: str, data: bytes) -> AttachmentRead:
    from ..tools.open._input import _office_kind

    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
        infos = [i for i in archive.infolist() if not i.is_dir()]
    except (zipfile.BadZipFile, OSError, ValueError) as exc:
        return AttachmentRead(kind="zip", status="unreadable",
                              notes=(f"{name}: not a readable ZIP archive ({type(exc).__name__})",))
    members: list[MemberRead] = []
    sections: list[str] = []
    notes: list[str] = []
    total = 0
    with archive:
        for index, info in enumerate(infos):
            if index >= ZIP_LIMITS["max_members"]:
                notes.append(f"{name}: only the first {ZIP_LIMITS['max_members']} files were read "
                             f"(the archive has {len(infos)}); the member limit was reached")
                break
            member = _safe_member_name(info.filename)
            if not member:
                continue
            if info.file_size > ZIP_LIMITS["max_member_bytes"]:
                members.append(MemberRead(member, "unreadable", "binary", "larger than the member limit"))
                continue
            remaining = ZIP_LIMITS["max_total_bytes"] - total
            if remaining <= 0:
                notes.append(f"{name}: reading stopped at the {ZIP_LIMITS['max_total_bytes'] // 1_000_000} MB "
                             "limit for an archive's expanded size")
                break
            try:
                with archive.open(info) as handle:
                    # Read no more than is allowed, whatever the header claims (a ZIP bomb lies).
                    body = handle.read(min(remaining, ZIP_LIMITS["max_member_bytes"]) + 1)
            except Exception as exc:
                members.append(MemberRead(member, "unreadable", "binary", type(exc).__name__))
                continue
            if len(body) > min(remaining, ZIP_LIMITS["max_member_bytes"]):
                notes.append(f"{name}: reading stopped at the {ZIP_LIMITS['max_total_bytes'] // 1_000_000} MB "
                             "limit for an archive's expanded size")
                break
            total += len(body)
            if (_is_zip(body) and not _office_kind(body)) or member.lower().endswith(
                (".zip", ".tar", ".gz", ".tgz", ".7z", ".rar")
            ):
                members.append(MemberRead(member, "unreadable", "archive", "nested archive, not opened"))
                continue
            read = _read_single(member, body)
            members.append(MemberRead(member, read.status, read.kind, "; ".join(read.notes)[:300]))
            if read.text:
                sections.append(f"== {member} ==\n{read.text}")
    readable = [m for m in members if m.status != "unreadable"]
    unreadable = [m.name for m in members if m.status == "unreadable"]
    if unreadable:
        notes.append(f"{name}: attached but not readable: {', '.join(unreadable[:20])}"
                     + (f" and {len(unreadable) - 20} more" if len(unreadable) > 20 else ""))
    if not readable:
        status = "unreadable"
    elif unreadable or notes or any(m.status == "partly_read" for m in members):
        status = "partly_read"
    else:
        status = "read"
    return AttachmentRead(kind="zip", status=status, text="\n\n".join(sections),
                          notes=tuple(notes), members=tuple(members))


def read_attachment(name: str, data: bytes) -> AttachmentRead:
    """Read one attachment as far as this platform can. Never raises for a bad file."""
    from ..tools.open._input import _office_kind

    if _is_zip(data) and not _office_kind(data):
        return _read_zip(name, data)
    return _read_single(name, data)
