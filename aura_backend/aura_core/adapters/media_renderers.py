"""Built-in renderers for made files (ADR-084): Word and Excel written as OOXML with the standard
library, CSV and Markdown as text, PDFs through the existing fpdf2 renderer (ADR-074), and charts
drawn with Pillow.

No new dependency: ``zipfile`` writes the Office files, Pillow (already pinned) draws charts and
thumbnails, and the bundled Cairo fonts cover Latin and Arabic. Pillow's raqm layout engine shapes
Arabic and runs it right to left.

Nothing here runs anything from the content: Markdown is parsed into blocks by
``text/markdown_blocks``, every string is XML-escaped (and stripped of characters XML cannot hold),
and a chart is drawn from numbers and labels only. CPU work runs off the event loop.
"""

from __future__ import annotations

import asyncio
import csv
import io
import re
import zipfile
from pathlib import Path
from typing import Any, Sequence
from xml.sax.saxutils import escape

from ..domain.documents import (
    Block,
    CodeBlock,
    Heading,
    ListItem,
    Paragraph,
    Quote,
    RenderLimits,
    Rule,
    Span,
    Table,
)
from ..domain.errors import ToolExecutionError, ValidationError
from ..domain.generated_documents import (
    CSV_MEDIA_TYPE,
    DOCX_MEDIA_TYPE,
    JPEG_MEDIA_TYPE,
    MAX_PREVIEW_BYTES,
    PDF_MEDIA_TYPE,
    PNG_MEDIA_TYPE,
    WEBP_MEDIA_TYPE,
    XLSX_MEDIA_TYPE,
)
from ..domain.media import ChartSpec, DiagramSpec, RenderedFile, SheetSpec
from ..ports.document_rendering import DocumentRenderError, DocumentTooLongError
from ..text.markdown_blocks import UnsupportedElementError, detect_language, parse_markdown

__all__ = ["BuiltinFileRenderer", "build_docx", "build_xlsx", "draw_chart", "make_thumbnail"]

_FONT_DIR = Path(__file__).resolve().parent / "fonts"
_ARABIC = re.compile(r"[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]")
#: Characters XML 1.0 cannot carry at all; dropped rather than escaped.
_XML_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_PREVIEW_EDGE = 512


def _x(text: Any) -> str:
    return escape(_XML_ILLEGAL.sub("", str(text)), {'"': "&quot;"})


def _is_rtl(text: str) -> bool:
    return bool(_ARABIC.search(text))


# --------------------------------------------------------------------------------------------
# Word (.docx)
# --------------------------------------------------------------------------------------------

_DOCX_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    '<Override PartName="/word/styles.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
    '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
    '</Types>'
)
_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="{target}"/>'
    '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" '
    'Target="docProps/core.xml"/>'
    '</Relationships>'
)
_DOCX_DOC_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
    'Target="styles.xml"/>'
    '</Relationships>'
)
_W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
_DOCX_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    f'<w:styles {_W}>'
    '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Cairo" w:hAnsi="Cairo" w:cs="Cairo" w:eastAsia="Cairo"/>'
    '<w:sz w:val="22"/><w:szCs w:val="22"/></w:rPr></w:rPrDefault>'
    '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
    '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
    '<w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/>'
    '<w:rPr><w:b/><w:sz w:val="40"/><w:szCs w:val="40"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:spacing w:before="240"/><w:outlineLvl w:val="0"/></w:pPr>'
    '<w:rPr><w:b/><w:sz w:val="32"/><w:szCs w:val="32"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading2"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:spacing w:before="200"/><w:outlineLvl w:val="1"/></w:pPr>'
    '<w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Heading3"><w:name w:val="heading 3"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:keepNext/><w:outlineLvl w:val="2"/></w:pPr>'
    '<w:rPr><w:b/><w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Quote"><w:name w:val="Quote"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:ind w:left="567" w:right="567"/></w:pPr><w:rPr><w:i/></w:rPr></w:style>'
    '<w:style w:type="paragraph" w:styleId="Code"><w:name w:val="Code"/><w:basedOn w:val="Normal"/>'
    '<w:pPr><w:spacing w:after="0"/></w:pPr>'
    '<w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/><w:sz w:val="20"/></w:rPr></w:style>'
    '</w:styles>'
)


