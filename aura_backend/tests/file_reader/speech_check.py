"""How well, and how fast, the image writes down real Egyptian Arabic.

``python -m tests.file_reader.speech_check``, inside the image. It reads the first recordings of the
``ar_eg`` part of FLEURS (google/fleurs, CC BY 4.0) from Hugging Face, and compares what Whisper
wrote with what the speaker was reading. Exits 1 when fewer than half of the words match or another
language was heard. When the recordings cannot be fetched it says so and passes: that is the
network's fault, not the image's.
"""

from __future__ import annotations

import difflib
import re
import sys
import tarfile
import tempfile
import time
import unicodedata
import urllib.request
from pathlib import Path

REVISION = "70bb2e84b976b7e960aa89f1c648e09c59f894dd"
BASE = f"https://huggingface.co/datasets/google/fleurs/resolve/{REVISION}/data/ar_eg"
RECORDINGS = 6


def words(text: str) -> list[str]:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    plain = plain.translate(str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي", "ـ": None}))
    return re.findall(r"\w+", plain)


def fetch(folder: Path) -> list[tuple[Path, str]]:
    with urllib.request.urlopen(f"{BASE}/dev.tsv", timeout=60) as response:
        rows = [line.split("\t") for line in response.read().decode("utf-8").splitlines()]
    said = {row[1]: row[2] for row in rows if len(row) > 2}
    out: list[tuple[Path, str]] = []
    with urllib.request.urlopen(f"{BASE}/audio/dev.tar.gz", timeout=60) as response, tarfile.open(fileobj=response, mode="r|gz") as tar:
        for member in tar:  # a stream: only as much is fetched as is read
            name = Path(member.name).name
            handle = tar.extractfile(member) if member.isfile() and name in said else None
            if handle is not None:
                (folder / name).write_bytes(handle.read())
                out.append((folder / name, said[name]))
            if len(out) == RECORDINGS:
                break
    return out


def main() -> int:
    from aura_file_reader.programs import Programs

    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        try:
            found = fetch(folder)
        except OSError as exc:
            print(f"::warning::the Arabic recordings could not be fetched ({exc}); not checked")
            return 0
        seconds = spent = 0.0
        matched = total = 0
        languages = []
        for path, said in found:
            work = folder / f"work-{path.stem}"
            work.mkdir()
            started = time.monotonic()
            programs = Programs(work, media_s=1800, until=started + 600)
            text, heard, language, _ = programs._sound(path, 0.0)
            spent, seconds = spent + time.monotonic() - started, seconds + heard
            want, got = words(said), words(re.sub(r"\[[\d:]+\]", " ", text))
            same = sum(b.size for b in difflib.SequenceMatcher(None, want, got, autojunk=False).get_matching_blocks())
            matched, total = matched + same, total + len(want)
            languages.append(language)
            print(f"{language} {same}/{len(want)} words\n  said:  {said}\n  wrote: {text}")
        print(f"{matched / max(1, total):.0%} of the words, {spent / max(1.0, seconds):.2f} seconds of work for a second of speech")
        return 0 if matched * 2 >= total and set(languages) == {"ar"} else 1


if __name__ == "__main__":
    sys.exit(main())
