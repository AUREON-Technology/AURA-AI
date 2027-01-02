"""ADR-095: a file is what its bytes say, and text is read in the alphabet it was written in."""

from __future__ import annotations

import io
import zipfile

import pytest

from aura_core.knowledge.file_types import decode_text, detect_file_type

ARABIC = "الاسم,المبلغ,المدينة\nأحمد علي,1200,القاهرة\nمنى حسن,900,طنطا\n"


def _zip(*names: str, **contents: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name in names:
            archive.writestr(name, b"x")
        for name, data in contents.items():
            archive.writestr(name.replace("__", "/"), data)
    return out.getvalue()


@pytest.mark.parametrize(("name", "data", "code"), [
    ("a.pdf", b"%PDF-1.7\n", "pdf"),
    ("a.docx", _zip("word/document.xml"), "docx"),
    ("a.xlsx", _zip("xl/workbook.xml"), "xlsx"),
    ("a.xlsb", _zip("xl/workbook.bin"), "xlsb"),
    ("a.pptx", _zip("ppt/presentation.xml"), "pptx"),
    ("a.ods", _zip(mimetype=b"application/vnd.oasis.opendocument.spreadsheet"), "ods"),
    ("a.odt", _zip(mimetype=b"application/vnd.oasis.opendocument.text"), "odt"),
    ("a.epub", _zip(mimetype=b"application/epub+zip"), "epub"),
    ("a.apk", _zip("AndroidManifest.xml", "classes.dex"), "apk"),
    ("a.zip", _zip("readme.txt"), "zip"),
    ("a.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64 + "WordDocument".encode("utf-16-le"), "doc"),
    ("a.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64 + "Workbook".encode("utf-16-le"), "xls"),
    ("a.xlsx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 64 + "EncryptedPackage".encode("utf-16-le"), "office_locked"),
    ("a.rar", b"Rar!\x1a\x07\x01\x00", "rar"), ("a.7z", b"7z\xbc\xaf\x27\x1c\x00", "7z"),
    ("a.heic", b"\0\0\0\x18ftypheic\0\0\0\0", "heic"), ("a.m4a", b"\0\0\0\x18ftypM4A \0\0\0\0", "m4a"),
    ("a.mp4", b"\0\0\0\x18ftypisom\0\0\0\0", "mp4"), ("a.mov", b"\0\0\0\x18ftypqt  \0\0\0\0", "mov"),
    ("a.wav", b"RIFF\0\0\0\0WAVEfmt ", "wav"), ("a.webp", b"RIFF\0\0\0\0WEBPVP8 ", "webp"),
    ("a.opus", b"OggS" + b"\0" * 24 + b"OpusHead", "opus"), ("a.mp3", b"ID3\x04\0\0\0\0\0\0", "mp3"),
    ("a.fig", b"fig-kiwi\x0f\0\0\0", "fig"), ("a.sqlite", b"SQLite format 3\0", "sqlite"),
    ("a.exe", b"MZ\x90\x00\x03\x00", "exe"), ("a.so", b"\x7fELF\x02\x01", "elf"),
    ("a.ttf", b"\0\1\0\0\0\x0f", "font"), ("a.rtf", rb"{\rtf1\ansi hello}", "rtf"),
    ("a.csv", b"a,b\n1,2\n", "csv"), ("a.py", b"print(1)\n", "text"), ("a.html", b"<p>hi</p>", "html"),
    ("a.ipynb", b'{"cells": []}', "ipynb"), ("a.ipynb", b"{broken", "text"),
    ("a.eml", b"From: a@b.c\nSubject: hi\n\nbody", "eml"), ("noname", b"From: a@b.c\nSubject: hi\n\nbody", "eml"),
    ("a.bin", bytes(range(1, 256)) * 4, "binary"), ("a.txt", b"", "empty"),
])
def test_a_file_is_known_by_its_content(name: str, data: bytes, code: str) -> None:
    assert detect_file_type(name, data)[0].code == code


def test_a_program_under_a_document_name_is_flagged() -> None:
    kind, _ = detect_file_type("Invoice.pdf", b"MZ\x90\x00\x03\x00\x00\x00")
    assert kind.label == "Windows program" and kind.claimed == "pdf" and kind.disguised
    assert not detect_file_type("setup.exe", b"MZ\x90\x00\x03\x00\x00\x00")[0].disguised


def test_an_excel_export_that_is_a_web_page_is_read_as_one() -> None:
    kind, text = detect_file_type("report.xls", b"<html><table><tr><td>12</td></tr></table></html>")
    assert kind.code == "html" and text is not None and not kind.disguised


@pytest.mark.parametrize("text", ["MZ is where the note starts", "ID3 tags are fun", "BM meeting at noon", "PK, see you"])
def test_a_note_that_starts_like_a_marker_is_still_a_note(text: str) -> None:
    kind, decoded = detect_file_type("note.txt", text.encode())
    assert kind.code == "text" and decoded is not None and decoded.text == text


@pytest.mark.parametrize("codec", ["utf-8", "utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "windows-1256"])
def test_arabic_is_read_as_it_was_written(codec: str) -> None:
    decoded = decode_text(ARABIC.encode(codec))
    assert decoded is not None and decoded.text == ARABIC and decoded.damaged == 0


@pytest.mark.parametrize(("text", "codec"), [
    ("Le café est à côté, déjà prêt", "windows-1252"), ("Größe und Maß für Müller", "windows-1252"),
    ("Привет, как дела? Всё хорошо", "windows-1251"), ("السلام عليكم", "windows-1256"),
])
def test_one_byte_alphabets_are_told_apart(text: str, codec: str) -> None:
    decoded = decode_text(text.encode(codec))
    assert decoded is not None and (decoded.text, decoded.encoding) == (text, codec)


def test_arabic_after_a_long_plain_opening_is_still_found() -> None:
    text = "plain words only. " * 8000 + "مرحبا بالعالم الجديد"
    decoded = decode_text(text.encode("windows-1256"))
    assert decoded is not None and decoded.text == text


def test_one_bad_byte_does_not_turn_utf8_into_another_alphabet() -> None:
    decoded = decode_text(("مرحبا " * 50).encode("utf-8") + b"\xff" + "تمام".encode("utf-8"))
    assert decoded is not None and decoded.encoding == "utf-8" and decoded.damaged == 1
    assert decoded.text.startswith("مرحبا") and decoded.text.endswith("تمام")


def test_binary_is_not_text() -> None:
    assert decode_text(b"\x00\x01\x02\x03" * 50) is None
    assert decode_text(bytes((i * 91 % 255) + 1 for i in range(300))) is None, "no zero byte, still not text"
