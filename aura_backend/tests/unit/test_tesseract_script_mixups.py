"""Tesseract with ``ara+eng`` no longer reads small English text as Arabic (Phase 9, ADR-069).

The deployment default is ``KNOWLEDGE_OCR_LANG=ara+eng``. On small English text the combined
model read some words as Arabic glyphs: "Invoice total forty two dollars" came back as
"Invoice انها اماما twodollars", and a scanned invoice was then unsearchable by "forty". Two fixes
in the adapter's plain-text path:

* **tiny text is enlarged:** when the words' median height is under 14 px, the image is read again
  enlarged (2x-4x);
* **a suspicious line is read again at 3x:** a line that is mostly Latin but holds Arabic-script
  words is re-read from its own crop, enlarged 3x, and the more confident reading is kept.

An Arabic line, and a line that is mostly Arabic with a Latin word in it, are left alone. The text
keeps ``image_to_string``'s layout: lines on their own lines, a blank line between paragraphs.

The real-engine tests below are skipped where the binary is missing, as the other Tesseract tests
are. The logic tests use a scripted ``pytesseract`` and always run.
"""

from __future__ import annotations

import io

import pytest

from aura_core.adapters.tesseract_ocr import TesseractOcrEngine, tesseract_available

_REAL = pytest.mark.skipif(not tesseract_available(), reason="tesseract binary not on PATH")


def _png(text: str, *, font=None, size: tuple[int, int] = (600, 73), at: tuple[int, int] = (20, 24),
         rtl: bool = False) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", size, "white")
    kwargs = {"direction": "rtl", "language": "ar"} if rtl else {}
    ImageDraw.Draw(image).text(at, text, fill="black", font=font or ImageFont.load_default(), **kwargs)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


def _arabic_font(size: int):
    from PIL import ImageFont, features

    if not features.check("raqm"):
        pytest.skip("Pillow without raqm cannot shape Arabic text")
    try:
        return ImageFont.truetype("DejaVuSans.ttf", size)
    except OSError:
        pytest.skip("no font with Arabic glyphs (DejaVu Sans) on this host")


def _engine(lang: str = "ara+eng") -> TesseractOcrEngine:
    engine = TesseractOcrEngine(lang=lang)
    if "ara" in lang and "ara" not in engine.lang:
        pytest.skip("tesseract Arabic data not installed")
    return engine


# -- the real engine -------------------------------------------------------------------------------

@_REAL
async def test_small_english_is_read_as_english_under_ara_eng() -> None:
    text = await _engine().image_text(_png("Invoice total forty two dollars"), page=1)
    assert "forty" in text.lower() and "total" in text.lower(), text


@_REAL
async def test_arabic_is_still_read() -> None:
    line = "المستخدم يقدر يضيف مهمة جديدة"
    text = await _engine().image_text(
        _png(line, font=_arabic_font(16), size=(600, 90), at=(20, 30), rtl=True), page=1)
    assert {"المستخدم", "جديدة"} <= set(text.split()), text


@_REAL
async def test_normal_sized_english_is_unchanged() -> None:
    from PIL import ImageFont

    font = ImageFont.truetype("DejaVuSans.ttf", 28)
    text = await _engine().image_text(
        _png("Export the monthly report as a CSV file", font=font, size=(800, 120), at=(20, 40)), page=1)
    assert text.split() == "Export the monthly report as a CSV file".split(), text


# -- the logic, with a scripted pytesseract ------------------------------------------------------

def _rows(lines: list[list[tuple[str, float, int]]], *, block: int = 1) -> dict:
    """``image_to_data`` rows: one paragraph per inner list, words ``(text, conf, height)``."""
    data: dict[str, list] = {k: [] for k in ("level", "text", "conf", "block_num", "par_num",
                                             "line_num", "left", "top", "width", "height")}
    for par, words in enumerate(lines, start=1):
        for n, (text, conf, height) in enumerate(words):
            for key, value in (("level", 5), ("text", text), ("conf", conf), ("block_num", block),
                               ("par_num", par), ("line_num", 1), ("left", 10 + 60 * n),
                               ("top", 20 * par), ("width", 50), ("height", height)):
                data[key].append(value)
    return data


class _Scripted:
    """Answers ``image_to_data`` from a script keyed by (image width, lang)."""

    class Output:
        DICT = "dict"

    def __init__(self, script) -> None:
        self.script = script
        self.calls: list[tuple[int, str]] = []

    def image_to_data(self, image, lang, output_type):
        self.calls.append((image.width, lang))
        return self.script(image.width, lang)


def _scripted_engine(monkeypatch, script) -> tuple[TesseractOcrEngine, _Scripted]:
    pytesseract = pytest.importorskip("pytesseract")
    monkeypatch.setattr(pytesseract, "get_tesseract_version", lambda: "5.3.4")
    monkeypatch.setattr(pytesseract, "get_languages", lambda config="": ["ara", "eng", "osd"])
    engine = TesseractOcrEngine(lang="ara+eng")
    fake = _Scripted(script)
    engine._pytesseract = fake
    return engine, fake


def _blank(width: int = 600, height: int = 100) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (width, height), "white").save(buf, format="PNG")
    return buf.getvalue()


async def test_a_mostly_latin_line_with_arabic_words_is_read_again_at_3x(monkeypatch) -> None:
    def script(width, lang):
        if width == 600:  # the page itself
            return _rows([[("Invoice", 85, 20), ("ارما", 46, 20), ("اماما", 57, 20), ("dollars", 80, 20)]])
        return _rows([[("Invoice", 96, 60), ("total", 96, 60), ("forty", 96, 60), ("dollars", 96, 60)]])

    engine, fake = _scripted_engine(monkeypatch, script)
    text = await engine.image_text(_blank(), page=1)
    assert text == "Invoice total forty dollars"
    assert any(width > 600 for width, _ in fake.calls), "the line's crop was read again, enlarged"