def _core_props(title: str, language: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
        'xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:title>{_x(title)}</dc:title><dc:creator>AURA</dc:creator><dc:language>{_x(language)}</dc:language>'
        '</cp:coreProperties>'
    )


def _runs(spans: Sequence[Span], rtl: bool) -> str:
    out: list[str] = []
    for span in spans:
        props = []
        if span.bold:
            props.append("<w:b/><w:bCs/>")
        if span.italic:
            props.append("<w:i/><w:iCs/>")
        if span.code:
            props.append('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas" w:cs="Consolas"/>')
        if rtl and not span.code:
            props.append("<w:rtl/>")
        rpr = f"<w:rPr>{''.join(props)}</w:rPr>" if props else ""
        out.append(f'<w:r>{rpr}<w:t xml:space="preserve">{_x(span.text)}</w:t></w:r>')
    return "".join(out)


def _para(spans: Sequence[Span], rtl: bool, style: str | None = None, extra_ppr: str = "") -> str:
    ppr = ""
    parts = []
    if style:
        parts.append(f'<w:pStyle w:val="{style}"/>')
    if rtl:
        parts.append("<w:bidi/>")
    parts.append(extra_ppr)
    if any(parts):
        ppr = f"<w:pPr>{''.join(parts)}</w:pPr>"
    return f"<w:p>{ppr}{_runs(spans, rtl)}</w:p>"


def _cell_text(spans: Sequence[Span]) -> str:
    return "".join(s.text for s in spans)


def build_docx(title: str, blocks: Sequence[Block], language: str) -> bytes:
    """A Word document from parsed Markdown blocks. Right to left throughout when ``language`` is ``ar``."""
    doc_rtl = language == "ar"
    body: list[str] = [_para((Span(title, bold=True),), doc_rtl or _is_rtl(title), "Title")]
    for block in blocks:
        if isinstance(block, Heading):
            rtl = doc_rtl or _is_rtl(_cell_text(block.spans))
            body.append(_para(block.spans, rtl, f"Heading{min(max(block.level, 1), 3)}"))
        elif isinstance(block, Paragraph):
            body.append(_para(block.spans, doc_rtl or _is_rtl(_cell_text(block.spans))))
        elif isinstance(block, ListItem):
            rtl = doc_rtl or _is_rtl(_cell_text(block.spans))
            indent = 360 + 360 * block.depth
            side = "right" if rtl else "left"
            marker = (Span(f"{block.marker} "),)
            body.append(_para(marker + tuple(block.spans), rtl, None, f'<w:ind w:{side}="{indent}"/>'))
        elif isinstance(block, Quote):
            body.append(_para(block.spans, doc_rtl or _is_rtl(_cell_text(block.spans)), "Quote"))
        elif isinstance(block, CodeBlock):
            for line in block.text.split("\n") or [""]:
                body.append(_para((Span(line, code=True),), False, "Code"))
        elif isinstance(block, Rule):
            body.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="6" w:space="1" w:color="999999"/>'
                        '</w:pBdr></w:pPr></w:p>')
        elif isinstance(block, Table):
            body.append(_docx_table(block, doc_rtl))
    sect = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" ' \
           'w:left="1134" w:header="567" w:footer="567" w:gutter="0"/>' + ("<w:bidi/>" if doc_rtl else "") + "</w:sectPr>"
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document {_W}><w:body>{"".join(body)}{sect}</w:body></w:document>'
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _DOCX_CONTENT_TYPES)
        archive.writestr("_rels/.rels", _ROOT_RELS.format(target="word/document.xml"))
        archive.writestr("docProps/core.xml", _core_props(title, language))
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", _DOCX_DOC_RELS)
        archive.writestr("word/styles.xml", _DOCX_STYLES)
    return buffer.getvalue()


