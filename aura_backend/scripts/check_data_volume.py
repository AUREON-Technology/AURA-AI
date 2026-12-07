"""Is the data volume mounted, writable by this process, and does it survive a redeploy? (KAN-79)

    railway ssh -- python /app/scripts/check_data_volume.py                  # writable? how much room?
    railway ssh -- python /app/scripts/check_data_volume.py --write-marker   # before a redeploy
    railway ssh -- python /app/scripts/check_data_volume.py --expect-marker  # after it

Checks, for each directory the learning pipeline writes to (``AURA_LEARNING_DATASET_DIR``,
default ``/var/lib/aura/datasets``, and ``AURA_DATA_DIR``, default ``/var/lib/aura/data``):

* it exists and is a directory, and which uid/gid owns it (a Railway volume mounts root-owned,
  and the image runs as uid 10002 -- the Dockerfile's own note -- so "not writable" here is the
  expected first finding, fixed by ``RAILWAY_RUN_UID=0`` or by fixing ownership);
* it is a separate mount (``st_dev`` differs from ``/``) -- a directory on the container's own
  disk is lost at the next deploy, which is exactly what the volume is for;
* a probe file can be created, fsynced, read back and removed;
* free space, with a floor (``--min-free-mb``, default 256).

``--write-marker`` stores a marker file with the container's start identity; ``--expect-marker``
(run after a redeploy) passes only if that file is still there and was written by *another*
container start -- the only evidence that the data outlives a deploy. Stdlib only; exit 0 when
every check passes, 1 otherwise, one JSON report on stdout.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path

MARKER_NAME = ".aura-volume-marker.json"


def _default_dirs() -> list[Path]:
    return [
        Path(os.environ.get("AURA_LEARNING_DATASET_DIR") or "/var/lib/aura/datasets"),
        Path(os.environ.get("AURA_DATA_DIR") or "/var/lib/aura/data"),
    ]


def _boot_identity() -> str:
    """Differs between container starts: the process-1 start time, else a fresh value."""
    try:
        return Path("/proc/1/stat").read_text().split()[21]  # starttime in clock ticks since boot
    except (OSError, IndexError):
        return uuid.uuid4().hex


def check_directory(path: Path, *, min_free_mb: int, root_dev: int | None = None) -> dict:
    report: dict = {"path": str(path), "ok": False, "problems": []}
    problems: list[str] = report["problems"]
    if not path.is_dir():
        problems.append("missing or not a directory")
        return report
    st = path.stat()
    report.update(uid=st.st_uid, gid=st.st_gid, mode=oct(st.st_mode & 0o777), process_uid=os.getuid())
    if root_dev is None:
        root_dev = os.stat("/").st_dev
    report["separate_mount"] = st.st_dev != root_dev
    if not report["separate_mount"]:
        problems.append("same filesystem as / -- not a volume, contents are lost on redeploy")
    free_mb = shutil.disk_usage(path).free // (1024 * 1024)
    report["free_mb"] = free_mb
    if free_mb < min_free_mb:
        problems.append(f"only {free_mb} MB free (floor {min_free_mb} MB)")
    probe = path / f".probe-{uuid.uuid4().hex}"
    payload = uuid.uuid4().hex.encode()
    try:
        with open(probe, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        if probe.read_bytes() != payload:
            problems.append("probe file read back different bytes")
    except OSError as exc:
        problems.append(
            f"not writable by uid {os.getuid()} ({exc.strerror}); owner is {st.st_uid}:{st.st_gid} -- "
            "set RAILWAY_RUN_UID=0 or fix the volume's ownership"
        )
    finally:
        try:
            probe.unlink()
        except OSError:
            pass
    report["ok"] = not problems
    return report


def write_marker(path: Path) -> dict:
    marker = {"written_at": time.time(), "boot": _boot_identity(), "id": uuid.uuid4().hex}
    (path / MARKER_NAME).write_text(json.dumps(marker))
    return marker


def expect_marker(path: Path) -> dict:
    target = path / MARKER_NAME
    if not target.is_file():
        return {"ok": False, "problem": "no marker: the volume did not keep it (or --write-marker was never run)"}
    marker = json.loads(target.read_text())
    if marker.get("boot") == _boot_identity():
        return {"ok": False, "problem": "marker was written by this same container start: redeploy first", "marker": marker}
    return {"ok": True, "marker": marker}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dirs", nargs="*", type=Path, help="directories to check (default: the two data dirs)")
    parser.add_argument("--min-free-mb", type=int, default=256)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write-marker", action="store_true")
    mode.add_argument("--expect-marker", action="store_true")
    args = parser.parse_args(argv)

    dirs = args.dirs or _default_dirs()
    reports = [check_directory(d, min_free_mb=args.min_free_mb) for d in dirs]
    ok = all(r["ok"] for r in reports)
    out: dict = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "directories": reports}
    if ok and args.write_marker:
        out["marker_written"] = [write_marker(d) | {"path": str(d)} for d in dirs]
    if args.expect_marker:
        results = [expect_marker(d) | {"path": str(d)} for d in dirs]
        out["marker"] = results
        ok = ok and all(r["ok"] for r in results)
    out["ok"] = ok
    print(json.dumps(out, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
