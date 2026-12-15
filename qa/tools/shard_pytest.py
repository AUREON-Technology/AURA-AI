"""Run the backend suite as parallel shards, with one combined coverage figure.

    python shard_pytest.py <output-dir> <fail-under>      # run from aura_backend/
    python shard_pytest.py <output-dir> none "tests/load/*_postgres.py" -m load -rs   # no coverage

Serially the suite uses one core and takes hours on a developer machine. Each shard gets its own
copy of the tree (tests share on-disk state such as the local Qdrant lock) and whole test files,
so in-file ordering is unchanged. A failure that only appears sharded shows up here as a failure:
rerun the named test alone before treating it as order-dependent.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

SKIP_COPY = shutil.ignore_patterns("__pycache__", ".pytest_cache", "local_qdrant_storage")

#: Files that need the shared database server quiet, run after the shards. The sync cursor is
#: Postgres' `pg_snapshot_xmin`, which is server-wide: another shard's open transaction, in
#: another database, holds it back and rows already pulled come again.
#: ``test_sync_retention_postgres.py`` reads the same cursor (a pull after a purge must not ask for a resync),
#: so it flaked the same way once more load tests shared the server (confirmed twice on #571).
ALONE = ("tests/load/test_sync_postgres.py", "tests/load/test_sync_retention_postgres.py")


def main(out: Path, fail_under: str, pattern: str = "tests/**/test_*.py", extra: tuple[str, ...] = ()) -> int:
    root = Path.cwd().parent
    shards = max(1, min(6, os.cpu_count() or 1))
    found = sorted(Path().glob(pattern), key=lambda p: -p.stat().st_size)
    alone = [p.as_posix() for p in found if p.as_posix() in ALONE]
    files = [p for p in found if p.as_posix() not in ALONE]
    buckets: list[list[str]] = [[] for _ in range(shards)]
    for index, path in enumerate(files):  # snake over size order, so shards end up even
        turn, place = divmod(index, shards)
        buckets[place if turn % 2 == 0 else shards - 1 - place].append(path.as_posix())

    data = Path("/tmp/coverage-data")
    data.mkdir(parents=True, exist_ok=True)
    config = Path("/tmp/coveragerc")
    config.write_text("[run]\nsource = aura_core\nrelative_files = True\n", encoding="utf-8")

    running = []
    for number, bucket in enumerate(buckets):
        copy = Path(f"/tmp/shard{number}")
        shutil.copytree(root, copy, ignore=SKIP_COPY, symlinks=True)
        log = (out / f"shard{number}.txt").open("wb")
        environment = {**os.environ, "COVERAGE_FILE": str(data / f".coverage.{number}")}
        runner = ["-m", "pytest"] if fail_under == "none" else ["-m", "coverage", "run", f"--rcfile={config}", "-m", "pytest"]
        command = [sys.executable, *runner, *bucket, *extra, "-q", "-p", "no:cacheprovider",
                   f"--junitxml={out / f'shard{number}.xml'}"]
        running.append((number, subprocess.Popen(command, cwd=copy / "aura_backend", env=environment,
                                                 stdout=log, stderr=subprocess.STDOUT)))
    worst = 0
    for number, process in running:
        code = process.wait()
        tail = (out / f"shard{number}.txt").read_text(encoding="utf-8", errors="replace")[-1500:]
        print(f"--- shard {number}: exit {code}\n{tail}", flush=True)
        if code not in (0, 5):  # 5: a shard that collected nothing
            worst = 1

    if alone:
        runner = ["-m", "pytest"] if fail_under == "none" else ["-m", "coverage", "run", f"--rcfile={config}", "-m", "pytest"]
        environment = {**os.environ, "COVERAGE_FILE": str(data / ".coverage.alone")}
        done = subprocess.run([sys.executable, *runner, *alone, *extra, "-q", "-p", "no:cacheprovider",
                               f"--junitxml={out / 'shard-alone.xml'}"],
                              cwd=Path("/tmp/shard0/aura_backend"), env=environment,
                              capture_output=True, text=True)
        (out / "shard-alone.txt").write_text(done.stdout + done.stderr, encoding="utf-8")
        print(f"--- run alone: exit {done.returncode}\n{done.stdout[-1500:]}", flush=True)
        if done.returncode not in (0, 5):
            worst = 1

    if fail_under == "none":
        return worst
    environment = {**os.environ, "COVERAGE_FILE": str(data / ".coverage")}
    base = [sys.executable, "-m", "coverage"]
    here = root / "aura_backend"
    subprocess.run([*base, "combine", f"--rcfile={config}", str(data)], cwd=here, env=environment, check=False)
    report = subprocess.run([*base, "report", f"--rcfile={config}", f"--fail-under={fail_under}"],
                            cwd=here, env=environment, capture_output=True, text=True)
    (out / "coverage.txt").write_text(report.stdout, encoding="utf-8")
    print(report.stdout[-1200:] + report.stderr)
    return worst or report.returncode


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2], *sys.argv[3:4], extra=tuple(sys.argv[4:])))
