"""``FpdfDocumentRenderer``: Markdown blocks to a real PDF, in Arabic and English (ADR-074).

The real renderer, the real bundled font, no mocks. What these tests can and cannot show: they prove
the file is a PDF, the page and length limits hold, nothing active is embedded, nothing reaches the
network, and that Arabic *extracts* correctly. They cannot prove the glyphs look right. That needs a
person who reads Arabic looking at a rendered page (06-arabic-renderer-spike.md).
"""

from __future__ import annotations

import io
import re
import socket

import pytest
from pypdf import PdfReader

from aura_core.adapters.pdf_renderer import FpdfDocumentRenderer
from aura_core.domain.documents import RenderLimits
from aura_core.ports.document_rendering import DocumentRenderError, DocumentTooLongError
from aura_core.text.markdown_blocks import UnsupportedElementError, parse_markdown

ARABIC = "مرحباً بكم في أورا. هذا تقرير تجريبي يحتوي على نص عربي"
ARABIC_WORDS = ["مرحباً", "تجريبي", "يحتوي", "على", "عربي"]
FIXTURE = f"""# تقرير المشروع
{ARABIC} مع (Project Plan) للإصدار v3.2 — team@example.com قبل 15/12/2026 والرقم ١٢٣.

## قائمة
- البند الأول مع **غامق** في المنتصف
  - بند فرعي with English words
1. الخطوة الأولى

| البند | القيمة |
|---|---|
| الإيرادات | 1200 USD |

> اقتباس مهم.

```
x = 1
```
"""


async def render(markdown: str, *, title: str = "تقرير AURA — AURA Report", language: str = "ar",
                 limits: RenderLimits | None = None):
    return await FpdfDocumentRenderer().render(
        title, parse_markdown(markdown), language, limits or RenderLimits())


def text_of(data: bytes) -> str:
    return "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(data)).pages)


async def test_the_output_is_a_pdf_with_its_page_count_and_language() -> None:
    out = await render(FIXTURE)
    assert out.data.startswith(b"%PDF-") and out.data.rstrip().endswith(b"%%EOF")
    assert out.page_count == len(PdfReader(io.BytesIO(out.data)).pages) == 1
    assert out.language == "ar" and out.unsupported_chars == 0


async def test_arabic_words_extract_correctly_not_just_as_isolated_forms() -> None:
    text = text_of((await render(FIXTURE)).data)
    for word in ARABIC_WORDS:
        assert word in text, f"{word!r} did not survive the round trip"
    assert "team@example.com" in text and "15/12/2026" in text and "v3.2" in text
    assert "1200 USD" in text and "English words" in text


async def test_extraction_in_pdfium_matches_too_because_ligature_glyphs_are_off() -> None:
    """Regression for the ``rlig`` finding: with Cairo's ligatures on, pdfium (Chrome) and poppler
    read "المشروع" back as "المرشوع". Skipped when pdfium is not installed; never a failure of the suite."""
    pdfium = pytest.importorskip("pypdfium2")
    data = (await render("المشروع تجريبي على للإصدار الإيرادات الله")).data
    text = pdfium.PdfDocument(data)[0].get_textpage().get_text_range()
    for word in ("المشروع", "تجريبي", "على", "للإصدار", "الإيرادات", "الله"):
        assert word in text


async def test_english_only_is_left_to_right_and_extracts_in_order() -> None:
    out = await render("# Quarterly summary\nRevenue grew **12%** this quarter.", title="Report", language="en")
    assert out.language == "en"
    assert "Revenue grew 12% this quarter." in " ".join(text_of(out.data).split())


async def test_every_block_type_renders_without_error() -> None:
    out = await render(
        "# H1\n## H2\n### H3\ntext *it* **b** `c`\n\n- a\n  - b\n1. n\n\n> q\n\n---\n\n"
        "| a | b | c |\n|---|---|---|\n| 1 | 2 | 3 |\n\n```\ncode\n```\n", title="All", language="en")
    assert out.page_count >= 1


