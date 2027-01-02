"""ADR-096: the file reader service itself: its door, its closed processes, its limits and what each
program makes of a real file.

The tests that need LibreOffice, ffmpeg or Tesseract skip where they are not installed;
``.github/workflows/file-reader-ci.yml`` runs them all inside the service's own image, with real
speech. Nothing here needs the network.
"""

from __future__ import annotations

import io
import json
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

pytest.importorskip("starlette")
pytestmark = pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the service runs on Linux only")

from aura_core.tasks.intake import read_attachment  # noqa: E402
from aura_file_reader.app import build_app  # noqa: E402
from aura_file_reader.limits import Limits  # noqa: E402
from aura_file_reader.programs import Programs  # noqa: E402

from . import samples  # noqa: E402

SECRET = "s" * 40
AUTH = {"Authorization": f"Bearer {SECRET}"}


def needs(*programs: str):
    missing = [p for p in programs if shutil.which(p) is None]
    return pytest.mark.skipif(bool(missing), reason=f"not installed: {', '.join(missing)}")


def _has(module: str) -> bool:
    try:
        __import__(module)
    except Exception:  # noqa: BLE001 - libarchive raises its own error without its library
        return False
    return True


needs_archive = pytest.mark.skipif(not _has("libarchive"), reason="libarchive is not installed")
needs_ole = pytest.mark.skipif(not _has("olefile"), reason="olefile is not installed")
needs_heif = pytest.mark.skipif(not _has("pillow_heif"), reason="pillow-heif is not installed")


@pytest.fixture
def root(tmp_path_factory):
    """As root a file's process runs as a user of its own, which cannot pass pytest's private folder."""
    import tempfile

    folder = Path(tempfile.mkdtemp(prefix="aura-reader-"))
    folder.chmod(0o755)
    yield folder / "files"
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def door(root):
    from starlette.testclient import TestClient

    def open_door(**limits):
        return TestClient(build_app(secret=SECRET, root=root, limits=Limits(**limits)))

    return open_door


def _read(client, name: str, data: bytes, **params) -> dict:
    made = client.post("/files", params={"name": name, "media_s": 1800, **params}, content=data, headers=AUTH)
    assert made.status_code == 202, made.text
    until = time.monotonic() + 90
    while time.monotonic() < until:
        found = client.get(f"/files/{made.json()['id']}", params={"wait": 20}, headers=AUTH).json()
        if found["state"] in ("done", "failed"):
            return found
    raise AssertionError("it never finished")


def _programs(tmp_path: Path, **kwargs) -> Programs:
    folder = tmp_path / "work"
    folder.mkdir(exist_ok=True)
    return Programs(folder, **{"media_s": 1800, "until": time.monotonic() + 60, **kwargs})


def _picture(text: str, size=(1000, 200)) -> "object":
    from PIL import Image, ImageDraw, ImageFont

    picture = Image.new("RGB", size, "white")
    try:
        font = ImageFont.load_default(size=48)
    except TypeError:  # an older Pillow
        font = ImageFont.load_default()
    ImageDraw.Draw(picture).text((30, 60), text, fill="black", font=font)
    return picture


def _bytes(picture, kind: str, **kwargs) -> bytes:
    out = io.BytesIO()
    picture.save(out, kind, **kwargs)
    return out.getvalue()


