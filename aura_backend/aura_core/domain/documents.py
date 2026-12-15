"""The shape of a document the agent writes, before and after it becomes a PDF (ADR-074). Stdlib only.

A document is a short list of blocks, each made of styled runs of text. This is the whole of what
the renderer accepts: no HTML, no images, no raw PDF operators. Anything the agent writes that is
not one of these shapes is shown as plain text or refused by the parser, never passed through.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = [
    "Block",
    "CodeBlock",
    "Heading",
    "ListItem",
    "Paragraph",
    "Quote",
    "RenderLimits",
    "RenderedDocument",
    "Rule",
    "Span",
    "Table",
]


@dataclass(frozen=True, slots=True)
class Span:
    """A run of text with one style. ``code`` runs are never reordered or joined."""

    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False


@dataclass(frozen=True, slots=True)
class Heading:
    level: int  # 1 to 3; deeper Markdown levels arrive as 3
    spans: tuple[Span, ...]


@dataclass(frozen=True, slots=True)
class Paragraph:
    spans: tuple[Span, ...]


@dataclass(frozen=True, slots=True)
class ListItem:
    spans: tuple[Span, ...]
    depth: int  # 0 or 1: lists nest to two levels, deeper items are flattened onto the second
    marker: str  # the bullet, or the number with its full stop: "3."


@dataclass(frozen=True, slots=True)
class Table:
    header: tuple[tuple[Span, ...], ...]
    rows: tuple[tuple[tuple[Span, ...], ...], ...]


@dataclass(frozen=True, slots=True)
class Quote:
    spans: tuple[Span, ...]


@dataclass(frozen=True, slots=True)
class CodeBlock:
    text: str


@dataclass(frozen=True, slots=True)
class Rule:
    pass


Block = Heading | Paragraph | ListItem | Table | Quote | CodeBlock | Rule


@dataclass(frozen=True, slots=True)
class RenderLimits:
    """What bounds one render: the work it may do, so a hostile input cannot hold a worker."""

    max_pages: int = 100
    timeout_s: float = 45.0


@dataclass(frozen=True, slots=True)
class RenderedDocument:
    data: bytes
    page_count: int
    #: ``ar`` or ``en``: what the page direction was decided from.
    language: str
    #: Characters the bundled font cannot draw. Each was replaced by a visible ``?``.
    unsupported_chars: int = 0
