"""Turning blocks into a PDF (ADR-074). Stdlib only (ADR-001).

A render is CPU work that never touches the network or the filesystem for anything but its own
bundled fonts. The adapter runs it off the event loop, so a caller simply awaits it.
"""

from __future__ import annotations

from typing import Protocol, Sequence

from ..domain.documents import Block, RenderedDocument, RenderLimits

__all__ = ["DocumentRenderer", "DocumentRenderError", "DocumentTooLongError"]


class DocumentRenderError(Exception):
    """The PDF could not be produced (a font problem, the time limit, an internal fault)."""


class DocumentTooLongError(DocumentRenderError):
    """The document would run past the page limit. Nothing was produced."""


class DocumentRenderer(Protocol):
    async def render(
        self, title: str, blocks: Sequence[Block], language: str, limits: RenderLimits
    ) -> RenderedDocument:
        """``language`` is ``ar`` or ``en`` and sets the page direction for text that carries no
        strong direction of its own. Raises :class:`DocumentRenderError`."""
        ...
