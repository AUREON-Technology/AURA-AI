"""Real files for the image's own check (``aura_file_reader/selftest.py``).

Run inside the image: ``python -m tests.file_reader.make_samples <folder>``. Speech comes from
``espeak-ng``, which the workflow installs beside the image, as ``english.wav`` and ``arabic.wav``
already in the folder.
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
from pathlib import Path

from . import samples


def main(folder: Path) -> None:
    from PIL import Image, ImageDraw, ImageFont

    office = f"-env:UserInstallation=file://{folder}/office"
    (folder / "sheet.csv").write_text("item,price\nA,100\nB,350\n", encoding="utf-8")
    (folder / "letter.txt").write_text("مرحبا بكم\nThe notice period is two months.\n", encoding="utf-8")
    for source, target in (("sheet.csv", "xls"), ("letter.txt", "doc:MS Word 97")):
        subprocess.run(["soffice", "--headless", office, "--convert-to", target, "--outdir", str(folder),
                        str(folder / source)], check=True, timeout=180)
    picture = Image.new("RGB", (1000, 200), "white")
    ImageDraw.Draw(picture).text((30, 60), "OPEN UNTIL 9", fill="black", font=ImageFont.load_default(size=48))
    import pillow_heif

    pillow_heif.register_heif_opener()
    picture.save(folder / "photo.heic")
    picture.save(folder / "scan.pdf")
    out = io.BytesIO()
    picture.save(out, "PNG")
    (folder / "bundle.rar").write_bytes(samples.rar({"sign.png": out.getvalue(), "old/Budget.xls": (folder / "sheet.xls").read_bytes()}))
    (folder / "offer.msg").write_bytes(samples.outlook("عرض", "Priya Shah", "priya@example.com", "Omar", "The price is 450.", {}))
    for name, source in (("english.mp3", "english.wav"), ("arabic.ogg", "arabic.wav")):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(folder / source), str(folder / name)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", "-", "-i", str(folder / "english.wav"), "-shortest",
                    "-pix_fmt", "yuv420p", str(folder / "film.mp4")], input=out.getvalue(), check=True)
    (folder / "expected.json").write_text(json.dumps({
        "sheet.xls": ["price: total 450"], "letter.doc": ["two months", "مرحبا"], "photo.heic": ["open until"],
        "scan.pdf": ["open until"], "bundle.rar": ["open until", "price: total 450"], "offer.msg": ["priya@example.com", "450"],
        "english.mp3": ["supplier", "march"], "film.mp4": ["supplier", "open until"],
        # A machine's Arabic voice is hard to make out: that words came back in Arabic is the check.
        "arabic.ogg": ["ا", "ل"],
    }, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