class TestDoor:
    def test_nobody_gets_in_without_the_secret(self, door) -> None:
        with door() as client:
            for headers in ({}, {"Authorization": "Bearer wrong"}, {"Authorization": SECRET}):
                assert client.post("/files", content=b"x", headers=headers).status_code == 401
                assert client.get("/files/abc", headers=headers).status_code == 401
                assert client.delete("/files/abc", headers=headers).status_code == 401

    def test_a_short_secret_never_starts(self, tmp_path) -> None:
        with pytest.raises(ValueError):
            build_app(secret="short", root=tmp_path, limits=Limits())

    def test_it_reads_hands_over_and_forgets(self, door, root) -> None:
        with door() as client:
            found = _read(client, "عرض.csv", "الاسم,السعر\nقلم,5\nدفتر,20\n".encode("cp1256"))
            assert found["state"] == "done" and "total 25" in found["read"]["text"] and "دفتر" in found["read"]["text"]
            folder = root / found["id"]
            assert not (folder / "file").exists(), "the file itself is gone as soon as it is read"
            assert client.delete(f"/files/{found['id']}", headers=AUTH).status_code == 204
            assert not folder.exists()
            assert client.get(f"/files/{found['id']}", headers=AUTH).status_code == 404

    def test_too_large_is_refused_while_it_arrives(self, door) -> None:
        with door(max_bytes=1000) as client:
            assert client.post("/files", content=b"x" * 1001, headers=AUTH).status_code == 413
            assert client.post("/files", content=iter([b"x" * 600, b"x" * 600]), headers=AUTH).status_code == 413

    def test_bad_numbers_are_refused(self, door) -> None:
        with door() as client:
            for params in ({"media_s": "x"}, {"max_chars": -1}, {"kind": "root"}):
                assert client.post("/files", params=params, content=b"x", headers=AUTH).status_code == 422


class TestClosedProcess:
    def _inside(self, tmp_path: Path, code: str) -> subprocess.CompletedProcess:
        script = f"from aura_file_reader.confine import confine\nconfine()\n{code}"
        from aura_file_reader import jobs

        return subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=30,
                              cwd=Path(jobs.__file__).parents[1])

    def test_no_network_for_it_or_anything_it_starts(self, tmp_path) -> None:
        said = self._inside(tmp_path, """
import socket, subprocess, sys
for family in (socket.AF_INET, socket.AF_INET6, socket.AF_NETLINK, 40):
    try:
        socket.socket(family, socket.SOCK_DGRAM)
    except PermissionError:
        print("closed")
socket.socket(socket.AF_UNIX).close()
child = "import socket\\ntry:\\n socket.socket()\\nexcept PermissionError:\\n print('closed')"
print(subprocess.run([sys.executable, "-c", child], capture_output=True, text=True).stdout.strip())
""")
        assert said.stdout.split() == ["closed"] * 5, said.stderr

    def test_a_file_that_takes_too_long_is_stopped_with_everything_it_started(self, tmp_path) -> None:
        import asyncio

        from aura_file_reader.jobs import _session, _stop_all

        async def go() -> list[int]:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-c", "import subprocess, time; subprocess.Popen(['sleep', '60']); time.sleep(60)",
                start_new_session=True)
            for _ in range(100):
                await asyncio.sleep(0.05)
                if len(_session(process.pid)) == 2:
                    break
            assert len(_session(process.pid)) == 2
            _stop_all(process.pid)
            await process.wait()
            await asyncio.sleep(0.2)
            return [pid for pid, size in _session(process.pid) if size]

        assert asyncio.run(go()) == []

    @pytest.mark.parametrize("limits, reason", [({"document_s": 1}, "time"), ({"memory_bytes": 5_000_000}, "memory")])
    def test_a_limit_is_a_reason(self, door, monkeypatch, limits, reason) -> None:
        # A table big enough to still be at it when the limit is looked at.
        data = b"a,b\n" + b"".join(b"%d,%d\n" % (n, n) for n in range(600_000))
        with door(**limits) as client:
            found = _read(client, "big.csv", data)
        assert (found["state"], found.get("reason")) == ("failed", reason)

    def test_the_service_has_no_secret_to_lose(self) -> None:
        """What a worker is started with holds nothing of the service's environment."""
        from aura_file_reader import jobs

        source = Path(jobs.__file__).read_text()
        assert "env=env" in source and "os.environ.copy" not in source and "READER_SECRET" not in source


