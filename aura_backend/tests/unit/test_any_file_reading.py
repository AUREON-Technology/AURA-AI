"""ADR-095: one reader for every file a person adds, and what it says about the ones it cannot read."""

from __future__ import annotations

import bz2
import csv
import gzip
import io
import json
import lzma
import tarfile
import zipfile
from email.message import EmailMessage

import pytest

from aura_core.knowledge.rich_text import odf_sheets, odf_text, rtf_text
from aura_core.knowledge.table_totals import summarise_table
from aura_core.tasks.file_reading import FileReading
from aura_core.tasks.intake import ZIP_LIMITS, read_attachment
from tests.unit.test_docx_pptx_xlsx_readers import _docx, _xlsx

PROGRAM = b"MZ\x90\x00\x03\x00\x00\x00"
PNG = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\x00" * 20


def _zip(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return out.getvalue()


def _tar(members: dict[str, bytes], mode: str = "w") -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode=mode) as archive:
        for name, data in members.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            archive.addfile(entry, io.BytesIO(data))
    return out.getvalue()


class TestTables:
    def test_an_arabic_csv_from_an_older_windows_program_keeps_its_words(self) -> None:
        text = "الاسم,المبلغ\nأحمد,1200\nمنى,900\n"
        read = read_attachment("عملاء.csv", text.encode("windows-1256"))
        assert read.status == "read" and read.kind == "csv"
        assert "أحمد" in read.text and "ÇáÇÓã" not in read.text
        assert read.details["encoding"] == "windows-1256"

    def test_totals_cover_every_row_and_come_first(self) -> None:
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(["item", "price"])
        for i in range(1, 20_001):
            writer.writerow([f"item {i}", f"{i}.10"])
        read = read_attachment("prices.csv", out.getvalue().encode())
        assert read.details["rows"] == 20_000
        expected = sum(range(1, 20_001)) + 2000
        assert f"total {expected:,}" in read.text[: read.details["summary_chars"]]
        assert read.files == (("prices.csv", out.getvalue()),), "the workspace gets the file itself"

    def test_a_total_row_is_not_added_twice(self) -> None:
        for word in ("Total", "الإجمالي", "اجمالي", "Grand total:"):
            summary = summarise_table(["name", "amount"], [["a", 10], ["b", 20], [word, 30]])
            assert str(summary.totals[0].total) == "30" and summary.total_rows == 1, word

    def test_decimals_add_up_exactly_and_money_marks_are_understood(self) -> None:
        rows = [["a", 0.1], ["b", 0.2], ["c", "1,234.50 EGP"], ["d", "(4.5)"], ["e", "٣٠٫٥"], ["f", "$5"]]
        total = summarise_table(["name", "amount"], rows).totals[0]
        assert str(total.total) == "1265.80" and total.count == 6

    def test_codes_and_years_are_not_added_up(self) -> None:
        rows = [["0101", 1001, 2024, 5], ["0102", 1002, 2025, 7]]
        summary = summarise_table(["branch", "customer id", "السنة", "qty"], rows)
        assert [c.name for c in summary.totals] == ["qty"]

    def test_a_word_or_two_in_a_number_column_is_skipped_and_said(self) -> None:
        rows = [["a", i] for i in range(20)] + [["z", "n/a"]]
        summary = summarise_table(["name", "amount"], rows)
        assert summary.totals[0].skipped == 1 and "1 cells are not numbers" in summary.text()

    def test_a_workbook_gets_totals_for_each_sheet(self) -> None:
        def sheet(*rows: tuple[str, float]) -> str:
            cells = "".join(f'<row r="{n}"><c r="A{n}" t="inlineStr"><is><t>{a}</t></is></c><c r="B{n}"><v>{b}</v></c></row>'
                            for n, (a, b) in enumerate(rows, start=2))
            head = ('<row r="1"><c r="A1" t="inlineStr"><is><t>Item</t></is></c>'
                    '<c r="B1" t="inlineStr"><is><t>Cost</t></is></c></row>')
            return ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                    f"<sheetData>{head}{cells}</sheetData></worksheet>")

        read = read_attachment("b.xlsx", _xlsx([("Jan", sheet(("x", 1), ("y", 2))), ("Feb", sheet(("z", 40)))]))
        assert read.details["sheets"] == 2 and read.details["rows"] == 3
        top = read.text[: read.details["summary_chars"]]
        assert "Sheet 'Jan'" in top and "total 3," in top and "total 40," in top
        assert [b.section for b in read.blocks] == [None, "Jan", "Feb"]