def _docx_table(table: Table, doc_rtl: bool) -> str:
    border = '<w:{side} w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
    borders = "".join(border.format(side=s) for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    tblpr = f'<w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{borders}</w:tblBorders>' + \
            ("<w:bidiVisual/>" if doc_rtl else "") + "</w:tblPr>"
    rows: list[str] = []

    def row(cells: Sequence[Sequence[Span]], header: bool) -> str:
        out = []
        for spans in cells:
            spans = tuple(Span(s.text, bold=s.bold or header, italic=s.italic, code=s.code) for s in spans)
            out.append(f"<w:tc>{_para(spans or (Span(''),), doc_rtl or _is_rtl(_cell_text(spans)))}</w:tc>")
        return "<w:tr>" + "".join(out) + "</w:tr>"

    if table.header:
        rows.append(row(table.header, True))
    for cells in table.rows:
        rows.append(row(cells, False))
    return f"<w:tbl>{tblpr}{''.join(rows)}</w:tbl>"


# --------------------------------------------------------------------------------------------
# Excel (.xlsx) and CSV
# --------------------------------------------------------------------------------------------

_XLSX_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs>'
    '</styleSheet>'
)


def _column(index: int) -> str:
    name = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def build_xlsx(title: str, sheets: Sequence[SheetSpec], language: str) -> bytes:
    """A workbook with one worksheet per sheet; the first row of each is bold (headers). Text that
    starts like a formula is written as text, never as a formula."""
    rtl = language == "ar"
    overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(len(sheets))
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
        f'{overrides}</Types>'
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
        + "".join(f'<sheet name="{_x(s.name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, s in enumerate(sheets))
        + "</sheets></workbook>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        + "".join(
            f'<Relationship Id="rId{i + 1}" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{i + 1}.xml"/>' for i in range(len(sheets))
        )
        + f'<Relationship Id="rId{len(sheets) + 1}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", _ROOT_RELS.format(target="xl/workbook.xml"))
        archive.writestr("docProps/core.xml", _core_props(title, language))
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", rels)
        archive.writestr("xl/styles.xml", _XLSX_STYLES)
        for i, sheet in enumerate(sheets):
            archive.writestr(f"xl/worksheets/sheet{i + 1}.xml", _worksheet(sheet, rtl))
    return buffer.getvalue()


def _worksheet(sheet: SheetSpec, rtl: bool) -> str:
    rows: list[str] = []
    for r, row in enumerate(sheet.rows):
        cells: list[str] = []
        style = ' s="1"' if r == 0 else ""
        for c, value in enumerate(row):
            ref = f"{_column(c)}{r + 1}"
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                cells.append(f'<c r="{ref}"{style}><v>{value!r}</v></c>')
            elif value != "":
                cells.append(f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{_x(value)}</t></is></c>')
        rows.append(f'<row r="{r + 1}">{"".join(cells)}</row>')
    view = '<sheetViews><sheetView workbookViewId="0"' + (' rightToLeft="1"' if rtl else "") + \
           '><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'{view}<sheetData>{"".join(rows)}</sheetData></worksheet>'
    )