@needs_archive
class TestArchives:
    def test_a_rar_is_opened_and_each_file_read(self, tmp_path) -> None:
        data = samples.rar({"offers/nile.txt": b"Nile Trade: 450", "prices.csv": b"item,price\nA,100\nB,350\n"})
        read = read_attachment("Suppliers.rar", data, opener=_programs(tmp_path))
        assert read.status == "read" and read.details["type"] == "rar" and read.details["files_read"] == 2
        assert "Nile Trade: 450" in read.text and "price: total 450" in read.text
        assert dict(read.files)["offers/nile.txt"] == "Nile Trade: 450"

    def test_a_path_that_climbs_out_goes_nowhere(self, tmp_path) -> None:
        read = read_attachment("x.rar", samples.rar({"../../etc/cron.d/evil.txt": b"x"}), opener=_programs(tmp_path))
        assert [m.name for m in read.members] == ["etc/cron.d/evil.txt"]
        assert list((tmp_path / "work").iterdir()) == [], "nothing is ever unpacked onto the disk"

    def test_limits_hold(self, tmp_path, monkeypatch) -> None:
        from aura_core.tasks import intake

        monkeypatch.setitem(intake.ZIP_LIMITS, "max_members", 3)
        many = read_attachment("many.rar", samples.rar({f"{n}.txt": b"x" for n in range(9)}), opener=_programs(tmp_path))
        assert len(many.members) == 3 and "only the first 3 files" in " ".join(many.notes)
        monkeypatch.setitem(intake.ZIP_LIMITS, "max_total_bytes", 10)
        big = read_attachment("big.rar", samples.rar({"a.txt": b"12345", "b.txt": b"x" * 20}), opener=_programs(tmp_path))
        assert big.status == "partly_read" and big.details["files_read"] == 1

    def test_a_broken_one_is_damaged(self, tmp_path) -> None:
        read = read_attachment("x.rar", samples.rar({"a.txt": b"hello"})[:30], opener=_programs(tmp_path))
        assert read.status == "unreadable"

    @needs("7z")
    def test_7z_and_its_password(self, tmp_path) -> None:
        (tmp_path / "a.txt").write_text("inside")
        for name, extra in (("open.7z", []), ("locked.7z", ["-psecret"]), ("sealed.7z", ["-psecret", "-mhe=on"])):
            subprocess.run(["7z", "a", *extra, str(tmp_path / name), str(tmp_path / "a.txt")], check=True, capture_output=True)
        got = {n: read_attachment(n, (tmp_path / n).read_bytes(), opener=_programs(tmp_path)) for n in ("open.7z", "locked.7z", "sealed.7z")}
        assert "inside" in got["open.7z"].text
        assert {n: r.details.get("reason") for n, r in got.items()} == {"open.7z": None, "locked.7z": "password", "sealed.7z": "password"}


@needs_ole
class TestOutlook:
    def test_a_message_reads_like_an_email(self, tmp_path) -> None:
        data = samples.outlook("عرض السعر", "Priya Shah", "priya@example.com", "Omar; Lina", "The price is 450.",
                               {"list.csv": b"item,price\nA,450\n"})
        read = read_attachment("Offer.msg", data, opener=_programs(tmp_path))
        for words in ("From: Priya Shah <priya@example.com>", "To: Omar, Lina", "28 Dec 2026 08:30", "Subject: عرض السعر",
                      "The price is 450.", "price: total 450"):
            assert words in read.text, words
        assert read.details["type"] == "msg" and read.details["files"] == 1


class TestDatabases:
    def test_tables_counts_and_first_rows(self, tmp_path) -> None:
        path = tmp_path / "shop.sqlite"
        with sqlite3.connect(path) as db:
            db.execute('CREATE TABLE "my orders" (id, item, photo)')
            db.executemany('INSERT INTO "my orders" VALUES (?, ?, ?)', [(n, f"item {n}", b"\x00" * 9) for n in range(50)])
            db.execute("CREATE TABLE empty (a)")
        db.close()
        read = read_attachment("shop.sqlite", path.read_bytes(), opener=_programs(tmp_path))
        assert "Table my orders (50 rows, first 20 shown)" in read.text and "19\titem 19\t(9 bytes)" in read.text
        assert "item 20" not in read.text and read.status == "partly_read" and read.details["tables"] == 2


