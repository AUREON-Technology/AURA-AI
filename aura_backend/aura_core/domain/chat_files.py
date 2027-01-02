"""Files a person attached to one chat, kept in that chat's context (ADR-082).

A document attached in the chat box used to go only to Knowledge, which every chat shares and
from which a turn takes at most a couple of short passages; an image was described for one turn
and forgotten. A chat file belongs to one chat instead: its text is read once at upload, kept
until the person removes it or deletes the chat, and offered to every later turn of that chat.

Any file can be attached (ADR-095). One AURA cannot read is kept by its name and details, and the
model is told that this is all there is, so it says so instead of guessing.

Only the text is kept, never the file (ADR-080). It reaches the model the way caller evidence
does (AR-5): DATA, fenced, guarded, tainting, and never written into the chat's history, so a
file's words cannot pose as the person's own on a later turn.

Every turn has a fixed room for files (``AURA_CHAT_FILES_PROMPT_TOKENS``). :func:`fit_chat_files`
fills it: a short header per file always, small files whole, and the parts of bigger files that
best match the message. What did not fit is reported, never cut silently.

Stdlib only (ADR-001).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Mapping, Sequence

from .untrusted import MAX_UNTRUSTED_CHARS

__all__ = [
    "ChatFile", "ChatFileLimit", "FittedChatFiles", "FileReport", "MODE_WHOLE", "MODE_PARTS",
    "MODE_LEFT_OUT", "STATE_READY", "STATE_READING", "STATE_FAILED", "fit_chat_files", "chars_for_tokens",
    "file_card", "shown_details",
]

MODE_WHOLE = "whole"
MODE_PARTS = "parts"
MODE_LEFT_OUT = "left_out"

#: How far reading a file has got (ADR-095). Everything read at upload is ``ready`` at once.
STATE_READY = "ready"
STATE_READING = "reading"
STATE_FAILED = "failed"

#: The outline a big file always keeps: its first characters, so the model knows what it is.
OUTLINE_CHARS = 600
#: The most of it a table keeps instead: the totals worked out over all its rows, which no part of
#: the table could give.
MAX_OUTLINE_CHARS = MAX_UNTRUSTED_CHARS
#: Characters per token the budget assumes. Arabic and code run denser than English prose, so
#: this errs towards fewer characters than the room would hold.
CHARS_PER_TOKEN = 3

_WORD = re.compile(r"\w+", re.UNICODE)


def shown_details(details: Mapping[str, Any]) -> dict[str, Any]:
    """What a client may see of a file's details: keys that start with ``_`` are this server's own."""
    return {k: v for k, v in details.items() if not k.startswith("_")}


class ChatFileLimit(Exception):
    """A chat already holds as many files as its plan allows."""

    def __init__(self, allowed: int) -> None:
        super().__init__(f"this chat already has {allowed} files")
        self.allowed = allowed


@dataclass(frozen=True, slots=True)
class ChatFile:
    """One file's record. ``text`` is what the reader got out of it; ``bytes`` the upload's size."""

    id: str
    owner_id: str
    session_id: str
    name: str
    kind: str
    bytes: int
    status: str
    text: str
    notes: tuple[str, ...] = ()
    knowledge_document_id: str | None = None
    created_at: datetime | None = None
    #: The plan workspace whose storage the text was counted against, so removing the file gives
    #: it back to the same meter, whichever workspace the person is in by then.
    storage_workspace: str | None = None
    #: ``ready``, ``reading`` or ``failed``.
    state: str = STATE_READY
    #: What the file is and what was not read (``tasks/intake.AttachmentRead.details``).
    details: Mapping[str, Any] = field(default_factory=dict)

    @property
    def name_only(self) -> bool:
        """Kept by its name and details: there is nothing in it AURA could read."""
        return self.state != STATE_READING and not self.text.strip()

    @property
    def stored_bytes(self) -> int:
        """What the file counts against the plan's storage: its text, not the upload."""
        return len(self.text.encode("utf-8"))

    @property
    def chars(self) -> int:
        return len(self.text)

    def view(self, *, mode: str | None = None) -> dict:
        """What the API returns: everything but the text."""
        out = {
            "id": self.id,
            "name": self.name,
            "kind": self.kind,
            "bytes": self.bytes,
            "status": self.status,
            "chars": self.chars,
            "notes": list(self.notes),
            "in_knowledge": self.knowledge_document_id is not None,
            "knowledge_document_id": self.knowledge_document_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "state": self.state,
            "details": shown_details(self.details),
        }
        if mode is not None:
            out["mode"] = mode
        return out