def _csv_safe(value: Any) -> Any:
    """Spreadsheet apps run a cell that starts with = + - @ as a formula; prefix such text with '."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def build_csv(sheet: SheetSpec) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    for row in sheet.rows:
        writer.writerow([_csv_safe(v) for v in row])
    # A byte-order mark so Excel opens UTF-8 (Arabic included) correctly.
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


# --------------------------------------------------------------------------------------------
# Charts and thumbnails (Pillow)
# --------------------------------------------------------------------------------------------

#: Blue and orange first (told apart by lightness too), then four more with distinct lightness.
_PALETTE = ((37, 99, 235), (234, 88, 12), (22, 163, 74), (147, 51, 234), (100, 116, 139), (219, 39, 119))
_INK = (15, 23, 42)
_MUTED = (71, 85, 105)
_GRID = (226, 232, 240)


def _font(size: int, bold: bool = False) -> Any:
    from PIL import ImageFont

    name = "Cairo-Bold.ttf" if bold else "Cairo-Regular.ttf"
    try:
        return ImageFont.truetype(str(_FONT_DIR / name), size, layout_engine=ImageFont.Layout.RAQM)
    except (OSError, AttributeError, KeyError):
        return ImageFont.truetype(str(_FONT_DIR / name), size)


def _draw_text(draw: Any, xy: tuple[float, float], text: str, font: Any, fill: Any, anchor: str = "la") -> None:
    kwargs: dict[str, Any] = {"font": font, "fill": fill, "anchor": anchor}
    if _is_rtl(text):
        kwargs["direction"] = "rtl"
        kwargs["language"] = "ar"
    try:
        draw.text(xy, text, **kwargs)
    except (ValueError, KeyError, TypeError):  # no raqm: draw without shaping options
        draw.text(xy, text, font=font, fill=fill, anchor=anchor)


def _fmt(value: float) -> str:
    if abs(value) >= 1_000_000:
        return f"{value / 1_000_000:.1f}M"
    if abs(value) >= 10_000:
        return f"{value / 1_000:.0f}k"
    if value == int(value):
        return f"{int(value):,}"
    return f"{value:,.2f}"


def _nice_max(value: float) -> float:
    if value <= 0:
        return 1.0
    import math

    exponent = math.floor(math.log10(value))
    base = 10 ** exponent
    for step in (1, 2, 2.5, 5, 10):
        if value <= step * base:
            return step * base
    return 10 * base


def _wrap(draw: Any, text: str, font: Any, width: int) -> list[str]:
    """``text`` cut into lines no wider than ``width`` (a word longer than a line stays whole)."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if line and draw.textlength(trial, font=font) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    return lines or [""]