class TestRecordings:
    """The words come from a stand-in here; the image's own test uses the real model."""

    @staticmethod
    def _tone(path: Path, seconds: int) -> bytes:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=duration={seconds}", str(path)], check=True)
        return path.read_bytes()

    @needs("ffmpeg", "ffprobe")
    def test_lines_have_times_and_a_repeated_one_is_dropped(self, tmp_path) -> None:
        said = [(0, 4, "صباح الخير"), (4, 9, "The supplier moved delivery to March."), *[(9, 10, "ووو")] * 6]
        steps = []
        programs = _programs(tmp_path, listen=lambda wav: (iter(said), "ar"), progress=lambda *p: steps.append(p))
        read = read_attachment("Team meeting.mp3", self._tone(tmp_path / "a.mp3", 70), opener=programs)
        assert "[0:04] The supplier moved delivery to March." in read.text and read.text.count("ووو") == 2
        assert read.status == "read" and read.details["seconds"] in (70, 71) and read.details["language"] == "ar"
        assert steps[0] == (0, 1, "minutes")

    @needs("ffmpeg", "ffprobe")
    def test_only_the_allowed_time_is_listened_to(self, tmp_path) -> None:
        heard = []

        def listen(wav):
            heard.append(wav.stat().st_size / 32_000)
            return iter([(0, 20, "x")]), "en"

        read = read_attachment("a.mp3", self._tone(tmp_path / "a.mp3", 40), opener=_programs(tmp_path, media_s=20, listen=listen))
        assert round(heard[0]) == 20 and read.status == "partly_read"
        assert read.details["reason"] == "seconds" and read.details["read_seconds"] == 20
        none = read_attachment("a.mp3", self._tone(tmp_path / "a.mp3", 5), opener=_programs(tmp_path, media_s=0))
        assert none.details["reason"] == "allowance"

    @needs("ffmpeg", "ffprobe")
    def test_when_time_runs_out_what_was_heard_is_kept(self, tmp_path) -> None:
        programs = _programs(tmp_path, until=time.monotonic() + 15, listen=lambda wav: (iter([(0, 5, "one"), (5, 9, "two")]), "en"))
        read = read_attachment("a.mp3", self._tone(tmp_path / "a.mp3", 30), opener=programs)
        assert "one" in read.text and "two" not in read.text and read.details["reason"] == "time"

    @needs("ffmpeg", "ffprobe")
    def test_silence_and_nonsense_say_so(self, tmp_path) -> None:
        silent = read_attachment("a.mp3", self._tone(tmp_path / "a.mp3", 5), opener=_programs(tmp_path, listen=lambda wav: (iter([]), "")))
        assert silent.details["reason"] == "no_text"
        broken = read_attachment("a.m4a", b"\x00\x00\x00\x20ftypM4A " + b"\0" * 400, opener=_programs(tmp_path))
        assert broken.details["reason"] == "damaged"

    def test_a_doubtful_language_is_one_that_people_here_speak(self) -> None:
        from aura_file_reader.programs import spoken_language

        assert spoken_language("la", 0.4, {"la": 0.4, "ar": 0.3, "en": 0.1}) == "ar"
        assert spoken_language("cy", 0.5, {"cy": 0.5, "en": 0.2}) == "en"
        assert spoken_language("fr", 0.97, {"fr": 0.97}) == "fr"
        assert spoken_language("ar", 0.3, {"ar": 0.3}) == "ar"

    @needs("ffmpeg", "ffprobe", "tesseract")
    def test_a_film_gives_its_sound_and_the_words_in_its_pictures(self, tmp_path, monkeypatch) -> None:
        monkeypatch.setenv("OMP_THREAD_LIMIT", "2")  # as the service sets it for each file's process
        (tmp_path / "s.png").write_bytes(_bytes(_picture("SALE 50 PERCENT"), "PNG"))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-t", "12", "-i", str(tmp_path / "s.png"), "-f", "lavfi",
                        "-i", "sine=duration=12", "-pix_fmt", "yuv420p", "-c:v", "mpeg4", str(tmp_path / "f.mp4")], check=True)
        programs = _programs(tmp_path, until=time.monotonic() + 300, listen=lambda wav: (iter([(0, 3, "Welcome to the shop")]), "en"))
        read = read_attachment("Shop tour.mp4", (tmp_path / "f.mp4").read_bytes(), opener=programs)
        assert "Welcome to the shop" in read.text and read.text.count("SALE") == 1
        assert read.details["pictures"] == 12 and read.details["family"] == "video"