@dataclass(frozen=True, slots=True)
class FileReport:
    id: str
    name: str
    mode: str
    chars_used: int
    #: Why a file was left out when it was not for want of room: ``reading``, ``failed`` or
    #: ``name_only``. A client that does not know it still reads ``left_out``, which is true.
    reason: str = ""

    def as_dict(self) -> dict:
        out = {"id": self.id, "name": self.name, "mode": self.mode, "chars_used": self.chars_used}
        return {**out, "reason": self.reason} if self.reason else out


@dataclass(frozen=True, slots=True)
class FittedChatFiles:
    """What one turn carries: ``entries`` as ``(id, source, text)``, each at most
    ``MAX_UNTRUSTED_CHARS``, in reading order; ``reports`` one per file, in upload order."""

    entries: tuple[tuple[str, str, str], ...] = ()
    reports: tuple[FileReport, ...] = ()
    chars_used: int = 0
    budget_chars: int = 0

    @property
    def used_share(self) -> float:
        return 0.0 if self.budget_chars <= 0 else min(1.0, self.chars_used / self.budget_chars)


def chars_for_tokens(tokens: int) -> int:
    return max(0, int(tokens)) * CHARS_PER_TOKEN


@dataclass
class _Part:
    file_index: int
    order: int
    text: str
    score: float = 0.0
    overlap: int = 0


@dataclass
class _Plan:
    mode: str = MODE_LEFT_OUT
    parts: list[_Part] = field(default_factory=list)


def _words(text: str) -> set[str]:
    return {w.casefold() for w in _WORD.findall(text) if len(w) > 2}