class TestWords:
    def test_an_email_gives_its_message_and_its_attachments(self) -> None:
        mail = EmailMessage()
        mail["From"], mail["To"], mail["Subject"] = "sara@example.com", "omar@example.com", "عرض السعر"
        mail.set_content("The price is 900.")
        mail.add_attachment(_docx("<w:p><w:r><w:t>Delivery in March.</w:t></w:r></w:p>"), maintype="application",
                            subtype="octet-stream", filename="offer.docx")
        mail.add_attachment(PNG, maintype="image", subtype="png", filename="stamp.png")
        read = read_attachment("offer.eml", mail.as_bytes())
        assert read.kind == "eml" and read.status == "partly_read"
        assert "Subject: عرض السعر" in read.text and "The price is 900." in read.text
        assert "Delivery in March." in read.text and "base64" not in read.text
        assert (read.details["files"], read.details["files_read"]) == (2, 1)

    def test_an_email_with_only_html_gives_its_words(self) -> None:
        mail = EmailMessage()
        mail["From"], mail["Subject"] = "a@example.com", "Hi"
        mail.set_content("<html><body><p>See <b>you</b> Sunday</p></body></html>", subtype="html")
        read = read_attachment("m.eml", mail.as_bytes())
        assert read.status == "read" and "See you Sunday" in read.text and "<p>" not in read.text

    def test_an_email_in_an_older_arabic_alphabet(self) -> None:
        raw = b"From: a@example.com\r\nSubject: x\r\nMIME-Version: 1.0\r\nContent-Type: text/plain\r\n\r\n" + \
            "موعد التسليم يوم الأحد".encode("windows-1256")
        assert "موعد التسليم يوم الأحد" in read_attachment("m.eml", raw).text

    def test_a_book_is_read_in_its_reading_order(self) -> None:
        opf = (b'<package xmlns="http://www.idpf.org/2007/opf"><metadata><dc:title xmlns:dc="d">Nile</dc:title></metadata>'
               b'<manifest><item id="two" href="b.xhtml"/><item id="one" href="a%20b.xhtml"/></manifest>'
               b'<spine><itemref idref="one"/><itemref idref="two"/></spine></package>')
        read = read_attachment("nile.epub", _zip({
            "mimetype": b"application/epub+zip",
            "META-INF/container.xml": b'<container><rootfiles><rootfile full-path="O/c.opf"/></rootfiles></container>',
            "O/c.opf": opf, "O/b.xhtml": b"<html><body>Second</body></html>",
            "O/a b.xhtml": b"<html><head><title>t</title></head><body>First</body></html>"}))
        assert read.status == "read" and read.details["chapters"] == 2
        assert read.text == "Title: Nile\n\nFirst\n\nSecond"

    def test_a_notebook_and_a_web_page_are_words_in_a_chat_and_code_in_a_project(self) -> None:
        notebook = json.dumps({"cells": [
            {"cell_type": "markdown", "source": ["# Sales"]},
            {"cell_type": "code", "source": "print(7)", "outputs": [
                {"text": ["7\n"]}, {"data": {"image/png": "iVBORw0KGgo" * 50}}]}]}).encode()
        read = read_attachment("n.ipynb", notebook)
        assert "# Sales" in read.text and "Result:\n7" in read.text and "iVBOR" not in read.text
        kept = read_attachment("n.ipynb", notebook, keep_source=True)
        assert kept.text == notebook.decode() and kept.files[0][0] == "n.ipynb"
        page = b"<html><head><style>p{}</style></head><body><p>Hello</p><script>var a</script></body></html>"
        assert read_attachment("p.html", page).text == "Hello"
        assert read_attachment("p.html", page, keep_source=True).text == page.decode()

    def test_rtf_gives_its_words_in_arabic_and_english(self) -> None:
        data = (rb"{\rtf1\ansi\ansicpg1256{\fonttbl{\f0\fcharset178 Arial;}}{\*\generator Word;}"
                rb"\f0 Hello \'e3\'d1\'cd\'c8\'c7\par\u1587?\u1604?\u1575?\u1605?{\pict 89504e47}\par}")
        assert rtf_text(data) == "Hello مرحبا\nسلام"

    def test_opendocument_text_and_sheets(self) -> None:
        ns = ('xmlns:office="o" xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
              'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0"')
        odt = _zip({"mimetype": b"application/vnd.oasis.opendocument.text", "content.xml": (
            f"<office:d {ns}><text:h>Report</text:h><text:p>One<text:tab/>two</text:p></office:d>").encode()})
        assert odf_text(odt)[0] == "Report\nOne\ttwo"
        assert read_attachment("r.odt", odt).status == "read"
        ods = _zip({"mimetype": b"application/vnd.oasis.opendocument.spreadsheet", "content.xml": (
            f'<office:d {ns}><table:table table:name="Jan"><table:table-row><table:table-cell><text:p>Item</text:p>'
            '</table:table-cell><table:table-cell><text:p>Cost</text:p></table:table-cell></table:table-row>'
            '<table:table-row table:number-rows-repeated="3"><table:table-cell><text:p>x</text:p></table:table-cell>'
            '<table:table-cell office:value-type="float" office:value="2.5"><text:p>2,5</text:p></table:table-cell>'
            '</table:table-row><table:table-row table:number-rows-repeated="1048570"><table:table-cell '
            'table:number-columns-repeated="16384"/></table:table-row></table:table></office:d>').encode()})
        (sheet,) = odf_sheets(ods, max_rows=100)
        assert sheet.name == "Jan" and sheet.rows[1:] == (("x", 2.5),) * 3
        assert "total 7.5" in read_attachment("r.ods", ods).text

    def test_a_repeated_sheet_row_stops_at_the_limit(self) -> None:
        ns = 'xmlns:office="o" xmlns:text="t" xmlns:table="tb"'
        ods = _zip({"mimetype": b"application/vnd.oasis.opendocument.spreadsheet", "content.xml": (
            f'<office:d {ns}><table:table table:name="A"><table:table-row table:number-rows-repeated="900000000">'
            '<table:table-cell table:number-columns-repeated="900000000"><text:p>x</text:p></table:table-cell>'
            "</table:table-row></table:table></office:d>").encode()})
        (sheet,) = odf_sheets(ods, max_rows=10, max_cells=50_000)
        assert sheet.truncated and len(sheet.rows) <= 10 and len(sheet.rows[0]) <= 16_384