@needs("tesseract")
class TestPictures:
    def test_the_words_in_a_picture_and_only_those(self, tmp_path) -> None:
        read = read_attachment("sign.png", _bytes(_picture("OPEN UNTIL 9"), "PNG"), opener=_programs(tmp_path))
        assert "OPEN UNTIL" in read.text and read.details["words_only"] is True
        blank = read_attachment("b.png", _bytes(_picture(""), "PNG"), opener=_programs(tmp_path))
        assert blank.details["reason"] == "no_text"

    @needs_heif
    def test_an_iphone_photo(self, tmp_path) -> None:
        import pillow_heif

        pillow_heif.register_heif_opener()
        read = read_attachment("IMG_1.HEIC", _bytes(_picture("OPEN UNTIL 9"), "HEIF"), opener=_programs(tmp_path))
        assert read.details["type"] == "heic" and "OPEN UNTIL" in read.text

    def test_a_small_file_that_claims_a_huge_picture_is_not_opened(self, tmp_path, monkeypatch) -> None:
        from aura_file_reader import programs

        monkeypatch.setattr(programs, "MAX_PIXELS", 1000)
        read = read_attachment("a.png", _bytes(_picture("x"), "PNG"), opener=_programs(tmp_path))
        assert read.details["reason"] == "too_large"


@needs("soffice")
class TestOlderOffice:
    def test_word_and_excel_97(self, door, tmp_path) -> None:
        (tmp_path / "a.csv").write_text("item,price\nA,100\nB,350\n")
        (tmp_path / "a.txt").write_text("مرحبا\nThe notice period is two months.\n", encoding="utf-8")
        for source, target in (("a.csv", "xls"), ("a.txt", "doc:MS Word 97")):
            subprocess.run(["soffice", "--headless", f"-env:UserInstallation=file://{tmp_path}/office", "--convert-to", target,
                            "--outdir", str(tmp_path), str(tmp_path / source)], check=True, capture_output=True, timeout=90)
        with door() as client:
            sheet = _read(client, "Budget 2019.xls", (tmp_path / "a.xls").read_bytes())["read"]
            letter = _read(client, "Lease.doc", (tmp_path / "a.doc").read_bytes())["read"]
        assert sheet["details"]["type"] == "xls" and "total 450" in sheet["text"]
        assert letter["details"]["type"] == "doc" and "two months" in letter["text"] and "مرحبا" in letter["text"]

    def test_a_broken_one_is_damaged(self, tmp_path) -> None:
        data = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600 + "WordDocument".encode("utf-16-le") + b"\0" * 600
        assert read_attachment("x.doc", data, opener=_programs(tmp_path)).details["reason"] == "damaged"


def test_the_answer_is_whole_or_absent(tmp_path) -> None:
    from aura_file_reader.worker import _write

    _write(tmp_path / "answer.json", {"a": "ب"})
    assert json.loads((tmp_path / "answer.json").read_text(encoding="utf-8")) == {"a": "ب"}
    assert [p.name for p in tmp_path.iterdir()] == ["answer.json"]


def test_it_listens_on_both_kinds_of_address() -> None:
    import socket

    from aura_file_reader.__main__ import listening

    with listening(0) as door:
        port = door.getsockname()[1]
        for family, host in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            if family == socket.AF_INET6 and door.family != socket.AF_INET6:
                continue
            with socket.socket(family) as caller:
                caller.settimeout(5)
                caller.connect((host, port))
