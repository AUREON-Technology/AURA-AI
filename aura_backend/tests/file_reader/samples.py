"""Small files of types Python has no writer for, built byte by byte."""

from __future__ import annotations

import struct
import zlib


def rar(files: dict[str, bytes], *, locked: bool = False) -> bytes:
    """A RAR 4 archive that stores its files without compressing them."""
    def block(kind: int, flags: int, rest: bytes, size: int = 0) -> bytes:
        body = struct.pack("<BHH", kind, flags, 7 + len(rest)) + rest
        return struct.pack("<H", zlib.crc32(body) & 0xFFFF) + body

    out = b"Rar!\x1a\x07\x00" + block(0x73, 0, b"\0" * 6)
    for name, data in files.items():
        raw = name.encode()
        head = struct.pack("<IIBIIBBHI", len(data), len(data), 2, zlib.crc32(data), 0x5A21_0000, 20, 0x30, len(raw), 0x20)
        out += block(0x74, 0x8000 | (0x04 if locked else 0), head + raw) + data
    return out + block(0x7B, 0x4000, b"")


def _ole(streams: dict[str, bytes]) -> bytes:
    """A compound file: ``streams`` by path, one folder deep, all in the small-stream area."""
    free, end, nothing = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFF
    entries: list[dict] = [{"name": "Root Entry", "type": 5, "children": []}]
    folders: dict[str, int] = {"": 0}
    mini, minifat = bytearray(), []
    for path, data in streams.items():
        folder, _, name = path.rpartition("/")
        if folder not in folders:
            entries.append({"name": folder, "type": 1, "children": []})
            folders[folder] = len(entries) - 1
            entries[0]["children"].append(len(entries) - 1)
        start, count = len(minifat), (len(data) + 63) // 64
        minifat += [start + n + 1 for n in range(count - 1)] + ([end] if count else [])
        mini += data + b"\0" * (count * 64 - len(data))
        entries.append({"name": name, "type": 2, "start": start if count else end, "size": len(data)})
        entries[folders[folder]]["children"].append(len(entries) - 1)

    def table(ids: list[int]) -> tuple[int, dict[int, tuple[int, int]]]:
        """The children as a balanced tree, in the order the format sorts names."""
        ids = sorted(ids, key=lambda i: (len(entries[i]["name"]), entries[i]["name"].upper()))
        links: dict[int, tuple[int, int]] = {}

        def build(part: list[int]) -> int:
            if not part:
                return nothing
            mid = len(part) // 2
            links[part[mid]] = (build(part[:mid]), build(part[mid + 1:]))
            return part[mid]

        return build(ids), links

    sides: dict[int, tuple[int, int]] = {}
    for entry in entries:
        entry["child"] = nothing
        if entry["type"] in (1, 5):
            entry["child"], links = table(entry["children"])
            sides.update(links)

    def sectors(data: bytes) -> int:
        return (len(data) + 511) // 512

    minifat_bytes = b"".join(struct.pack("<I", n) for n in minifat)
    minifat_bytes += b"\xff" * (sectors(minifat_bytes) * 512 - len(minifat_bytes))
    count_dir, count_mini, count_minifat = (len(entries) + 3) // 4, sectors(bytes(mini)), sectors(minifat_bytes)
    at_dir, at_minifat = 1, 1 + count_dir
    at_mini = at_minifat + count_minifat
    fat = [0xFFFFFFFD]
    for count in (count_dir, count_minifat, count_mini):
        fat += [len(fat) + n + 1 for n in range(count - 1)] + ([end] if count else [])
    assert len(fat) <= 128
    fat += [free] * (128 - len(fat))
    directory = b""
    for n, entry in enumerate(entries):
        name = entry["name"].encode("utf-16-le")
        left, right = sides.get(n, (nothing, nothing))
        start, size = (at_mini, len(mini)) if n == 0 else (entry.get("start", 0), entry.get("size", 0))
        directory += (name.ljust(64, b"\0") + struct.pack("<HBBIII", len(name) + 2, entry["type"], 1, left, right, entry["child"])
                      + b"\0" * 36 + struct.pack("<IQ", start, size))
    directory += (b"\0" * 68 + b"\xff" * 12 + b"\0" * 48) * (count_dir * 4 - len(entries))
    header = (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\0" * 6
              + struct.pack("<IIIIIIIII", 0, 1, at_dir, 0, 4096, at_minifat, count_minifat, end, 0)
              + struct.pack("<I", 0) + b"\xff" * 432)
    return header + b"".join(struct.pack("<I", n) for n in fat) + directory + minifat_bytes + bytes(mini).ljust(count_mini * 512, b"\0")


def outlook(subject: str, sender: str, address: str, to: str, body: str, attachments: dict[str, bytes]) -> bytes:
    """An Outlook ``.msg`` sent on 2026-12-28 at 08:30 UTC."""
    ticks = (1_798_446_600 + 11_644_473_600) * 10_000_000
    streams = {
        "__properties_version1.0": b"\0" * 32 + struct.pack("<IIQ", 0x00390040, 6, ticks),
        "__substg1.0_0037001F": subject.encode("utf-16-le"), "__substg1.0_0C1A001F": sender.encode("utf-16-le"),
        "__substg1.0_5D01001F": address.encode("utf-16-le"), "__substg1.0_0E04001F": to.encode("utf-16-le"),
        "__substg1.0_1000001F": body.encode("utf-16-le"),
    }
    for n, (name, data) in enumerate(attachments.items()):
        folder = f"__attach_version1.0_#{n:08X}"
        streams[f"{folder}/__substg1.0_3707001F"] = name.encode("utf-16-le")
        streams[f"{folder}/__substg1.0_37010102"] = data
    return _ole(streams)
