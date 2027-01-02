"""Check an image of the service with real files: ``python -m aura_file_reader.selftest <folder>``.

Each file in the folder is sent through the running service, and ``expected.json`` there says what
its text has to hold: ``{"<file>": ["words", ...]}``. Exits 1 with the first thing that is missing.
Used by ``file-reader-ci.yml``, where the recordings are real speech.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path


def _call(method: str, path: str, data: bytes | None = None) -> dict:
    request = urllib.request.Request(
        os.environ.get("READER_URL", "http://127.0.0.1:8080") + path, data=data, method=method,
        headers={"Authorization": f"Bearer {os.environ['READER_SECRET']}"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read() or b"{}")


def main(folder: Path) -> int:
    expected, bad = json.loads((folder / "expected.json").read_text(encoding="utf-8")), 0
    for name, words in expected.items():
        started = time.monotonic()
        kind = "recording" if Path(name).suffix in (".mp3", ".m4a", ".ogg", ".mp4") else "document"
        query = urllib.parse.urlencode({"name": name, "media_s": 1800, "kind": kind})
        job = _call("POST", f"/files?{query}", (folder / name).read_bytes())["id"]
        while (found := _call("GET", f"/files/{job}?wait=20"))["state"] not in ("done", "failed"):
            pass
        read = found.get("read") or {}
        missing = [w for w in words if w.casefold() not in read.get("text", "").casefold()]
        bad += bool(missing or not read)
        print(f"{'MISSING' if missing or not read else 'ok':8}{name}: {read.get('status') or found} in {time.monotonic() - started:.1f}s "
              f"{read.get('details', {})}" + (f"\n  missing {missing} in: {read.get('text', '')[:400]!r}" if missing else ""))
        urllib.request.urlopen(urllib.request.Request(
            os.environ.get("READER_URL", "http://127.0.0.1:8080") + f"/files/{job}", method="DELETE",
            headers={"Authorization": f"Bearer {os.environ['READER_SECRET']}"}), timeout=30).close()
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main(Path(sys.argv[1])))