def _split(text: str, size: int) -> list[str]:
    """Cut ``text`` into pieces of at most ``size`` characters, at a line or space where one is
    near, so a part rarely ends inside a word."""
    text = text.strip()
    pieces: list[str] = []
    while text:
        if len(text) <= size:
            pieces.append(text)
            break
        cut = text.rfind("\n", size // 2, size)
        if cut <= 0:
            cut = text.rfind(" ", size // 2, size)
        if cut <= 0:
            cut = size
        pieces.append(text[:cut].strip())
        text = text[cut:].strip()
    return [p for p in pieces if p]


def _size(nbytes: int) -> str:
    if nbytes >= 1024 * 1024:
        return f"{nbytes / (1024 * 1024):.1f} MB"
    return f"{max(1, round(nbytes / 1024))} KB" if nbytes >= 1024 else f"{nbytes} bytes"


#: Why a file's contents are not there, said to the model so it can say it to the person.
_UNREAD = {
    "program": "it is a program, and programs are never opened",
    "password": "it is locked with a password",
    "empty": "it is empty",
    "no_text": "no text could be found in it",
    "damaged": "it is damaged or not a complete file",
    "too_large": "it unpacks to more than can be read",
    "time": "reading it took too long",
    "allowance": "today's time for listening to recordings is used up, and it can be attached again tomorrow",
}


def file_card(file: ChatFile) -> str:
    """A file AURA could not read, in one line: what is known about it, and that nothing else is."""
    label = str(file.details.get("label") or file.kind)
    why = _UNREAD.get(str(file.details.get("reason") or ""), "this type of file cannot be read here")
    claimed = str(file.details.get("claimed") or "")
    lie = f" Its name says {claimed.upper()}, but it is not one: warn the person before they open it." \
        if claimed and file.details.get("reason") == "program" else ""
    return f"{file.name} ({label}, {_size(file.bytes)}). Only its name and details are known: {why}.{lie}"


def _reason(file: ChatFile) -> str:
    if file.state in (STATE_READING, STATE_FAILED):
        return file.state if not file.text.strip() else ""
    return "name_only" if file.name_only else ""


def _header(file: ChatFile, mode: str) -> str:
    reason = _reason(file)
    if reason == STATE_READING:
        return (f"File attached to this chat: {file.name}. It is still being read, so this answer is without it. "
                "Say so if the question needs it.")
    if reason == STATE_FAILED:
        return (f"File attached to this chat: {file.name}. Reading it did not finish, so this answer is without it. "
                "Say so if the question needs it.")
    if reason:
        return f"File attached to this chat: {file_card(file)} Never guess at what is inside it."
    how = {
        MODE_WHOLE: "the whole file follows",
        MODE_PARTS: "too long to include whole: its opening and the parts that best match the "
                    "question follow",
        MODE_LEFT_OUT: "attached to this chat, but its text did not fit this turn",
    }[mode]
    note = "" if file.status == "read" else f" Reading it was incomplete ({file.status})."
    return f"File attached to this chat: {file.name} ({file.kind}, {file.chars} characters); {how}.{note}"


def fit_chat_files(
    files: Sequence[ChatFile],
    *,
    query: str,
    budget_chars: int,
    part_chars: int = MAX_UNTRUSTED_CHARS,
) -> FittedChatFiles:
    """Fill a turn's room for files.

    1. Every file gets a one-line header, so the model always knows the file is there.
    2. Newest first, a file that fits what is left goes in whole.
    3. What is left goes to the files that did not fit: each one's opening (its outline), then
       the parts across all of them that share the most words with ``query``.

    Entries come back in reading order -- files in upload order, a file's parts in its own
    order -- however they were chosen.
    """
    readable = [f for f in files if f.text.strip()]
    if not files:
        return FittedChatFiles(budget_chars=max(0, budget_chars))
    budget = max(0, int(budget_chars))
    plans = [_Plan() for _ in files]
    header_cost = sum(len(_header(f, MODE_PARTS)) for f in files)
    left = budget - header_cost

    # 2. Whole files, newest first.
    for index in sorted(range(len(files)), key=lambda i: i, reverse=True):
        file = files[index]
        if file not in readable:
            continue
        if file.chars <= left:
            plans[index].mode = MODE_WHOLE
            left -= file.chars

    # 3. Outlines, then the best-matching parts.
    rest = [i for i, f in enumerate(files) if f in readable and plans[i].mode != MODE_WHOLE]
    candidates: list[_Part] = []
    for index in rest:
        pieces = _split(files[index].text, part_chars)
        summary = files[index].details.get("summary_chars")
        size = min(MAX_OUTLINE_CHARS, max(OUTLINE_CHARS, summary if isinstance(summary, int) else 0))
        outline = _split(files[index].text, size)[0]
        if len(outline) <= left:
            plans[index].mode = MODE_PARTS
            plans[index].parts.append(_Part(index, -1, outline))
            left -= len(outline)
        for order, piece in enumerate(pieces):
            candidates.append(_Part(index, order, piece))
    wanted = _words(query)
    for part in candidates:
        overlap = len(wanted & _words(part.text))
        part.overlap = overlap
        # Overlap first; the earlier part of a file, then the newer file, breaks a tie.
        part.score = overlap - part.order * 1e-3 + part.file_index * 1e-6
    for part in sorted(candidates, key=lambda p: p.score, reverse=True):
        if left <= 0:
            break
        if part.overlap == 0 and plans[part.file_index].parts:
            continue  # nothing in common with the question: the outline already speaks for it
        if len(part.text) > left:
            continue
        plans[part.file_index].mode = MODE_PARTS
        plans[part.file_index].parts.append(part)
        left -= len(part.text)

    entries: list[tuple[str, str, str]] = []
    reports: list[FileReport] = []
    used = 0
    for index, file in enumerate(files):
        plan = plans[index]
        source = f"chat file {index + 1}"
        header = _header(file, plan.mode)
        entries.append((f"chat-file-{file.id[:12]}-h", source, header[:MAX_UNTRUSTED_CHARS]))
        file_used = 0
        if plan.mode == MODE_WHOLE:
            for n, piece in enumerate(_split(file.text, part_chars)):
                entries.append((f"chat-file-{file.id[:12]}-{n}", source, piece))
                file_used += len(piece)
        elif plan.mode == MODE_PARTS:
            seen: set[int] = set()
            outline = [p for p in plan.parts if p.order == -1]
            for part in outline + sorted((p for p in plan.parts if p.order >= 0), key=lambda p: p.order):
                if part.order in seen:
                    continue
                seen.add(part.order)
                label = "opening" if part.order == -1 else f"part {part.order + 1}"
                entries.append((f"chat-file-{file.id[:12]}-p{part.order + 1}", f"{source} {label}", part.text))
                file_used += len(part.text)
        used += file_used + len(header)
        reports.append(FileReport(id=file.id, name=file.name, mode=plan.mode, chars_used=file_used,
                                  reason=_reason(file)))
    return FittedChatFiles(
        entries=tuple(entries), reports=tuple(reports), chars_used=used, budget_chars=budget,
    )

