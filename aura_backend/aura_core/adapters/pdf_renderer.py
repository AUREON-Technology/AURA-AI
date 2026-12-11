"""Blocks to a PDF with fpdf2 and HarfBuzz, in Arabic and English (``create_pdf``, ADR-074).

The one place the ``fpdf`` package is named; it is imported inside :meth:`FpdfDocumentRenderer.render`
so importing this module (and building the container) costs nothing. A render is synchronous CPU
work that never opens a socket, reads a file other than its two bundled fonts, or writes anywhere:
the bytes come back to the caller.

What the page looks like is fixed, on purpose: A4, 20 mm margins, Cairo Regular and Bold (SIL OFL,
``fonts/OFL.txt``) for everything but code. The agent chooses words, not appearance.

Direction is decided per paragraph from its first strong character (``R``/``AL`` mean right to
left), and the document's language is the tie-break for text with none (a lone number). HarfBuzz
shapes the letters; fpdf2 runs the bidirectional algorithm over each line, so English words,
numbers and addresses inside an Arabic sentence stay in order.

Known limits, each one listed rather than hidden:

* Cairo has no italic, so italic is drawn upright. Bold is real.
* A character Cairo cannot draw (most emoji, CJK, Cyrillic) is replaced by ``?`` and counted in
  :attr:`RenderedDocument.unsupported_chars`; it is never dropped silently.
* Inline code is drawn in the body font; only fenced code blocks use a monospaced face, and only when
  they are Latin-1 text. Arabic inside code is shaped in the body font so it stays readable; a code
  line that starts with Arabic takes a right-to-left base direction, so its runs read in Arabic
  order (the panel itself stays left aligned). Forcing the direction was tried and is worse.
* Nothing here has been looked at by a person who reads Arabic. See
  ``docs/module-readiness/pdf-generation/agent-documents/2026-12-10/06-arabic-renderer-spike.md``.
"""

from __future__ import annotations

import asyncio
import re
import time
import unicodedata
from pathlib import Path
from typing import Any, Iterator, Sequence

from ..domain.documents import (
    Block,
    CodeBlock,
    Heading,
    ListItem,
    Paragraph,
    Quote,
    RenderedDocument,
    RenderLimits,
    Rule,
    Span,
    Table,
)
from ..ports.document_rendering import DocumentRenderError, DocumentTooLongError

__all__ = ["FpdfDocumentRenderer"]

_FONT_DIR = Path(__file__).resolve().parent / "fonts"
_FAMILY = "Cairo"

_MARGIN_MM = 20.0
_BODY_PT = 11.0
_LINE_MM = 6.4
_HEADING = {1: (20.0, 10.0), 2: (15.5, 8.0), 3: (12.5, 7.0)}  # (points, line height in mm)

#: fpdf2's Markdown mode treats these pairs as style switches and has no escape for them. A literal
#: pair in the agent's text is broken with a no-break space (drawn as a space) or, for ``--``,
#: written as the en dash it almost always stands for.
_BOLD_PAIR = re.compile(r"\*\*")
_ITALIC_PAIR = re.compile(r"__")
_DASH_PAIR = re.compile(r"-{2}")

#: Format characters that reorder text on their own (embeddings, overrides). Dropped: the renderer
#: decides direction itself, and an agent should not be able to mirror a line.
#: Cairo draws some Arabic letter pairs as one glyph through the ``rlig`` feature. fpdf2 records such
#: a glyph in the PDF's text map as two characters, and ``pdfium`` (Chrome, many viewers) and
#: ``poppler`` read those back in the wrong order, so a copied or searched word came out as
#: "المرشوع" for "المشروع" and "تجرييب" for "تجريبي". Measured on the fixtures in
#: ``tests/unit/test_pdf_renderer.py``: with ``rlig`` off every word extracts correctly in both and
#: the page looks the same (letters still join; the font's own contextual forms still apply).
_SHAPING_FEATURES = {"rlig": False}

_BIDI_OVERRIDES = frozenset("‪‫‬‭‮⁦⁧⁨⁩")


def _first_strong_rtl(text: str, default: bool) -> bool:
    for ch in text:
        kind = unicodedata.bidirectional(ch)
        if kind in ("R", "AL"):
            return True
        if kind == "L":
            return False
    return default


