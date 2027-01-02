"""What an uploaded file really is, by its bytes and only then by its name (ADR-095).

A name is a claim. ``Invoice.pdf`` can be a Windows program and ``prices.xls`` is often a web page
with a table in it, so every upload is identified by its content first; the name only settles what
bytes cannot (a ``.csv`` and a ``.log`` are both plain text). The result names the type in words a
person knows (``Excel 97 workbook``), a stable ``code`` a client can translate, and, when the name
promised something else, what it promised.

Nothing here parses, runs or expands a file: magic numbers, the names in an archive's directory and
a look at the first characters. Stdlib only.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from dataclasses import dataclass

__all__ = [
    "FileType", "detect_file_type", "decode_text", "DecodedText", "extension_of",
    "FAMILY_ARCHIVE", "FAMILY_PROGRAM", "SNIFF_BYTES",
]

#: Bytes looked at to tell text from binary and to find a marker near the start.
SNIFF_BYTES = 64 * 1024
#: How far in a zero byte still says "not text".
NUL_SCAN_BYTES = 8_192

FAMILY_ARCHIVE = "archive"
FAMILY_PROGRAM = "program"


@dataclass(frozen=True, slots=True)
class FileType:
    """``code`` is stable and lower-case (clients translate it); ``label`` is the English name;
    ``family`` groups codes that are handled alike. ``claimed`` is the extension the name carried
    when the content is a different family of file, else ``""``."""

    code: str
    label: str
    family: str
    claimed: str = ""

    @property
    def disguised(self) -> bool:
        """A program under the name of something people open: the one mismatch worth a warning."""
        return self.family == FAMILY_PROGRAM and bool(self.claimed)


# -- names ------------------------------------------------------------------------------------

#: code -> (label, family). The one place a type is named.
_TYPES: dict[str, tuple[str, str]] = {
    # documents
    "pdf": ("PDF", "document"), "docx": ("Word document", "document"), "doc": ("Word 97 document", "document"),
    "odt": ("OpenDocument text", "document"), "rtf": ("RTF document", "document"),
    "pages": ("Apple Pages document", "document"), "wpd": ("WordPerfect document", "document"),
    "xlsx": ("Excel workbook", "sheet"), "xls": ("Excel 97 workbook", "sheet"),
    "xlsb": ("Excel binary workbook", "sheet"), "ods": ("OpenDocument sheet", "sheet"),
    "numbers": ("Apple Numbers sheet", "sheet"), "csv": ("CSV table", "sheet"), "tsv": ("TSV table", "sheet"),
    "pptx": ("PowerPoint presentation", "slides"), "ppt": ("PowerPoint 97 presentation", "slides"),
    "odp": ("OpenDocument presentation", "slides"), "key": ("Apple Keynote presentation", "slides"),
    "vsdx": ("Visio drawing", "design"), "ole": ("older Office file", "document"),
    "office_locked": ("Office file with a password", "document"),
    # words
    "text": ("text", "text"), "html": ("web page", "web"), "ipynb": ("Jupyter notebook", "notebook"),
    "eml": ("email", "email"), "msg": ("Outlook email", "email"), "pst": ("Outlook mailbox", "email"),
    "epub": ("e-book", "ebook"), "mobi": ("Kindle book", "ebook"),
    # pictures
    "png": ("PNG picture", "image"), "jpeg": ("JPEG photo", "image"), "gif": ("GIF picture", "image"),
    "bmp": ("BMP picture", "image"), "tiff": ("TIFF picture", "image"), "webp": ("WebP picture", "image"),
    "heic": ("iPhone photo", "image"), "avif": ("AVIF picture", "image"), "ico": ("icon", "image"),
    "psd": ("Photoshop design", "design"),
    # sound and film
    "mp3": ("MP3 recording", "audio"), "m4a": ("M4A recording", "audio"), "wav": ("WAV recording", "audio"),
    "ogg": ("OGG recording", "audio"), "opus": ("Opus recording", "audio"), "flac": ("FLAC recording", "audio"),
    "aac": ("AAC recording", "audio"), "amr": ("AMR recording", "audio"), "wma": ("WMA recording", "audio"),
    "aiff": ("AIFF recording", "audio"), "midi": ("MIDI music", "music"),
    "mp4": ("MP4 video", "video"), "mov": ("QuickTime video", "video"), "mkv": ("MKV video", "video"),
    "webm": ("WebM video", "video"), "avi": ("AVI video", "video"), "wmv": ("WMV video", "video"),
    "mpeg": ("MPEG video", "video"), "flv": ("Flash video", "video"), "3gp": ("3GP video", "video"),
    # archives
    "zip": ("ZIP archive", FAMILY_ARCHIVE), "rar": ("RAR archive", FAMILY_ARCHIVE),
    "7z": ("7-Zip archive", FAMILY_ARCHIVE), "tar": ("TAR archive", FAMILY_ARCHIVE),
    "gz": ("GZ archive", FAMILY_ARCHIVE), "bz2": ("BZ2 archive", FAMILY_ARCHIVE),
    "xz": ("XZ archive", FAMILY_ARCHIVE), "zst": ("ZST archive", FAMILY_ARCHIVE),
    "cab": ("CAB archive", FAMILY_ARCHIVE), "iso": ("disc image", "disk"), "dmg": ("Mac disc image", "disk"),
    # design and 3D
    "fig": ("Figma design", "design"), "sketch": ("Sketch design", "design"), "ps": ("PostScript drawing", "design"),
    "ai": ("Illustrator design", "design"), "xd": ("Adobe XD design", "design"), "indd": ("InDesign layout", "design"),
    "dwg": ("AutoCAD drawing", "design"), "stl": ("3D model", "model"), "3mf": ("3D model", "model"),
    "blend": ("Blender scene", "model"), "glb": ("3D model", "model"), "skp": ("SketchUp model", "model"),
    "fbx": ("3D model", "model"), "kmz": ("Google Earth map", "design"),
    # data
    "sqlite": ("SQLite database", "database"), "access": ("Access database", "database"),
    "parquet": ("Parquet data file", "database"), "arrow": ("Arrow data file", "database"),
    "hdf5": ("HDF5 data file", "database"), "pickle": ("Python pickle", "database"),
    # programs and fonts
    "exe": ("Windows program", FAMILY_PROGRAM), "elf": ("Linux program", FAMILY_PROGRAM),
    "macho": ("Mac program", FAMILY_PROGRAM), "apk": ("Android app", FAMILY_PROGRAM),
    "ipa": ("iPhone app", FAMILY_PROGRAM), "dex": ("Android program", FAMILY_PROGRAM),
    "class": ("Java program", FAMILY_PROGRAM), "jar": ("Java program", FAMILY_PROGRAM),
    "wasm": ("WebAssembly program", FAMILY_PROGRAM), "msi": ("Windows installer", FAMILY_PROGRAM),
    "lnk": ("Windows shortcut", FAMILY_PROGRAM),
    "font": ("font", "font"),
    "empty": ("empty file", "empty"), "binary": ("unknown file", "unknown"),
}

#: Extensions whose bytes have no marker we look for, or whose marker is shared: used only to put a
#: better name on a file that is binary and otherwise unknown.
_BINARY_BY_EXTENSION = {
    "stl": "stl", "dwg": "dwg", "fbx": "fbx", "skp": "skp", "indd": "indd", "fig": "fig", "iso": "iso", "dmg": "dmg",
    "mpg": "mpeg", "mpeg": "mpeg", "aac": "aac", "mp3": "mp3", "mobi": "mobi", "azw": "mobi", "azw3": "mobi",
    "wpd": "wpd", "pkl": "pickle", "pickle": "pickle", "doc": "doc", "xls": "xls", "ppt": "ppt", "wma": "wma",
    "wmv": "wmv",
}

#: What family of file an extension promises. Only what people recognise: an extension that is not
#: here promises nothing, so nothing can contradict it.
_PROMISES: dict[str, str] = {
    **{e: "document" for e in ("pdf", "doc", "docx", "docm", "odt", "rtf", "pages")},
    **{e: "sheet" for e in ("xls", "xlsx", "xlsm", "xlsb", "ods", "numbers", "csv", "tsv")},
    **{e: "slides" for e in ("ppt", "pptx", "pptm", "pps", "ppsx", "odp", "key")},
    **{e: "text" for e in ("txt", "md", "log", "json", "xml", "yaml", "yml", "srt", "vtt", "ini")},
    **{e: "web" for e in ("html", "htm")}, **{e: "email" for e in ("eml", "msg")}, "epub": "ebook",
    **{e: "image" for e in ("png", "jpg", "jpeg", "gif", "bmp", "tif", "tiff", "webp", "heic", "heif", "svg")},
    **{e: "audio" for e in ("mp3", "m4a", "wav", "ogg", "oga", "opus", "flac", "aac", "amr", "wma")},
    **{e: "video" for e in ("mp4", "m4v", "mov", "mkv", "webm", "avi", "wmv", "mpg", "mpeg", "3gp")},
    **{e: FAMILY_ARCHIVE for e in ("zip", "rar", "7z", "tar", "gz", "tgz", "bz2", "xz")},
}

#: Names that say a file is a program, so finding one under such a name is no surprise.
_PROGRAM_EXTENSIONS = frozenset({
    "exe", "dll", "sys", "scr", "com", "cpl", "ocx", "msi", "apk", "aab", "ipa", "so", "dylib", "bin", "elf", "o", "a",
    "ko", "out", "run", "dex", "class", "jar", "war", "ear", "wasm", "pyd", "node", "lnk", "app",
})


def extension_of(name: str) -> str:
    base = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return base.rsplit(".", 1)[-1].strip().lower() if "." in base else ""


def _type(code: str, name: str) -> FileType:
    label, family = _TYPES[code]
    extension = extension_of(name)
    promised = _PROMISES.get(extension, "")
    claimed = ""
    if family == FAMILY_PROGRAM:
        claimed = "" if extension in _PROGRAM_EXTENSIONS or not extension else extension
    elif promised and promised != family:
        claimed = extension
    return FileType(code=code, label=label, family=family, claimed=claimed)


# -- magic numbers ----------------------------------------------------------------------------

_MAGIC: tuple[tuple[bytes, str], ...] = (
    (b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"), (b"GIF87a", "gif"), (b"GIF89a", "gif"),
    (b"II*\x00", "tiff"), (b"MM\x00*", "tiff"), (b"8BPS", "psd"), (b"\x00\x00\x01\x00", "ico"),
    (b"Rar!\x1a\x07", "rar"), (b"7z\xbc\xaf\x27\x1c", "7z"), (b"\x1f\x8b", "gz"), (b"BZh", "bz2"),
    (b"\xfd7zXZ\x00", "xz"), (b"\x28\xb5\x2f\xfd", "zst"), (b"MSCF", "cab"),
    (b"ID3", "mp3"), (b"fLaC", "flac"), (b"#!AMR", "amr"), (b"MThd", "midi"),
    (b"\x1aE\xdf\xa3", "mkv"), (b"FLV\x01", "flv"), (b"\x00\x00\x01\xba", "mpeg"), (b"\x00\x00\x01\xb3", "mpeg"),
    (b"SQLite format 3\x00", "sqlite"), (b"PAR1", "parquet"), (b"ARROW1", "arrow"), (b"\x89HDF\r\n\x1a\n", "hdf5"),
    (b"\x00\x01\x00\x00Standard Jet DB", "access"), (b"\x00\x01\x00\x00Standard ACE DB", "access"),
    (b"!BDN", "pst"), (b"{\\rtf", "rtf"), (b"%!PS", "ps"), (b"\xc5\xd0\xd3\xc6", "ps"),
    (b"fig-kiwi", "fig"), (b"BLENDER", "blend"), (b"glTF", "glb"), (b"\xffWPC", "wpd"),
    (b"Kaydara FBX Binary", "fbx"), (b"\x06\x06\xed\xf5\xd8\x1d\x46\xe5", "indd"),
    (b"\x7fELF", "elf"), (b"\xfe\xed\xfa\xce", "macho"), (b"\xfe\xed\xfa\xcf", "macho"),
    (b"\xce\xfa\xed\xfe", "macho"), (b"\xcf\xfa\xed\xfe", "macho"), (b"dex\n", "dex"), (b"\x00asm", "wasm"),
    (b"\x4c\x00\x00\x00\x01\x14\x02\x00", "lnk"),
    (b"OTTO", "font"), (b"wOFF", "font"), (b"wOF2", "font"), (b"ttcf", "font"), (b"\x00\x01\x00\x00\x00", "font"),
)
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
#: Formats whose files are themselves mostly readable characters.
_PLAIN_MARKED = frozenset({"pdf", "rtf", "ps", "zip", "gif", "fig", "blend", "sqlite"})
_ASF = b"\x30\x26\xb2\x75\x8e\x66\xcf\x11"
_HEIF_BRANDS = frozenset({b"heic", b"heix", b"heim", b"heis", b"hevc", b"hevx", b"mif1", b"msf1"})


def _ole_code(data: bytes, extension: str) -> str:
    """Which program wrote an OLE2 container, by the stream names in it (UTF-16 in its directory)."""
    def has(stream: str) -> bool:
        return stream.encode("utf-16-le") in data

    if has("EncryptedPackage"):
        return "office_locked"
    if has("WordDocument"):
        return "doc"
    if has("PowerPoint Document"):
        return "ppt"
    if has("Workbook") or has("Book"):
        return "xls"
    if has("__substg1.0_") or has("__properties_version1.0"):
        return "msg"
    return {"msi": "msi", "doc": "doc", "xls": "xls", "ppt": "ppt", "msg": "msg"}.get(extension, "ole")


def _zip_code(data: bytes, extension: str) -> str:
    """What a ZIP container is, by the names inside it. A plain archive is ``zip``."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            mimetype = b""
            if "mimetype" in names:
                info = archive.getinfo("mimetype")
                if info.file_size <= 200 and not info.flag_bits & 1:
                    mimetype = archive.read(info).strip()
    except Exception:  # noqa: BLE001 - a damaged directory is still a ZIP, reported when it is read
        return "zip"
    if "word/document.xml" in names:
        return "docx"
    if "ppt/presentation.xml" in names:
        return "pptx"
    if "xl/workbook.xml" in names:
        return "xlsx"
    if "xl/workbook.bin" in names:
        return "xlsb"
    if "visio/document.xml" in names:
        return "vsdx"
    if mimetype == b"application/epub+zip" or ("META-INF/container.xml" in names and extension == "epub"):
        return "epub"
    if mimetype.startswith(b"application/vnd.oasis.opendocument."):
        what = mimetype.rsplit(b".", 1)[-1]
        return {b"spreadsheet": "ods", b"presentation": "odp"}.get(what, "odt")
    if "AndroidManifest.xml" in names:
        return "apk"
    if any(n.startswith("Payload/") and ".app/" in n for n in names):
        return "ipa"
    if "canvas.fig" in names:
        return "fig"
    if "document.json" in names and "meta.json" in names and any(n.startswith("pages/") for n in names):
        return "sketch"
    if any(n.startswith("Index/") and n.endswith(".iwa") for n in names) or "Index.zip" in names:
        return extension if extension in ("pages", "numbers", "key") else "pages"
    if "3D/3dmodel.model" in names:
        return "3mf"
    if extension == "kmz" and any(n.lower().endswith(".kml") for n in names):
        return "kmz"
    if extension == "xd" and "manifest" in names:
        return "xd"
    if extension in ("jar", "war", "ear") and "META-INF/MANIFEST.MF" in names:
        return "jar"
    return "zip"


