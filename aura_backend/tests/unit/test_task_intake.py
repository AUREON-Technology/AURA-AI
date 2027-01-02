"""Reading a project attachment of any type (owner decision D-5, audit COMP-006, ADR-064).

Everything the platform can already read (PDF, DOCX/PPTX/XLSX, any text) is read in full; a ZIP is
opened one level deep within limits; everything else -- images, audio, other binaries -- is
accepted and named, with its contents reported unreadable rather than guessed or dropped. ADR-095
opens an archive inside the ZIP once more; ``test_any_file_reading.py`` covers what it added.
"""

from __future__ import annotations

import io
import zipfile

from aura_core.tasks.intake import ZIP_LIMITS, read_attachment
from tests.unit.test_docx_pptx_xlsx_readers import _docx, _xlsx

W_P = '<w:p><w:r><w:t>{}</w:t></w:r></w:p>'


def _zip(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def test_a_text_file_is_read_in_full() -> None:
    read = read_attachment("spec.md", "# Spec\n\nمرحبا — build a todo API.\n".encode("utf-8"))
    assert read.status == "read" and read.kind == "text"
    assert "build a todo API" in read.text and "مرحبا" in read.text


def test_a_docx_is_read() -> None:
    read = read_attachment("spec.docx", _docx(W_P.format("The API must page results.")))
    assert read.status == "read" and read.kind == "docx"
    assert "The API must page results." in read.text


def test_an_xlsx_is_read() -> None:
    sheet = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
             '<sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>endpoint</t></is></c></row>'
             '<row r="2"><c r="A2" t="inlineStr"><is><t>/todos</t></is></c></row></sheetData></worksheet>')
    read = read_attachment("endpoints.xlsx", _xlsx([("API", sheet)]))
    assert read.status == "read" and read.kind == "xlsx"
    assert "/todos" in read.text


def test_binaries_are_attached_but_unreadable() -> None:
    for name, data in (("logo.png", b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"),
                       ("memo.mp3", b"ID3\x04\x00\x00\x00\x00\x00\x00binary\x00audio"),
                       ("tool.exe", b"MZ\x90\x00\x03\x00\x00\x00")):
        read = read_attachment(name, data)
        assert read.status == "unreadable", name
        assert read.text == ""
        assert read.notes, f"{name}: the person and the analyst are told why"


def test_zip_members_are_read_and_an_archive_inside_is_opened_once() -> None:
    data = _zip({
        "spec/README.md": b"# Read me\n",
        "spec/requirements.docx": _docx(W_P.format("Support CSV export.")),
        "assets/logo.png": b"\x89PNG\r\n\x1a\n\x00\x00",
        "inner.zip": _zip({"x.txt": b"one deeper", "deep.zip": _zip({"z.txt": b"too deep"})}),
        "renamed.dat": _zip({"y.txt": b"also opened"}),
    })
    read = read_attachment("materials.zip", data)
    assert read.kind == "zip" and read.status == "partly_read"
    by_name = {m.name: m for m in read.members}
    assert by_name["spec/README.md"].status == "read"
    assert by_name["spec/requirements.docx"].status == "read"
    assert by_name["assets/logo.png"].status == "unreadable"
    assert by_name["inner.zip"].status == "partly_read", "opened once, and no deeper"
    assert by_name["renamed.dat"].status == "read", "whatever its name"
    assert "one deeper" in read.text and "also opened" in read.text and "too deep" not in read.text
    assert "Support CSV export." in read.text and "# Read me" in read.text
    assert "== spec/README.md ==" in read.text, "each member is labelled in the text"


def test_zip_member_names_are_made_safe() -> None:
    data = _zip({"../../etc/passwd": b"root:x", "/abs/path.txt": b"abs", "ok/../fine.txt": b"fine"})
    read = read_attachment("evil.zip", data)
    names = [m.name for m in read.members]
    for name in names:
        assert not name.startswith("/") and ".." not in name.split("/"), name
    assert "root:x" in read.text, "the content is still read, under a safe name"


def test_a_zip_that_expands_past_the_limit_stops_there() -> None:
    big = b"a" * (ZIP_LIMITS["max_total_bytes"] // 4 + 1)
    data = _zip({f"part{i}.txt": big for i in range(6)})
    assert len(data) < 1_000_000, "a small archive"
    read = read_attachment("bomb.zip", data)
    total = sum(len(m.name) for m in read.members)  # noqa: F841 - names only
    assert any("limit" in note for note in read.notes)
    assert len(read.text) <= ZIP_LIMITS["max_total_bytes"] + 10_000


def test_an_empty_or_corrupt_zip_is_unreadable_not_a_crash() -> None:
    read = read_attachment("broken.zip", b"PK\x03\x04not really a zip")
    assert read.status == "unreadable" and read.notes


# -- Phase 6 (ADR-066): an image's text, when the deployment has an OCR engine -------------

import asyncio  # noqa: E402

from aura_core.tasks.intake import is_image, ocr_image_attachment  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20


class _Ocr:
    def __init__(self, text: str = "", error: Exception | None = None) -> None:
        self.text, self.error = text, error

    async def image_text(self, image, *, page):
        if self.error:
            raise self.error
        return self.text


def test_images_are_recognised_by_their_bytes() -> None:
    assert is_image(PNG) and is_image(b"\xff\xd8\xff\xe0jpeg") and is_image(b"GIF89a....")
    assert not is_image(b"%PDF-1.7") and not is_image(b"plain text")


def test_an_image_is_read_through_the_ocr_engine() -> None:
    read = asyncio.run(ocr_image_attachment("whiteboard.png", PNG, _Ocr("Login -> Dashboard -> Settings")))
    assert read.status == "read" and read.kind == "image"
    assert "Login -> Dashboard" in read.text


def test_an_ocr_failure_leaves_the_image_unreadable_with_the_reason() -> None:
    read = asyncio.run(ocr_image_attachment("x.png", PNG, _Ocr(error=RuntimeError("engine down"))))
    assert read.status == "unreadable" and any("could not be read" in n for n in read.notes)
    blank = asyncio.run(ocr_image_attachment("blank.png", PNG, _Ocr("   ")))
    assert blank.status == "unreadable"
