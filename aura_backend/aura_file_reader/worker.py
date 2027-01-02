"""One file, one process: read it and write down what was in it.

    python -m aura_file_reader.worker <folder>

``folder`` holds ``ask.json`` (the name and the limits) and ``file`` (the bytes). The answer goes to
``answer.json``, and ``progress`` says how far it has got. The process shuts itself off from the
network before it looks at the file, and refuses to go on if it cannot.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def _write(path: Path, value: object) -> None:
    """Whole or not at all: the service may look while this is writing."""
    part = path.with_suffix(".part")
    part.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(part, path)


def main(folder: Path) -> None:
    from aura_file_reader.confine import confine

    confine()
    ask = json.loads((folder / "ask.json").read_text(encoding="utf-8"))
    source = folder / "file"
    data = source.read_bytes()
    source.unlink()  # in memory from here on; nothing of it is left if this process is stopped

    from aura_core.tasks.intake import read_attachment, read_to_dict
    from aura_core.tools.open._input import configure_ocr_engine
    from aura_file_reader.programs import Programs

    last = [""]

    def progress(done: int, total: int, unit: str) -> None:
        said = json.dumps([done, total, unit])
        if said != last[0]:
            last[0] = said
            _write(folder / "progress", [done, total, unit])

    work = folder / "work"
    work.mkdir()
    programs = Programs(work, media_s=int(ask["media_s"]), until=time.monotonic() + float(ask["for_s"]), progress=progress)
    configure_ocr_engine(_PageOcr(data, progress))
    read = read_attachment(ask["name"], data, keep_source=bool(ask["keep_source"]), max_chars=ask["max_chars"],
                           opener=programs)
    _write(folder / "answer.json", read_to_dict(read))


class _PageOcr:
    """The OCR engine for a scanned PDF, saying which page it is on."""

    def __init__(self, data: bytes, progress) -> None:
        self._data, self._progress, self._pages = data, progress, None

    async def image_text(self, image: bytes, *, page: int) -> str:
        from aura_file_reader.programs import _ocr

        if self._pages is None:
            self._pages = self._count()
        if self._pages > 1:
            self._progress(min(page, self._pages), self._pages, "pages")
        return await _ocr().image_text(image, page=page)

    def _count(self) -> int:
        if b"%PDF-" not in self._data[:1024]:
            return 0
        import io

        from pypdf import PdfReader

        try:
            return len(PdfReader(io.BytesIO(self._data)).pages)
        except Exception:  # noqa: BLE001 - only the progress line is lost
            return 0


if __name__ == "__main__":
    main(Path(sys.argv[1]))