def draw_diagram(spec: DiagramSpec, width: int = 1080) -> bytes:
    """A workflow on white, top to bottom so it reads on a phone: a numbered box for each step (its
    label, and its detail in smaller text), an arrow down between each two, and an arrow back up the
    side for each loop, with its label. Every word is drawn as given, Arabic included (right to left)."""
    from PIL import Image, ImageDraw

    rtl = spec.language == "ar" or _is_rtl(spec.title)
    title_font, label_font, detail_font, small_font = _font(46, True), _font(32, True), _font(25), _font(23)
    probe = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    loop_lanes = len(spec.loops)
    # Room beside the boxes for the arrows back and their labels.
    side = 70 + 46 * loop_lanes + (210 if loop_lanes else 0)
    box_left, box_right = (60, width - side) if not rtl else (side, width - 60)
    text_w = box_right - box_left - 48
    title_lines = _wrap(probe, spec.title, title_font, width - 120)

    boxes: list[tuple[list[str], list[str], int]] = []
    for i, step in enumerate(spec.steps):
        # In logical order the number comes first; drawn right to left it then sits on the right.
        label = _wrap(probe, f"{i + 1} · {step.label}", label_font, text_w)
        detail = _wrap(probe, step.detail, detail_font, text_w) if step.detail else []
        boxes.append((label, detail, 36 + 42 * len(label) + 34 * len(detail)))
    gap = 74
    top = 60 + 58 * len(title_lines) + 30
    height = top + sum(h for _, _, h in boxes) + gap * (len(boxes) - 1) + 60

    image = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    for n, line in enumerate(title_lines):
        _draw_text(draw, (width - 60 if rtl else 60, 50 + 58 * n), line, title_font, _INK, "ra" if rtl else "la")

    blue, pale = _PALETTE[0], (239, 244, 255)
    y = top
    spans: list[tuple[int, int]] = []
    for i, (label, detail, h) in enumerate(boxes):
        draw.rounded_rectangle((box_left, y, box_right, y + h), radius=18, fill=pale, outline=blue, width=4)
        x = box_right - 24 if rtl else box_left + 24
        anchor = "ra" if rtl else "la"
        ty = y + 18
        for line in label:
            _draw_text(draw, (x, ty), line, label_font, _INK, anchor)
            ty += 42
        for line in detail:
            _draw_text(draw, (x, ty + 4), line, detail_font, _MUTED, anchor)
            ty += 34
        spans.append((y, y + h))
        if i < len(boxes) - 1:
            cx, y0, y1 = (box_left + box_right) // 2, y + h + 8, y + h + gap - 8
            draw.line((cx, y0, cx, y1 - 14), fill=blue, width=5)
            draw.polygon(((cx - 13, y1 - 18), (cx + 13, y1 - 18), (cx, y1)), fill=blue)
        y += h + gap

    accent = _PALETTE[1]
    for lane, loop in enumerate(spec.loops):
        offset = 34 + 46 * lane
        edge = box_right if not rtl else box_left
        lx = edge + offset if not rtl else edge - offset
        sy = (spans[loop.source][0] + spans[loop.source][1]) // 2
        ty_ = (spans[loop.target][0] + spans[loop.target][1]) // 2
        draw.line(((edge, sy), (lx, sy), (lx, ty_), (edge + (14 if not rtl else -14), ty_)), fill=accent, width=4,
                  joint="curve")
        tip = edge
        d = 1 if not rtl else -1
        draw.polygon(((tip, ty_), (tip + 20 * d, ty_ - 11), (tip + 20 * d, ty_ + 11)), fill=accent)
        if loop.label:
            text = loop.label
            mid = (sy + ty_) // 2
            room = (width - lx - 24) if not rtl else (lx - 24)
            for n, line in enumerate(_wrap(probe, text, small_font, max(120, room))[:4]):
                _draw_text(draw, (lx + (10 if not rtl else -10), mid + 28 * n), line, small_font, accent,
                           "la" if not rtl else "ra")
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def draw_chart(spec: ChartSpec, width: int = 1600, height: int = 900) -> bytes:
    """A PNG chart on white: title, axes with gridlines, a legend for several series."""
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (width, height), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    rtl = spec.language == "ar" or _is_rtl(spec.title)
    title_font, label_font, small_font = _font(44, True), _font(26), _font(22)
    _draw_text(draw, (width - 60 if rtl else 60, 40), spec.title, title_font, _INK, "ra" if rtl else "la")
    legend_y = 110
    if len(spec.series) > 1 or spec.kind == "pie":
        names = [s.name for s in spec.series] if spec.kind != "pie" else list(spec.labels)
        x = 60
        for i, name in enumerate(names[:12]):
            color = _PALETTE[i % len(_PALETTE)]
            draw.rectangle((x, legend_y + 6, x + 22, legend_y + 28), fill=color)
            _draw_text(draw, (x + 32, legend_y), name, small_font, _MUTED)
            x += 60 + int(draw.textlength(name, font=small_font))
            if x > width - 200:
                break
        legend_y += 50
    top, bottom, left, right = legend_y + 20, height - 120, 140, width - 60
    if spec.kind == "pie":
        _pie(draw, spec, (width // 2, (top + bottom) // 2 + 30), min(bottom - top, width) // 2, small_font)
    else:
        _axes_chart(draw, spec, (left, top, right, bottom), label_font, small_font)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    return buffer.getvalue()


def _axes_chart(draw: Any, spec: ChartSpec, box: tuple[int, int, int, int], label_font: Any, small_font: Any) -> None:
    left, top, right, bottom = box
    import math

    values = [v for s in spec.series for v in s.values]
    lowest, highest = min(0.0, min(values)), max(0.0, max(values))
    step = _nice_max(((highest - lowest) or 1.0) / 5)
    low = math.floor(lowest / step) * step
    high = math.ceil(highest / step) * step or step
    span = (high - low) or 1.0
    ticks = int(round(span / step))

    def y_of(v: float) -> float:
        return bottom - (v - low) / span * (bottom - top)

    for i in range(ticks + 1):
        v = low + step * i
        y = y_of(v)
        draw.line((left, y, right, y), fill=_GRID, width=2)
        _draw_text(draw, (left - 14, y), _fmt(v), small_font, _MUTED, "rm")
    draw.line((left, y_of(0), right, y_of(0)), fill=_MUTED, width=2)
    count = len(spec.labels)
    slot = (right - left) / count
    step = max(1, count // 15)
    for i, label in enumerate(spec.labels):
        if i % step == 0:
            _draw_text(draw, (left + slot * (i + 0.5), bottom + 14), label[:18], small_font, _MUTED, "ma")
    if spec.kind == "bar":
        group = slot * 0.75
        bar = group / len(spec.series)
        for s_index, series in enumerate(spec.series):
            color = _PALETTE[s_index % len(_PALETTE)]
            for i, value in enumerate(series.values):
                x0 = left + slot * i + (slot - group) / 2 + bar * s_index
                y0, y1 = sorted((y_of(value), y_of(0)))
                draw.rectangle((x0 + 2, y0, x0 + bar - 2, y1), fill=color)
                if count * len(spec.series) <= 16:
                    if value < 0:
                        _draw_text(draw, (x0 + bar / 2, y1 + 6), _fmt(value), small_font, _INK, "ma")
                    else:
                        _draw_text(draw, (x0 + bar / 2, y0 - 6), _fmt(value), small_font, _INK, "md")
    else:
        for s_index, series in enumerate(spec.series):
            color = _PALETTE[s_index % len(_PALETTE)]
            points = [(left + slot * (i + 0.5), y_of(v)) for i, v in enumerate(series.values)]
            if len(points) > 1:
                draw.line(points, fill=color, width=5, joint="curve")
            for x, y in points:
                draw.ellipse((x - 7, y - 7, x + 7, y + 7), fill=color)
    if spec.y_label:
        _draw_text(draw, (left, top - 36), spec.y_label, small_font, _MUTED)
    if spec.x_label:
        _draw_text(draw, ((left + right) / 2, bottom + 56), spec.x_label, label_font, _MUTED, "ma")


def _pie(draw: Any, spec: ChartSpec, center: tuple[int, int], radius: int, small_font: Any) -> None:
    values = spec.series[0].values
    total = sum(values)
    radius = max(60, radius - 40)
    cx, cy = center
    start = -90.0
    import math

    for i, value in enumerate(values):
        sweep = 360.0 * value / total
        color = _PALETTE[i % len(_PALETTE)]
        draw.pieslice((cx - radius, cy - radius, cx + radius, cy + radius), start, start + sweep,
                      fill=color, outline=(255, 255, 255), width=3)
        if sweep >= 12:
            middle = math.radians(start + sweep / 2)
            tx, ty = cx + math.cos(middle) * radius * 0.65, cy + math.sin(middle) * radius * 0.65
            _draw_text(draw, (tx, ty), f"{100 * value / total:.0f}%", small_font, (255, 255, 255), "mm")
        start += sweep


def make_thumbnail(data: bytes, media_type: str) -> bytes | None:
    """A PNG no wider or taller than 512 px, under the preview size limit, or ``None``."""
    if media_type not in {PNG_MEDIA_TYPE, JPEG_MEDIA_TYPE, WEBP_MEDIA_TYPE}:
        return None
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.width * source.height > 40_000_000:
                return None
            source.seek(0)
            image = source.convert("RGB")
    except Exception:  # noqa: BLE001 -- an unreadable image simply has no preview
        return None
    image.thumbnail((_PREVIEW_EDGE, _PREVIEW_EDGE))
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    out = buffer.getvalue()
    return out if len(out) <= MAX_PREVIEW_BYTES else None


class BuiltinFileRenderer:
    """:class:`~aura_core.ports.media.FileRenderer` in-process. ``pdf`` is any ``DocumentRenderer``
    (the fpdf2 one in production); the rest is built here."""

    def __init__(self, *, pdf: Any, pdf_limits: RenderLimits | None = None, max_markdown_chars: int = 200_000) -> None:
        self._pdf = pdf
        self._pdf_limits = pdf_limits or RenderLimits()
        self._max_chars = max_markdown_chars
        # One render at a time per process: renders are memory-heavy and the realtime worker is small.
        self._lock = asyncio.Lock()

    def _blocks(self, markdown: str) -> list[Block]:
        if len(markdown) > self._max_chars:
            raise ValidationError(f"the content is longer than {self._max_chars} characters")
        try:
            blocks = parse_markdown(markdown)
        except UnsupportedElementError:
            raise ValidationError("images and HTML are not supported in a document; describe them in text") from None
        if not blocks:
            raise ValidationError("the document has no content")
        return blocks

    async def render_document(self, fmt: str, title: str, markdown: str, language: str) -> RenderedFile:
        blocks = self._blocks(markdown)
        lang = language if language in ("ar", "en") else detect_language(f"{title}\n{markdown}")
        async with self._lock:
            if fmt == "pdf":
                try:
                    rendered = await self._pdf.render(title, blocks, lang, self._pdf_limits)
                except DocumentTooLongError:
                    raise ValidationError(f"the document would be more than {self._pdf_limits.max_pages} pages") from None
                except DocumentRenderError:
                    raise ToolExecutionError("the PDF could not be produced", tool="make_file", retryable=False) from None
                return RenderedFile(rendered.data, PDF_MEDIA_TYPE, page_count=rendered.page_count,
                                    language=rendered.language)
            if fmt == "docx":
                data = await asyncio.to_thread(build_docx, title, blocks, lang)
                return RenderedFile(data, DOCX_MEDIA_TYPE, language=lang)
        raise ValidationError("a document is pdf or docx")

    async def render_sheets(self, fmt: str, title: str, sheets: Sequence[SheetSpec], language: str) -> RenderedFile:
        lang = language if language in ("ar", "en") else "en"
        async with self._lock:
            if fmt == "xlsx":
                data = await asyncio.to_thread(build_xlsx, title, sheets, lang)
                return RenderedFile(data, XLSX_MEDIA_TYPE, language=lang)
            if fmt == "csv":
                return RenderedFile(build_csv(sheets[0]), CSV_MEDIA_TYPE, language=lang)
        raise ValidationError("a sheet is xlsx or csv")

    async def render_chart(self, spec: ChartSpec) -> RenderedFile:
        async with self._lock:
            data = await asyncio.to_thread(draw_chart, spec)
            preview = await asyncio.to_thread(make_thumbnail, data, PNG_MEDIA_TYPE)
        return RenderedFile(data, PNG_MEDIA_TYPE, width=1600, height=900, preview=preview, language=spec.language)

    async def render_diagram(self, spec: DiagramSpec) -> RenderedFile:
        async with self._lock:
            data = await asyncio.to_thread(draw_diagram, spec)
            preview = await asyncio.to_thread(make_thumbnail, data, PNG_MEDIA_TYPE)
        width = int.from_bytes(data[16:20], "big")
        height = int.from_bytes(data[20:24], "big")
        return RenderedFile(data, PNG_MEDIA_TYPE, width=width, height=height, preview=preview,
                            language=spec.language)

    async def thumbnail(self, data: bytes, media_type: str) -> bytes | None:
        return await asyncio.to_thread(make_thumbnail, data, media_type)