def _texts(title: str, blocks: Sequence[Block]) -> Iterator[str]:
    """Every string that will be drawn, once each."""
    yield title
    for block in blocks:
        if isinstance(block, CodeBlock):
            yield block.text
        elif isinstance(block, Table):
            for cell in block.header:
                yield "".join(s.text for s in cell)
            for row in block.rows:
                for cell in row:
                    yield "".join(s.text for s in cell)
        elif not isinstance(block, Rule):
            for span in block.spans:
                yield span.text


class FpdfDocumentRenderer:
    """``DocumentRenderer`` (``ports/document_rendering.py``) over fpdf2."""

    def __init__(self, font_dir: Path | None = None) -> None:
        self._font_dir = font_dir or _FONT_DIR
        self._cmap: frozenset[int] | None = None

    # -- glyph coverage ------------------------------------------------------------------------

    def _glyphs(self) -> frozenset[int]:
        if self._cmap is None:
            from fontTools.ttLib import TTFont  # a dependency of fpdf2

            font = TTFont(str(self._font_dir / "Cairo-Regular.ttf"), lazy=True)
            self._cmap = frozenset(font["cmap"].getBestCmap())
        return self._cmap

    def _clean(self, text: str, counter: list[int] | None = None) -> str:
        """The text with every character the font cannot draw replaced by ``?``. ``counter[0]`` is
        raised by how many were replaced; pass one only where each text is cleaned exactly once."""
        glyphs = self._glyphs()
        out: list[str] = []
        for ch in text:
            code = ord(ch)
            if code in glyphs or ch in ("\n", "\t"):
                out.append(ch)
                continue
            category = unicodedata.category(ch)
            if ch in _BIDI_OVERRIDES or category in ("Cf", "Cc", "Cs", "Co", "Cn"):
                # Controls and invisible format marks have nothing to draw; they are not "lost text".
                if ch in ("\r", "\x0b", "\x0c"):
                    out.append(" ")
                continue
            if category in ("Zs", "Zl", "Zp"):
                out.append(" ")
                continue
            out.append("?")
            if counter is not None:
                counter[0] += 1
        return "".join(out)

    def _count_unsupported(self, title: str, blocks: Sequence[Block]) -> int:
        counter = [0]
        for text in _texts(title, blocks):
            self._clean(text, counter)
        return counter[0]

    # -- the render ----------------------------------------------------------------------------

    async def render(
        self, title: str, blocks: Sequence[Block], language: str, limits: RenderLimits
    ) -> RenderedDocument:
        # Off the event loop: it is CPU work, and its own page cap and deadline bound it.
        return await asyncio.to_thread(self.render_blocking, title, blocks, language, limits)

    def render_blocking(
        self, title: str, blocks: Sequence[Block], language: str, limits: RenderLimits
    ) -> RenderedDocument:
        try:
            return self._render(title, blocks, language, limits)
        except DocumentRenderError:
            raise
        except Exception as exc:  # fpdf2 and fontTools raise many types; callers need one
            raise DocumentRenderError(f"the PDF could not be produced ({type(exc).__name__})") from exc

    def _render(
        self, title: str, blocks: Sequence[Block], language: str, limits: RenderLimits
    ) -> RenderedDocument:
        from fpdf import FPDF  # lazy: vendor SDKs are never imported at module scope (ADR-001)
        from fpdf.fonts import FontFace

        deadline = time.monotonic() + limits.timeout_s
        doc_rtl = language == "ar"
        max_pages = limits.max_pages

        class _Pdf(FPDF):  # the cap is enforced where a page is added, so a runaway stops early
            def add_page(self, *args: Any, **kwargs: Any) -> None:
                if self.page >= max_pages:
                    raise DocumentTooLongError(f"the document would be more than {max_pages} pages")
                if time.monotonic() > deadline:
                    raise DocumentRenderError("the render took too long")
                super().add_page(*args, **kwargs)

        pdf = _Pdf(orientation="P", unit="mm", format="A4")
        pdf.set_margins(_MARGIN_MM, _MARGIN_MM, _MARGIN_MM)
        pdf.set_auto_page_break(auto=True, margin=_MARGIN_MM)
        regular, bold = str(self._font_dir / "Cairo-Regular.ttf"), str(self._font_dir / "Cairo-Bold.ttf")
        pdf.add_font(_FAMILY, "", regular)
        pdf.add_font(_FAMILY, "B", bold)
        # Cairo ships no italic: map the italic styles onto upright ones so Markdown italics draw
        # (upright) instead of failing.
        pdf.add_font(_FAMILY, "I", regular)
        pdf.add_font(_FAMILY, "BI", bold)
        pdf.set_text_shaping(True, features=_SHAPING_FEATURES)
        pdf.set_title(self._clean(title))
        pdf.set_creator("AURA")
        pdf.set_lang(language)
        pdf.add_page()

        clean = self._clean

        def markup(spans: Sequence[Span]) -> str:
            parts: list[str] = []
            for span in spans:
                text = clean(span.text)
                if not text:
                    continue
                text = _BOLD_PAIR.sub("* *", text)
                text = _ITALIC_PAIR.sub("_ _", text)
                text = _DASH_PAIR.sub("–", text)
                if span.bold and not span.code:
                    text = f"**{text}**"
                if span.italic and not span.code:
                    text = f"__{text}__"
                parts.append(text)
            return "".join(parts)

        def plain(spans: Sequence[Span]) -> str:
            return clean("".join(s.text for s in spans))

        def body(size: float = _BODY_PT, style: str = "") -> None:
            pdf.set_font(_FAMILY, style, size)
            pdf.set_text_color(25, 25, 25)

        def write(spans: Sequence[Span], *, line: float, x: float, width: float, rtl: bool) -> None:
            text = markup(spans)
            if not text.strip():
                return
            pdf.set_x(x)
            pdf.multi_cell(width, line, text, align="R" if rtl else "L", markdown=True,
                           new_x="LMARGIN", new_y="NEXT")

        def check_time() -> None:
            if time.monotonic() > deadline:
                raise DocumentRenderError("the render took too long")

        # The title, once, at the top of the first page.
        title_text = clean(title)
        title_rtl = _first_strong_rtl(title_text, doc_rtl)
        pdf.set_font(_FAMILY, "B", 22)
        pdf.set_text_color(15, 15, 15)
        pdf.multi_cell(0, 11, title_text, align="R" if title_rtl else "L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(1.5)
        pdf.set_draw_color(190, 190, 190)
        pdf.set_line_width(0.3)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(5)

        epw = pdf.epw
        for block in blocks:
            check_time()
            if isinstance(block, Heading):
                size, line = _HEADING[block.level]
                text = plain(block.spans)
                rtl = _first_strong_rtl(text, doc_rtl)
                pdf.ln(2.5)
                if pdf.get_y() + line * 3 > pdf.page_break_trigger:
                    pdf.add_page()  # a heading is not left alone at the foot of a page
                pdf.set_font(_FAMILY, "B", size)
                pdf.set_text_color(15, 15, 15)
                pdf.set_x(pdf.l_margin)
                pdf.multi_cell(epw, line, text, align="R" if rtl else "L", new_x="LMARGIN", new_y="NEXT")
                pdf.ln(1.5)
            elif isinstance(block, Paragraph):
                rtl = _first_strong_rtl(plain(block.spans), doc_rtl)
                body()
                write(block.spans, line=_LINE_MM, x=pdf.l_margin, width=epw, rtl=rtl)
                pdf.ln(2.2)
            elif isinstance(block, ListItem):
                rtl = _first_strong_rtl(plain(block.spans), doc_rtl)
                body()
                indent = 6.0 + 7.0 * block.depth
                marker_w = 8.0 if block.marker == "•" else 10.0
                y = pdf.get_y()
                if pdf.will_page_break(_LINE_MM):
                    pdf.add_page()
                    y = pdf.get_y()
                if rtl:
                    pdf.set_xy(pdf.w - pdf.r_margin - indent - marker_w, y)
                    pdf.cell(marker_w, _LINE_MM, block.marker, align="R")
                    text_x, text_w = pdf.l_margin, epw - indent - marker_w
                else:
                    pdf.set_xy(pdf.l_margin + indent, y)
                    pdf.cell(marker_w, _LINE_MM, block.marker, align="L")
                    text_x, text_w = pdf.l_margin + indent + marker_w, epw - indent - marker_w
                pdf.set_y(y)
                write(block.spans, line=_LINE_MM, x=text_x, width=text_w, rtl=rtl)
                pdf.ln(0.8)
            elif isinstance(block, Quote):
                rtl = _first_strong_rtl(plain(block.spans), doc_rtl)
                pdf.set_font(_FAMILY, "", _BODY_PT)
                pdf.set_text_color(85, 85, 85)
                page, y0 = pdf.page, pdf.get_y()
                gutter = 7.0
                x = pdf.l_margin if rtl else pdf.l_margin + gutter
                write(block.spans, line=_LINE_MM, x=x, width=epw - gutter, rtl=rtl)
                if pdf.page == page:  # a bar across a page break would mislead; skip it then
                    bar_x = pdf.w - pdf.r_margin - 1.0 if rtl else pdf.l_margin + 1.0
                    pdf.set_draw_color(170, 170, 170)
                    pdf.set_line_width(0.8)
                    pdf.line(bar_x, y0 + 0.5, bar_x, pdf.get_y() - 0.5)
                pdf.ln(2.2)
            elif isinstance(block, CodeBlock):
                self._code(pdf, clean(block.text), epw)
            elif isinstance(block, Rule):
                pdf.ln(2)
                pdf.set_draw_color(190, 190, 190)
                pdf.set_line_width(0.3)
                pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
                pdf.ln(4)
            elif isinstance(block, Table):
                pdf.ln(2.5)
                body(10.0)
                self._table(pdf, block, doc_rtl, plain, FontFace)
                pdf.ln(3)

        data = bytes(pdf.output())
        return RenderedDocument(
            data=data, page_count=pdf.page, language=language,
            unsupported_chars=self._count_unsupported(title, blocks),
        )

    # -- pieces --------------------------------------------------------------------------------

    @staticmethod
    def _code(pdf: Any, text: str, width: float) -> None:
        """Fenced code: always left to right and left aligned, on a grey panel. Text that fits
        Latin-1 is set in Courier, monospaced and unshaped. Anything else (Arabic in a comment or a
        string) is set in the body font with shaping on: unshaped Arabic prints reversed and
        unjoined, which is not "as typed" in any sense a reader would recognise."""
        text = text.replace("\t", "    ")
        if not text.strip():
            return
        try:
            text.encode("latin-1")
            latin = True
        except UnicodeEncodeError:
            latin = False
        if latin:
            pdf.set_text_shaping(False)
        try:
            pdf.set_font("Courier" if latin else _FAMILY, "", 9.5)
            pdf.set_text_color(30, 30, 30)
            pdf.set_fill_color(243, 243, 245)
            pdf.set_x(pdf.l_margin)
            pdf.multi_cell(width, 5.2, text, align="L", fill=True, padding=2.2,
                           new_x="LMARGIN", new_y="NEXT")
        finally:
            if latin:
                pdf.set_text_shaping(True, features=_SHAPING_FEATURES)
        pdf.ln(2.5)

    @staticmethod
    def _table(pdf: Any, table: Table, doc_rtl: bool, plain: Any, face: Any) -> None:
        columns = len(table.header)
        sample = " ".join(plain(c) for c in table.header) + " " + " ".join(
            plain(c) for row in table.rows for c in row
        )
        rtl = _first_strong_rtl(sample, doc_rtl)
        # Relative widths from what each column holds (clamped, so one long cell cannot starve the
        # others); a cell wider than its column wraps, it is never clipped.
        weights = []
        for index in range(columns):
            longest = max(
                [len(plain(table.header[index]))] + [len(plain(row[index])) for row in table.rows]
            )
            weights.append(float(min(max(longest, 6), 40)))
        header = [plain(c) for c in table.header]
        rows = [[plain(c) for c in row] for row in table.rows]
        if rtl:  # the first column sits on the right
            weights.reverse()
            header.reverse()
            rows = [list(reversed(r)) for r in rows]
        pdf.set_x(pdf.l_margin)
        with pdf.table(
            col_widths=tuple(weights),
            line_height=6.0,
            padding=1.6,
            text_align="RIGHT" if rtl else "LEFT",
            headings_style=face(emphasis="BOLD", fill_color=(236, 236, 240)),
            borders_layout="HORIZONTAL_LINES",
        ) as t:
            head = t.row()
            for cell in header:
                head.cell(cell)
            for row in rows:
                out = t.row()
                for cell in row:
                    out.cell(cell)