async def test_a_less_confident_reread_is_not_kept(monkeypatch) -> None:
    def script(width, lang):
        if width == 600:
            return _rows([[("Call", 90, 20), ("محمد", 88, 20), ("today", 90, 20)]])
        return _rows([[("Call", 40, 60), ("xxxx", 40, 60), ("today", 40, 60)]])

    engine, _ = _scripted_engine(monkeypatch, script)
    assert await engine.image_text(_blank(), page=1) == "Call محمد today"


async def test_an_arabic_line_with_a_latin_word_is_left_alone(monkeypatch) -> None:
    def script(width, lang):
        return _rows([[("صدّر", 90, 20), ("التقرير", 90, 20), ("CSV", 90, 20), ("الشهري", 90, 20)]])

    engine, fake = _scripted_engine(monkeypatch, script)
    assert await engine.image_text(_blank(), page=1) == "صدّر التقرير CSV الشهري"
    assert fake.calls == [(600, "ara+eng")], "one pass; nothing read again"


async def test_tiny_text_is_read_again_enlarged(monkeypatch) -> None:
    def script(width, lang):
        height = 10 if width == 600 else 30
        return _rows([[("small", 50, height), ("words", 50, height)]])

    engine, fake = _scripted_engine(monkeypatch, script)
    assert await engine.image_text(_blank(), page=1) == "small words"
    assert [w for w, _ in fake.calls] == [600, 600 * 3], "median 10 px: read again at 3x"


async def test_paragraphs_keep_a_blank_line_between_them(monkeypatch) -> None:
    def script(width, lang):
        return _rows([[("First", 90, 20), ("paragraph", 90, 20)], [("Second", 90, 20), ("one", 90, 20)]])

    engine, _ = _scripted_engine(monkeypatch, script)
    assert await engine.image_text(_blank(), page=1) == "First paragraph\n\nSecond one"


async def test_an_image_with_no_text_is_empty(monkeypatch) -> None:
    engine, _ = _scripted_engine(monkeypatch, lambda width, lang: _rows([]))
    assert await engine.image_text(_blank(), page=1) == ""


# -- Phase 10 (ADR-070): the structured path (words and boxes) gets the same corrections ---------

@_REAL
async def test_the_structured_path_reads_small_english_as_english() -> None:
    result = await _engine().image_data(_png("Invoice total forty two dollars"), page=1)
    words = [w for line in result.lines for w in line.words]
    assert "forty" in result.text.lower(), result.text
    # Boxes are in the original image's pixels, not the enlarged copy's: the text was drawn at
    # x=20 in a 600 x 73 image.
    assert all(0 <= w.box.left and w.box.left + w.box.width <= 600 for w in words)
    assert all(0 <= w.box.top and w.box.top + w.box.height <= 73 for w in words)
    assert abs(words[0].box.left - 20) <= 6, words[0].box
    assert (result.image_width, result.image_height) == (600, 73)


@_REAL
async def test_the_structured_path_still_reads_arabic() -> None:
    line = "المستخدم يقدر يضيف مهمة جديدة"
    result = await _engine().image_data(
        _png(line, font=_arabic_font(16), size=(600, 90), at=(20, 30), rtl=True), page=1)
    assert {"المستخدم", "جديدة"} <= set(result.text.split()), result.text


async def test_enlarged_boxes_are_mapped_back_to_the_original(monkeypatch) -> None:
    def script(width, lang):
        if width == 600:
            return _rows([[("small", 50, 10), ("words", 50, 10)]])
        return _rows([[("small", 90, 30), ("words", 90, 30)]])  # at 3x: left 10, 70; top 20

    engine, _ = _scripted_engine(monkeypatch, script)
    result = await engine.image_data(_blank(), page=1)
    boxes = [(w.box.left, w.box.top, w.box.width, w.box.height) for w in result.lines[0].words]
    assert boxes == [(3, 7, 17, 10), (23, 7, 17, 10)], "the 3x boxes divided by 3"
    assert result.mean_confidence == 90.0


async def test_a_reread_line_keeps_boxes_inside_its_crop(monkeypatch) -> None:
    def script(width, lang):
        if width == 600:
            return _rows([[("Invoice", 85, 20), ("ارما", 46, 20), ("dollars", 80, 20)]])
        return _rows([[("Invoice", 96, 60), ("forty", 96, 60), ("dollars", 96, 60)]])

    engine, _ = _scripted_engine(monkeypatch, script)
    result = await engine.image_data(_blank(), page=1)
    assert result.text == "Invoice forty dollars"
    line = result.lines[0]
    # The line spans x 10..180, y 20..40 on the page; its crop is padded by 10 px each side.
    for word in line.words:
        assert 0 <= word.box.left and word.box.left + word.box.width <= 190 + 1, word.box
        assert 10 <= word.box.top <= 50, word.box
    assert line.confidence == 96.0


async def test_the_structured_path_honours_a_language_override(monkeypatch) -> None:
    def script(width, lang):
        return _rows([[("Invoice", 85, 20), ("ارما", 46, 20), ("dollars", 80, 20)]])

    engine, fake = _scripted_engine(monkeypatch, script)
    await engine.image_data(_blank(), page=1, lang="eng")
    assert fake.calls == [(600, "eng")], "English only: no Arabic to correct, one pass"