def _media_code(data: bytes) -> str:
    """An ISO media file (``ftyp``) by its brand: a photo, a recording or a film."""
    brand = data[8:12]
    if brand in _HEIF_BRANDS:
        return "avif" if b"avif" in data[8:64] else "heic"
    if brand in (b"avif", b"avis"):
        return "avif"
    if brand in (b"M4A ", b"M4B ", b"M4P "):
        return "m4a"
    if brand == b"qt  ":
        return "mov"
    if brand.startswith(b"3g"):
        return "3gp"
    return "mp4"


def _binary_code(data: bytes, name: str) -> str | None:
    """The type a marker in the bytes proves, or ``None`` when there is none we know."""
    extension = extension_of(name)
    if data[:1024].lstrip().startswith(b"%PDF-"):
        return "pdf"
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06"):
        return _zip_code(data, extension)
    if data.startswith(_OLE):
        return _ole_code(data, extension)
    if data[:4] == b"RIFF" and len(data) >= 12:
        return {b"WAVE": "wav", b"WEBP": "webp", b"AVI ": "avi"}.get(data[8:12])
    if data[4:8] == b"ftyp":
        return _media_code(data)
    if data[:4] == b"OggS":
        return "opus" if b"OpusHead" in data[:128] else "ogg"
    if data[:4] == b"FORM" and data[8:12] in (b"AIFF", b"AIFC"):
        return "aiff"
    if data.startswith(_ASF):
        return "wma" if extension == "wma" else "wmv"
    if data[:4] == b"\xca\xfe\xba\xbe":
        # Shared by Java classes and Mac universal programs; a class file's version is never this small.
        return "class" if int.from_bytes(data[4:8], "big") > 30 else "macho"
    if data[:2] == b"MZ" and (len(data) < 64 or b"\x00" in data[:SNIFF_BYTES]):
        return "exe"
    if data[:2] == b"BM" and len(data) > 26 and data[6:10] == b"\x00\x00\x00\x00":
        return "bmp"
    if data[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "aac"
    if data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xfa"):
        return "mp3"
    if data[257:262] == b"ustar":
        return "tar"
    if data[:4] == b"AC10" and data[4:6].isdigit():
        return "dwg"
    if data[60:68] in (b"BOOKMOBI", b"TEXtREAd"):
        return "mobi"
    for magic, code in _MAGIC:
        if data.startswith(magic):
            return "webm" if code == "mkv" and b"webm" in data[:4096] else code
    if data[32769:32774] == b"CD001":
        return "iso"
    return None


# -- text -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DecodedText:
    text: str
    #: ``utf-8``, ``utf-16``, ``windows-1256`` ... what the bytes were read as.
    encoding: str
    #: Characters that could not be read and were replaced by U+FFFD.
    damaged: int = 0


_BOMS = ((b"\xef\xbb\xbf", "utf-8", 3), (b"\xff\xfe\x00\x00", "utf-32-le", 4), (b"\x00\x00\xfe\xff", "utf-32-be", 4),
         (b"\xff\xfe", "utf-16-le", 2), (b"\xfe\xff", "utf-16-be", 2))
#: Control characters that do appear in text files (tab, line ends, form feed, Ctrl-Z, escape).
_TEXT_CONTROLS = frozenset(b"\t\n\r\x0b\x0c\x1a\x1b\x08")
#: The twelve commonest letters of written Arabic. Real Arabic is mostly these; another alphabet
#: read through the Arabic table is not.
_COMMON_ARABIC = frozenset("اليمونرتبةعدسهأ")
_RUN = re.compile(rb"[\x80-\xff]+")


def _controls(data: bytes) -> float:
    if not data:
        return 0.0
    odd = sum(1 for b in data if b < 32 and b not in _TEXT_CONTROLS) + data.count(b"\x7f")
    return odd / len(data)


def _single_byte(sample: bytes) -> str:
    """Which one-byte alphabet ``sample`` is written in: Arabic, Cyrillic or Western.

    Decided by what the bytes above 127 become. In Arabic or Russian text they come in runs (whole
    words); in French or German they stand alone inside words of plain letters. Between the first
    two, the decoded letters decide: text that is really Arabic is made of the common Arabic letters.
    """
    runs = _RUN.findall(sample)
    high = sum(len(r) for r in runs)
    if not high or sum(len(r) for r in runs if len(r) > 1) / high < 0.6:
        return "windows-1252"
    arabic = [c for c in sample.decode("windows-1256", "replace") if ord(c) > 127]
    letters = [c for c in arabic if "\u0621" <= c <= "\u064a"]
    if len(letters) / max(1, len(arabic)) >= 0.85 and \
            sum(1 for c in letters if c in _COMMON_ARABIC) / max(1, len(letters)) >= 0.5:
        return "windows-1256"
    cyrillic = [c for c in sample.decode("windows-1251", "replace") if ord(c) > 127]
    if sum(1 for c in cyrillic if "\u0400" <= c <= "\u045f") / max(1, len(cyrillic)) >= 0.9:
        return "windows-1251"
    return "windows-1252"


def _unmarked_utf16(data: bytes) -> str | None:
    """UTF-16 with no byte-order mark: in text, every other byte of Latin letters, digits and line
    ends is zero, always on the same side."""
    sample = data[: SNIFF_BYTES & ~1]
    if len(sample) < 4 or len(data) % 2:
        return None
    even, odd = sample[0::2].count(0), sample[1::2].count(0)
    half = len(sample) // 2
    for zeros, other, codec in ((odd, even, "utf-16-le"), (even, odd, "utf-16-be")):
        if zeros >= half * 0.1 and other == 0:
            try:
                text = sample.decode(codec)
            except UnicodeDecodeError:
                continue
            odd_controls = sum(1 for c in text if ord(c) < 32 and c not in "\t\n\r\x0c")
            # A list of small numbers looks the same by its zeros, and is no text.
            letters = sum(1 for c in text if c.isalnum() or c.isspace())
            if odd_controls == 0 and letters / max(1, len(text)) > 0.5:
                return codec
    return None


def decode_text(data: bytes) -> DecodedText | None:
    """``data`` as text in the alphabet it was written in, or ``None`` when it is not text.

    UTF-8 first (strictly), then UTF-16 and UTF-32 by their mark or their shape, then the one-byte
    Windows alphabets. A file saved by an older Windows program in Arabic (Windows-1256) used to be
    read as Western letters, which turns every word into noise while nothing says so.
    """
    for mark, codec, size in _BOMS:
        if data.startswith(mark):
            text = data[size:].decode(codec, "replace")
            damaged = text.count("\ufffd")
            if damaged > max(3, len(text) // 50):
                return None
            return DecodedText(text, codec.removesuffix("-le").removesuffix("-be"), damaged)
    # A zero byte in the opening is binary; a stray one far into a long text file is not.
    if b"\x00" in data[:NUL_SCAN_BYTES]:
        codec = _unmarked_utf16(data)
        if codec is None:
            return None
        text = data.decode(codec, "replace")
        return DecodedText(text, "utf-16", text.count("\ufffd"))
    sample = data[:SNIFF_BYTES]
    if _controls(sample) > 0.02:
        return None
    try:
        return DecodedText(data.decode("utf-8"), "utf-8")
    except UnicodeDecodeError:
        pass
    # Mostly UTF-8 with a few bad bytes (a cut file, a pasted character) is still UTF-8.
    text = data.decode("utf-8", "replace")
    damaged = text.count("\ufffd")
    beyond = sum(1 for c in text if ord(c) > 127)
    if beyond and damaged / beyond < 0.05:
        return DecodedText(text, "utf-8", damaged)
    # The evidence is the bytes above 127, and a long English opening has none: gather them from
    # the whole file with a little around each, not from its first characters only.
    first = next((m.start() for m in re.finditer(rb"[\x80-\xff]", data)), 0)
    codec = _single_byte(data[max(0, first - 64): first + SNIFF_BYTES])
    text = data.decode(codec, "replace")
    return DecodedText(text, codec, text.count("\ufffd"))


_EMAIL_HEADER = re.compile(r"^(?:from|to|subject|date|received|return-path|message-id|mime-version|delivered-to):\s",
                           re.IGNORECASE)
_HEADER_LINE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{1,60}:\s?|^[ \t]+\S")
_HTML_START = re.compile(r"<(?:!doctype\s+html|html)\b", re.IGNORECASE)


def _is_web_page(head: str) -> bool:
    """Starts as an HTML document does, after any XML declaration and comments."""
    at = 0
    while True:
        while at < len(head) and head[at].isspace():
            at += 1
        for opening, closing in (("<?xml", "?>"), ("<!--", "-->")):
            if head.startswith(opening, at):
                end = head.find(closing, at)
                if end < 0:
                    return False
                at = end + len(closing)
                break
        else:
            return bool(_HTML_START.match(head, at))


def _is_email(head: str) -> bool:
    block = head.replace("\r\n", "\n").split("\n\n", 1)[0].splitlines()
    if len(block) < 2 or not all(_HEADER_LINE.match(line) for line in block):
        return False
    return sum(1 for line in block if _EMAIL_HEADER.match(line)) >= 2


def _text_code(text: str, name: str) -> str:
    extension = extension_of(name)
    head = text[:SNIFF_BYTES]
    if extension in ("eml", "emlx", "mht", "mhtml") or (extension in ("", "txt") and _is_email(head)):
        return "eml" if _is_email(head) else "text"
    if extension == "ipynb":
        try:
            return "ipynb" if isinstance(json.loads(text).get("cells"), list) else "text"
        except (ValueError, AttributeError, RecursionError):
            return "text"
    # A saved web page under any name, and the "Excel" file many systems export that is one.
    if extension in ("html", "htm", "xhtml") or (
            extension in ("", "xls", "doc", "txt") and _is_web_page(head)):
        return "html"
    if extension in ("csv", "tsv", "tab"):
        return "csv" if extension == "csv" else "tsv"
    if extension == "xls" and "\t" in head.split("\n", 1)[0]:
        return "tsv"
    return "text"


def detect_file_type(name: str, data: bytes) -> tuple[FileType, DecodedText | None]:
    """What ``data`` is, and its text when it is text (so it is decoded once)."""
    if not data:
        return _type("empty", name), None
    code = _binary_code(data, name)
    decoded = None
    if code is not None:
        # Some markers are ordinary letters ("MZ", "ID3", "BM"): a note that starts with them is a
        # note. PDF, RTF and PostScript are written in plain characters and stay what they are.
        if code in _PLAIN_MARKED or not all(32 <= b < 127 for b in data[:3]):
            return _type(code, name), None
        decoded = decode_text(data)
        if decoded is None:
            return _type(code, name), None
    decoded = decoded or decode_text(data)
    if decoded is None:
        return _type(_BINARY_BY_EXTENSION.get(extension_of(name), "binary"), name), None
    return _type(_text_code(decoded.text, name), name), decoded