class TestArchives:
    def test_an_archive_inside_an_archive_is_opened_once(self) -> None:
        deepest = _zip({"c.txt": b"three deep"})
        read = read_attachment("a.zip", _zip({"b.zip": _zip({"b.txt": b"two deep", "c.zip": deepest}), "a.txt": b"top"}))
        assert "top" in read.text and "two deep" in read.text and "three deep" not in read.text
        assert dict(read.files)["b.zip/b.txt"] == "two deep"

    @pytest.mark.parametrize(("name", "mode"), [("s.tar", "w"), ("s.tar.gz", "w:gz"), ("s.tar.bz2", "w:bz2"), ("s.tar.xz", "w:xz")])
    def test_tar_archives_are_opened(self, name: str, mode: str) -> None:
        read = read_attachment(name, _tar({"src/main.py": b"print(1)\n", "../up.txt": b"safe"}, mode))
        assert read.status == "read" and dict(read.files) == {"src/main.py": "print(1)\n", "up.txt": "safe"}

    def test_a_single_compressed_file_is_read_as_itself(self) -> None:
        for name, pack in (("a.log.gz", gzip.compress), ("a.log.bz2", bz2.compress), ("a.log.xz", lzma.compress)):
            read = read_attachment(name, pack(b"line one\n"))
            assert read.status == "read" and read.text == "line one\n" and read.files[0][0] == "a.log", name

    def test_everything_nested_shares_one_budget(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(ZIP_LIMITS, "max_total_bytes", 2_000_000)
        part = _zip({f"{i}.txt": b"a" * 400_000 for i in range(4)})
        read = read_attachment("bomb.zip", _zip({f"{i}.zip": part for i in range(4)}))
        assert len(read.text) < 2_100_000 and read.status == "partly_read"
        assert any("limit" in note for note in read.notes) or any("limit" in m.note for m in read.members)

    def test_a_compressed_stream_stops_at_the_limit(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setitem(ZIP_LIMITS, "max_total_bytes", 1_000_000)
        read = read_attachment("big.gz", gzip.compress(b"a" * 30_000_000))
        assert read.status == "unreadable" and read.details["reason"] == "too_large"

    def test_what_a_mac_adds_is_not_listed(self) -> None:
        read = read_attachment("m.zip", _zip({"a.txt": b"hi", "__MACOSX/._a.txt": b"\x00\x05", ".DS_Store": b"\x00"}))
        assert [m.name for m in read.members] == ["a.txt"] and read.status == "read"


class TestWhatCannotBeRead:
    @pytest.mark.parametrize(("name", "data", "reason", "label"), [
        ("Logo.fig", b"fig-kiwi\x00\x01", "unsupported", "Figma design"),
        ("Invoice.pdf", PROGRAM, "program", "Windows program"),
        ("call.mp3", b"ID3\x04\0\0\0\0\0\0\0", "needs_converter", "MP3 recording"),
        ("old.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "Workbook".encode("utf-16-le"), "needs_converter", "Excel 97 workbook"),
        ("x.docx", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + "EncryptedPackage".encode("utf-16-le"), "password",
         "Office file with a password"),
        ("x.docx", b"PK\x03\x04 cut short", "damaged", "ZIP archive"),
        ("blank.txt", b"  \n ", "empty", "text"), ("none.txt", b"", "empty", "empty file"),
        ("photo.png", PNG, "unsupported", "PNG picture"),
    ])
    def test_it_is_named_with_its_type_and_the_reason(self, name: str, data: bytes, reason: str, label: str) -> None:
        read = read_attachment(name, data)
        assert read.status == "unreadable" and read.text == "" and len(read.notes) == 1
        assert (read.details["reason"], read.details["label"]) == (reason, label)

    def test_a_program_named_like_a_document_is_called_out(self) -> None:
        read = read_attachment("Invoice.pdf", PROGRAM)
        assert read.details["claimed"] == "pdf"
        assert "not a PDF file, it is a Windows program" in read.notes[0]

    def test_a_locked_archive_says_so(self) -> None:
        data = bytearray(_zip({"a.txt": b"secret"}))
        data[6] |= 1                                                   # local header flag
        data[data.index(b"PK\x01\x02") + 8] |= 1                       # central directory flag
        read = read_attachment("a.zip", bytes(data))
        assert read.status == "unreadable" and read.details["reason"] == "password"

    def test_a_very_long_file_is_cut_and_says_so(self) -> None:
        read = read_attachment("big.txt", ("line\n" * 5_000).encode(), max_chars=5_000)
        assert read.status == "partly_read" and len(read.text) <= 5_000 and read.text.endswith("line")
        assert read.details["reason"] == "cut" and read.details["full_chars"] == 25_000


async def test_a_picture_goes_to_the_ocr_engine_and_a_failure_keeps_the_name() -> None:
    class Ocr:
        text = "SALE 50%"

        async def image_text(self, image: bytes, *, page: int) -> str:
            return self.text

    ocr = Ocr()
    reading = FileReading(ocr=lambda: ocr)
    read = await reading.read("sign.png", PNG)
    assert read.status == "read" and read.text == "SALE 50%" and read.details["label"] == "PNG picture"
    ocr.text = ""
    read = await reading.read("sign.png", PNG)
    assert read.status == "unreadable" and read.details["reason"] == "no_text"
