"""Ports for made files, images and videos (ADR-084). Stdlib only (ADR-001).

Three seams, each with an in-memory or built-in adapter so the default test suite needs no service:

* :class:`FileRenderer` -- documents, sheets and charts from structured content. Built-in renderers
  (``adapters/media_renderers.py``), run in-process or on the ``render`` Celery queue.
* :class:`ImageGenerator` -- pictures from a prompt, with the prompt checked first (ADR-084's pinned
  Cloudflare exception; a fake in tests).
* :class:`SandboxMediaRunner` -- code the model writes, run in the person's sandbox, handing back the
  files it wrote under ``/out`` (custom-code files and made videos).
"""

from __future__ import annotations

from typing import Any, Mapping, Protocol, Sequence

from ..domain.media import ChartSpec, DiagramSpec, ImageRequest, RenderedFile, SafetyVerdict, SheetSpec, VideoSpec

__all__ = ["FileRenderer", "ImageGenerator", "SandboxMediaRunner", "SandboxOutput"]


class FileRenderer(Protocol):
    async def render_document(self, fmt: str, title: str, markdown: str, language: str) -> RenderedFile:
        """``fmt`` is ``pdf`` or ``docx``; ``language`` is ``ar`` or ``en``. Raises ``ValidationError``
        for content it cannot lay out and ``ToolExecutionError`` when rendering fails."""
        ...

    async def render_sheets(self, fmt: str, title: str, sheets: Sequence[SheetSpec], language: str) -> RenderedFile:
        """``fmt`` is ``xlsx`` or ``csv`` (CSV writes the first sheet)."""
        ...

    async def render_chart(self, spec: ChartSpec) -> RenderedFile:
        """A PNG chart with a preview."""
        ...

    async def render_diagram(self, spec: DiagramSpec) -> RenderedFile:
        """A PNG workflow diagram (steps top to bottom, loops back) with a preview."""
        ...

    async def thumbnail(self, data: bytes, media_type: str) -> bytes | None:
        """A PNG preview of an image, or ``None`` for anything it cannot draw."""
        ...


class ImageGenerator(Protocol):
    async def check_prompt(self, prompt: str) -> SafetyVerdict:
        """Whether the prompt may be drawn. Raises on a failed check: no verdict means no image."""
        ...

    async def generate(self, request: ImageRequest) -> RenderedFile:
        """One picture (PNG or JPEG bytes) for an already checked prompt."""
        ...


class SandboxOutput(Protocol):
    name: str
    data: bytes


class SandboxMediaRunner(Protocol):
    async def available(self, user_id: str) -> bool:
        """Whether this person has a sandbox that can run code now (enabled, entitled, hours left)."""
        ...

    async def run_python(
        self, user_id: str, script: str, *, files: Mapping[str, bytes] | None = None, timeout_s: float,
    ) -> Sequence[Any]:
        """Run ``script`` with Python 3 in the person's sandbox, with ``files`` written beside it, and
        hand back each regular file it wrote directly under ``out/`` (name and bytes), newest
        bounded by the adapter's limits. Raises ``ToolExecutionError`` when the run fails, with the
        last lines of its error output."""
        ...

    async def render_video(self, user_id: str, spec: VideoSpec, *, timeout_s: float) -> RenderedFile:
        """A made MP4 (H.264, 720p) from ``spec``, rendered with ffmpeg in the person's sandbox."""
        ...
