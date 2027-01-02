"""What opens each type of file AURA's own reader cannot (:class:`aura_core.tasks.intake.Opener`).

Runs only inside ``worker.py``'s closed process. Every program gets a file by its path, a time limit
and no shell; its output is a file here, never a command line.
"""

from __future__ import annotations

import io
import json
import math
import re
import subprocess
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

from aura_core.knowledge.file_types import FileType
from aura_core.tasks.intake import ZIP_LIMITS, Opened

__all__ = ["Programs", "MAX_PIXELS", "MAX_FILM_PICTURES"]

#: The largest picture opened. A small file can claim any size.
MAX_PIXELS = 50_000_000
#: Pictures taken from a film.
MAX_FILM_PICTURES = 12

#: What LibreOffice turns each older or other Office type into.
_OFFICE = {
    "doc": "docx", "wpd": "docx", "pages": "docx", "xls": "xlsx", "xlsb": "xlsx", "numbers": "xlsx",
    "ppt": "pptx", "key": "pptx",
}
_ARCHIVES = frozenset({"rar", "7z", "zst", "cab"})
_SQLITE_TABLES, _SQLITE_ROWS = 50, 20

Progress = Callable[[int, int, str], None]


class Programs:
    """``folder``: an empty folder that is this file's alone. ``media_s``: how much of a recording
    may be listened to. ``until``: when to stop and keep what there is (``time.monotonic``)."""

    def __init__(self, folder: Path, *, media_s: int, until: float, progress: Progress = lambda *_: None,
                 listen: Callable[..., Any] | None = None) -> None:
        self._folder = folder
        self._media_s = max(0, int(media_s))
        self._until = until
        self._progress = progress
        self._listen = listen or _whisper
        self._n = 0

    # -- plumbing ---------------------------------------------------------------------------

    def _path(self, suffix: str) -> Path:
        self._n += 1
        return self._folder / f"f{self._n}{suffix}"

    def _put(self, data: bytes, suffix: str) -> Path:
        path = self._path(suffix)
        path.write_bytes(data)
        return path

    def _left(self, most: float) -> float:
        return max(1.0, min(most, self._until - time.monotonic()))

    def _run(self, command: list[str], *, most_s: float) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              timeout=self._left(most_s), check=False, cwd=self._folder)

    # -- the port ---------------------------------------------------------------------------

    def open(self, name: str, kind: FileType, data: bytes) -> Opened | None:
        if kind.code in _OFFICE:
            return self._office(kind, data)
        if kind.code in _ARCHIVES:
            return self._archive(data)
        if kind.code == "msg":
            return self._outlook(data)
        if kind.code == "sketch":
            return self._sketch(data)
        if kind.family == "image" or kind.code == "psd":
            return self._picture(data)
        if kind.code == "sqlite":
            return self._database(data)
        if kind.family in ("audio", "video"):
            return self._recording(data, film=kind.family == "video")
        return None

    # -- documents --------------------------------------------------------------------------

    def _office(self, kind: FileType, data: bytes) -> Opened:
        if _broken_office(data):
            return Opened(reason="damaged", notes=("attached, but it is damaged",))
        target = _OFFICE[kind.code]
        source = self._put(data, f".{kind.code}")
        out = self._path("-out")
        out.mkdir()
        try:
            self._run([
                "soffice", "--headless", "--norestore", "--nolockcheck", "--nodefault", "--nofirststartwizard",
                f"-env:UserInstallation=file://{self._folder}/office", "--convert-to", target,
                "--outdir", str(out), str(source),
            ], most_s=600)
        except subprocess.TimeoutExpired:
            return Opened(reason="time", notes=("attached, but it took too long to convert",))
        made = out / f"{source.stem}.{target}"
        if not made.is_file() or not made.stat().st_size:
            # Apple's newer files often carry only a picture of themselves.
            preview = self._preview(data, (r"(?i)^QuickLook/Preview\.pdf$",)) if kind.code in ("pages", "numbers", "key") else None
            if preview is not None:
                return Opened(name="preview.pdf", data=preview)
            if _locked_office(data):
                return Opened(reason="password", notes=("attached, but it is locked with a password",))
            return Opened(reason="damaged", notes=("attached, but it could not be converted",))
        return Opened(name=f"converted.{target}", data=made.read_bytes())

    def _outlook(self, data: bytes) -> Opened:
        return Opened(name="message.eml", data=outlook_as_eml(data))

    def _preview(self, data: bytes, patterns: tuple[str, ...]) -> bytes | None:
        """A picture or PDF of itself that an app stored inside its own ZIP."""
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                for pattern in patterns:
                    for entry in archive.infolist():
                        if re.match(pattern, entry.filename) and entry.file_size <= ZIP_LIMITS["max_member_bytes"]:
                            with archive.open(entry) as handle:
                                return handle.read(ZIP_LIMITS["max_member_bytes"])
        except (zipfile.BadZipFile, RuntimeError, OSError):
            pass
        return None

    # -- archives ---------------------------------------------------------------------------

    def _archive(self, data: bytes) -> Opened:
        """Listed and unpacked in memory, never onto the disk, so a path or a link inside it has
        nowhere to lead."""
        import libarchive

        sources: list[Any] = []
        left, cut = ZIP_LIMITS["max_total_bytes"], False
        try:
            with libarchive.memory_reader(data) as entries:
                for entry in entries:
                    if not entry.isfile:
                        continue
                    if len(sources) > ZIP_LIMITS["max_members"]:
                        sources.append((entry.pathname, 0, io.BytesIO, False))  # counted, not read
                        if len(sources) >= 10_000:
                            break
                        continue
                    size = entry.size or 0
                    if size > ZIP_LIMITS["max_member_bytes"]:
                        sources.append((entry.pathname, size, io.BytesIO, False))
                        continue
                    body = bytearray()
                    for block in entry.get_blocks():
                        body += block
                        if len(body) > left:
                            cut = True
                            break
                    if cut:
                        break
                    left -= len(body)
                    sources.append((entry.pathname, len(body), (lambda b=bytes(body): io.BytesIO(b)), False))
        except libarchive.ArchiveError as exc:
            said = str(exc).lower()
            locked = "passphrase" in said or "encrypted" in said or "password" in said
            if not sources:
                why = "it is locked with a password" if locked else "it is damaged or not a complete archive"
                return Opened(reason="password" if locked else "damaged", notes=(f"attached, but {why}",))
            if locked:
                sources.append(("(locked files)", 0, io.BytesIO, True))
            else:
                cut = True
        return Opened(sources=tuple(sources), reason="too_large" if cut else "")

    # -- pictures ---------------------------------------------------------------------------

    def _words(self, picture: Any) -> str:
        """The words in an open picture. Arabic and English."""
        import asyncio

        out = io.BytesIO()
        picture.convert("RGB").save(out, "PNG")
        return asyncio.run(_ocr().image_text(out.getvalue(), page=1)).strip()

    def _picture(self, data: bytes) -> Opened:
        from PIL import Image, ImageOps

        Image.MAX_IMAGE_PIXELS = None  # its own check, below, answers instead of warning
        try:
            import pillow_heif

            pillow_heif.register_heif_opener()
        except ImportError:
            pass
        try:
            with Image.open(io.BytesIO(data)) as picture:
                if picture.width * picture.height > MAX_PIXELS:
                    return Opened(reason="too_large", notes=("attached, but the picture is too large to open",))
                pages = min(int(getattr(picture, "n_frames", 1) or 1), 50) if picture.format == "TIFF" else 1
                found = []
                for page in range(pages):
                    picture.seek(page)
                    text = self._words(ImageOps.exif_transpose(picture) or picture)
                    if text:
                        found.append(f"Page {page + 1}\n{text}" if pages > 1 else text)
                    if pages > 1:
                        self._progress(page + 1, pages, "pages")
        except Exception as exc:  # noqa: BLE001 - whatever a picture's decoder raises
            return Opened(reason="damaged", notes=(f"attached, but the picture could not be opened ({type(exc).__name__})",))
        if not found:
            return Opened(reason="no_text", notes=("there are no words in the picture that could be read",))
        return Opened(text="\n\n".join(found), details={"words_only": True, "pages": pages if pages > 1 else 0},
                      notes=("only the words in the picture were read, not what it shows",))

    def _sketch(self, data: bytes) -> Opened | None:
        preview = self._preview(data, (r"(?i)^previews/preview\.png$",))
        return self._picture(preview) if preview else None

    # -- databases --------------------------------------------------------------------------

    def _database(self, data: bytes) -> Opened:
        """Every table with its columns, how many rows it has and the first of them."""
        import sqlite3

        path = self._put(data, ".sqlite")
        out, more = [], 0
        try:
            with sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                # Stops a query that a crafted file makes endless.
                db.set_progress_handler(lambda: time.monotonic() > self._until, 100_000)
                tables = [name for name, sql in db.execute(
                    "SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")
                    if not str(sql or "").lstrip().upper().startswith("CREATE VIRTUAL")]
                more = max(0, len(tables) - _SQLITE_TABLES)
                for table in tables[:_SQLITE_TABLES]:
                    quoted = '"' + table.replace('"', '""') + '"'
                    count = db.execute(f"SELECT count(*) FROM {quoted}").fetchone()[0]
                    rows = db.execute(f"SELECT * FROM {quoted} LIMIT {_SQLITE_ROWS}")
                    lines = ["\t".join(c[0] for c in rows.description)]
                    lines += ["\t".join(_cell(v) for v in row) for row in rows]
                    shown = f", first {_SQLITE_ROWS} shown" if count > _SQLITE_ROWS else ""
                    out.append(f"## Table {table} ({count:,} rows{shown})\n" + "\n".join(lines))
        except sqlite3.Error:
            if not out:
                return Opened(reason="damaged", notes=("attached, but the database could not be opened",))
        if not out:
            return Opened(reason="empty", notes=("the database has no tables",))
        notes = [f"only the first {_SQLITE_ROWS} rows of each table were read"]
        if more:
            notes.append(f"{more} more tables were not read")
        return Opened(text="\n\n".join(out), reason="rows", notes=tuple(notes), details={"tables": len(out) + more})

    # -- recordings and film ----------------------------------------------------------------

    def _probe(self, path: Path) -> tuple[float, bool, bool]:
        """Its length in seconds, and whether it has sound and a moving picture."""
        ran = self._run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,duration:"
                         "stream_disposition=attached_pic", "-of", "json", "-protocol_whitelist", "file", str(path)], most_s=30)
        try:
            found = json.loads(ran.stdout or b"{}")
        except ValueError:
            found = {}
        streams = found.get("streams") or []
        lengths = [found.get("format", {}).get("duration"), *(s.get("duration") for s in streams)]
        seconds = max((float(v) for v in lengths if _is_number(v)), default=0.0)
        sound = any(s.get("codec_type") == "audio" for s in streams)
        film = any(s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic") for s in streams)
        return seconds, sound, film

    def _recording(self, data: bytes, *, film: bool) -> Opened:
        path = self._put(data, ".media")
        try:
            seconds, sound, moving = self._probe(path)
        except subprocess.TimeoutExpired:
            seconds, sound, moving = 0.0, False, False
        if not sound and not moving:
            return Opened(reason="damaged", notes=("attached, but there is nothing in it that could be played",))
        details: dict[str, Any] = {"seconds": round(seconds)}
        if sound and not self._media_s:
            return Opened(reason="allowance", details=details,
                          notes=("attached, but today's listening time is used up; attach it again tomorrow",))
        said, notes, reason, parts = "", [], "", []
        if sound:
            said, heard, language, late = self._sound(path, seconds)
            # An archive's recordings share one allowance.
            self._media_s = max(0, self._media_s - math.ceil(heard))
            details["read_seconds"] = round(heard)
            if language:
                details["language"] = language
            if late:
                reason = "time"
                notes.append(f"only the first {_clock(heard)} was listened to before time ran out")
            elif seconds > heard + 1:
                reason = "seconds"
                notes.append(f"only the first {_clock(heard)} of {_clock(seconds)} was listened to")
            if said:
                notes.append("written out by a machine: names and numbers can be wrong, and it cannot tell who is speaking")
                parts.append(f"What is said, with the time of each line:\n{said}")
        if film and moving:
            shown, taken = self._pictures(path, seconds)
            details["pictures"] = taken
            if shown:
                parts.append(f"Words in {taken} pictures taken from the film:\n{shown}")
            notes.append("only the words in the pictures were read, not what they show")
        if not parts:
            return Opened(reason=reason or "no_text", details=details, notes=("there are no words in it that could be made out",))
        return Opened(text="\n\n".join(parts), reason=reason, notes=tuple(notes), details=details)

    def _sound(self, path: Path, seconds: float) -> tuple[str, float, str, bool]:
        """What is said in the first ``media_s`` seconds: ``(text, seconds heard, language, whether
        time ran out)``."""
        wav = self._path(".wav")
        self._run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(path), "-vn", "-sn",
                   "-t", str(self._media_s), "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)], most_s=300)
        if not wav.is_file():
            return "", 0.0, "", False
        length = max(0.0, (wav.stat().st_size - 44) / 32_000)
        total = max(1, round(length / 60))
        self._progress(0, total, "minutes")
        lines: list[str] = []
        at, late, language = 0.0, False, ""
        segments, language = self._listen(wav)
        for start, end, text in segments:
            # A hard passage can make the model repeat one line over and over.
            if text and not (len(lines) >= 2 and lines[-1].endswith(f"] {text}") and lines[-2].endswith(f"] {text}")):
                lines.append(f"[{_clock(start)}] {text}")
            at = max(at, end)
            self._progress(min(total, int(at / 60)), total, "minutes")
            if time.monotonic() > self._until - 15:
                late = at < length - 1
                break
        return "\n".join(lines), (at if late else min(length, seconds or length)), language, late

    def _pictures(self, path: Path, seconds: float) -> tuple[str, int]:
        from PIL import Image

        step = max(1.0, seconds / MAX_FILM_PICTURES) if seconds else 5.0
        pattern = self._folder / "shot%02d.png"
        try:
            self._run(["ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file", "-i", str(path), "-an", "-sn",
                       "-vf", f"fps=1/{step:.3f},scale='min(1600,iw)':-2", "-frames:v", str(MAX_FILM_PICTURES),
                       str(pattern)], most_s=120)
        except subprocess.TimeoutExpired:
            pass
        out, taken, before = [], 0, ""
        for n, shot in enumerate(sorted(self._folder.glob("shot*.png"))):
            taken += 1
            if time.monotonic() > self._until - 5:
                break
            try:
                with Image.open(shot) as picture:
                    text = self._words(picture)
            except Exception:  # noqa: BLE001 - one bad picture must not lose the rest
                continue
            if text and text != before:
                out.append(f"[{_clock(n * step)}] {text}")
                before = text
        return "\n".join(out), taken


# -- helpers ---------------------------------------------------------------------------------


def _is_number(value: Any) -> bool:
    try:
        return 0 < float(value) < 1e7
    except (TypeError, ValueError):
        return False


def _clock(seconds: float) -> str:
    whole = int(seconds)
    return f"{whole // 3600}:{whole // 60 % 60:02d}:{whole % 60:02d}" if whole >= 3600 else f"{whole // 60}:{whole % 60:02d}"


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return f"({len(value)} bytes)"
    return re.sub(r"[\t\r\n]+", " ", str(value))[:200]


def _broken_office(data: bytes) -> bool:
    """Whether the container of an Office file cannot be opened. Asked first, because newer versions
    of LibreOffice import such a file as plain text and hand back its bytes as if they were words."""
    import olefile

    if data.startswith(b"PK\x03\x04"):
        return not zipfile.is_zipfile(io.BytesIO(data))
    if not data.startswith(olefile.MAGIC):
        return False
    try:
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            return not ole.listdir()
    except Exception:  # noqa: BLE001 - whatever olefile makes of it, there is no document to convert
        return True


def _locked_office(data: bytes) -> bool:
    """Whether an older Office file says it is encrypted."""
    import olefile

    try:
        with olefile.OleFileIO(io.BytesIO(data)) as ole:
            if ole.exists("WordDocument"):
                return bool(int.from_bytes(ole.openstream("WordDocument").read(12)[10:12], "little") & 0x0100)
            for stream in ("Workbook", "Book"):
                if ole.exists(stream):
                    return b"\x2f\x00" in ole.openstream(stream).read(512)[:64]  # a FILEPASS record
            return ole.exists("EncryptedSummary")
    except Exception:  # noqa: BLE001 - not an OLE file at all
        return False


_engine: Any = None


def _ocr() -> Any:
    global _engine
    if _engine is None:
        from aura_core.adapters.tesseract_ocr import TesseractOcrEngine

        _engine = TesseractOcrEngine()
    return _engine


#: What AURA's people mostly speak. A short or noisy recording in Arabic is easily taken for a language
#: nobody here speaks, and then written out in its letters, so a doubtful answer goes to one of these.
_EXPECTED = ("ar", "en")
_SURE = 0.8


def spoken_language(language: str, sure: float, odds: dict[str, float]) -> str:
    if language in _EXPECTED or sure >= _SURE:
        return language
    return max(_EXPECTED, key=lambda code: odds.get(code, 0.0))


def _whisper(wav: Path) -> tuple[Any, str]:
    """``(start, end, text)`` for each thing said, as it is made out, and the language."""
    import os

    from faster_whisper import WhisperModel, decode_audio

    model = WhisperModel(os.environ.get("READER_WHISPER_MODEL", "small"), device="cpu", compute_type="int8",
                         local_files_only=True)
    audio = decode_audio(str(wav))
    # Up to two minutes of it: a recording often opens with a greeting, music or nothing.
    found, sure, odds = model.detect_language(audio, vad_filter=True, language_detection_segments=4,
                                              language_detection_threshold=_SURE)
    language = spoken_language(found, sure, dict(odds))
    segments, _ = model.transcribe(audio, language=language, vad_filter=True, condition_on_previous_text=False, beam_size=1)
    return ((s.start, s.end, s.text.strip()) for s in segments), language


def outlook_as_eml(data: bytes) -> bytes:
    """An Outlook ``.msg`` as an ordinary email, so it is read like one."""
    import datetime as dt
    from email.header import Header
    from email.message import EmailMessage
    from email.utils import format_datetime

    import olefile

    with olefile.OleFileIO(io.BytesIO(data)) as ole:

        def prop(folder: str, code: str) -> Any:
            path = f"{folder}__substg1.0_{code}"
            for kind in ("001F", "001E", "0102"):
                if ole.exists(path + kind):
                    raw = ole.openstream(path + kind).read(ZIP_LIMITS["max_member_bytes"])
                    if kind == "0102":
                        return raw
                    if kind == "001F":
                        return raw.decode("utf-16-le", "replace").rstrip("\x00")
                    from aura_core.knowledge.file_types import decode_text

                    found = decode_text(raw)
                    return (found.text if found else "").rstrip("\x00")
            return ""

        def line(value: Any) -> str:
            return re.sub(r"\s+", " ", value).strip()[:900] if isinstance(value, str) else ""

        mail = EmailMessage()
        sender, address = line(prop("", "0C1A")), line(prop("", "5D01") or prop("", "0C1F"))
        subject, to, cc, sent = line(prop("", "0037")), line(prop("", "0E04")), line(prop("", "0E03")), ""
        if ole.exists("__properties_version1.0"):
            props = ole.openstream("__properties_version1.0").read(1_000_000)
            at = props.find(b"\x40\x00\x39\x00")  # when it was sent, in 100 ns since 1601
            if at >= 0 and len(props) >= at + 16:
                ticks = int.from_bytes(props[at + 8: at + 16], "little")
                try:
                    sent = format_datetime(dt.datetime(1601, 1, 1, tzinfo=dt.timezone.utc) + dt.timedelta(microseconds=ticks // 10))
                except (OverflowError, ValueError):
                    pass
        body, page = prop("", "1000"), prop("", "1013")
        if isinstance(body, str) and body.strip():
            mail.set_content(body)
        elif page:
            html = page if isinstance(page, str) else page.decode("utf-8", "replace")
            mail.set_content(html, subtype="html")
        else:
            mail.set_content("")
        folders = sorted({entry[0] for entry in ole.listdir() if entry and entry[0].startswith("__attach_version1.0")})
        for folder in folders[: ZIP_LIMITS["max_members"]]:
            content = prop(f"{folder}/", "3701")
            if isinstance(content, bytes) and content:
                name = line(prop(f"{folder}/", "3707") or prop(f"{folder}/", "3704")) or "attachment"
                mail.add_attachment(content, maintype="application", subtype="octet-stream", filename=name)
        # Written out by hand: people's names here are as Outlook shows them, not valid addresses.
        def word(value: str) -> str:
            return value if re.fullmatch(r"[\w .@+-]+", value, re.ASCII) else Header(value, "utf-8").encode()

        def people(value: str) -> str:
            return ", ".join(word(name.strip()) for name in value.split(";") if name.strip())

        known = f" <{address}>" if "@" in address and address != sender else ""
        lines = {"From": word(sender) + known, "To": people(to), "Cc": people(cc), "Date": sent, "Subject": word(subject)}
        top = "".join(f"{name}: {value}\n" for name, value in lines.items() if value.strip())
        return top.encode("ascii", "replace") + mail.as_bytes()