async def test_a_long_document_pages_and_a_wide_table_wraps_instead_of_clipping() -> None:
    long = "\n\n".join(f"فقرة رقم {n}: " + ARABIC * 6 for n in range(60))
    out = await render(long)
    assert out.page_count > 2
    cell = "كلمة " * 40
    table = f"| a | b |\n|---|---|\n| {cell} | x |\n"
    assert (await render(table)).page_count == 1


async def test_a_character_the_font_cannot_draw_is_replaced_and_counted_not_dropped() -> None:
    out = await render("emoji 😀 and cyrillic Привет here", title="t", language="en")
    assert out.unsupported_chars == 1 + len("Привет")
    assert "?" in text_of(out.data)


async def test_invisible_format_controls_are_removed_without_being_counted_as_lost_text() -> None:
    out = await render("a‮b‏c⁦d", title="t", language="en")
    assert out.unsupported_chars == 0
    assert "‮" not in text_of(out.data)


async def test_a_literal_pair_of_asterisks_or_hyphens_does_not_switch_styles() -> None:
    out = await render("price ** per unit -- not bold, and 2 __ 3", title="t", language="en")
    text = " ".join(text_of(out.data).split())
    assert "price" in text and "per unit" in text and "not bold" in text


async def test_the_page_limit_stops_the_render_early_with_a_clear_error() -> None:
    long = "\n\n".join("x " * 300 for _ in range(400))
    with pytest.raises(DocumentTooLongError):
        await render(long, language="en", limits=RenderLimits(max_pages=3))


async def test_a_deadline_already_passed_stops_the_render() -> None:
    with pytest.raises(DocumentRenderError):
        await render("\n\n".join("x " * 300 for _ in range(400)), language="en",
                     limits=RenderLimits(timeout_s=0.0))


async def test_the_pdf_carries_nothing_active() -> None:
    data = (await render("[click](javascript:alert(1)) and https://example.com\n\n" + FIXTURE)).data
    for marker in (b"/JavaScript", b"/JS", b"/Launch", b"/URI", b"/AA", b"/EmbeddedFile", b"/AcroForm",
                   b"/SubmitForm", b"/GoToR", b"/Annots"):
        assert marker not in data, marker
    # `/OpenAction [page /FitH null]` is a view setting (fit the width), not an action. An action
    # dictionary would carry `/S /<type>`; the only one is the page group's `/S /Transparency`.
    assert set(re.findall(rb"/S\s*/(\w+)", data)) <= {b"Transparency"}


async def test_rendering_never_touches_the_network(monkeypatch) -> None:
    def refuse(*args, **kwargs):
        raise AssertionError("the renderer opened a socket")

    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert (await render(FIXTURE)).page_count == 1


async def test_hostile_content_gives_a_pdf_or_a_clean_error_in_bounded_time() -> None:
    hostile = [
        "x" * 100_000,                                   # one unbreakable token
        "- a\n" * 3_000,
        "| a | b |\n|---|---|\n" + "| 1 | 2 |\n" * 400,
        "```\n" + "line\n" * 5_000 + "```",
        "<script>alert(1)</script> inside a sentence <b>x</b>",
        "../../etc/passwd \x00 \x1b[31m red",
    ]
    for md in hostile:
        try:
            out = await render(md, title="../../x\n\"y\"", language="en",
                               limits=RenderLimits(max_pages=60, timeout_s=30.0))
            assert out.data.startswith(b"%PDF-")
        except (DocumentRenderError, UnsupportedElementError):
            pass  # a refusal is acceptable; a crash or a hang is not


async def test_arabic_inside_a_code_block_is_shaped_so_it_stays_readable() -> None:
    """Unshaped Arabic prints reversed and unjoined; code that holds Arabic keeps shaping on."""
    out = await render("```\nمرحباً = 1  # تعليق\nprint('hi')\n```", language="en")
    text = text_of(out.data)
    assert "مرحباً" in text and "تعليق" in text and "print('hi')" in text
