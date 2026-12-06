#!/usr/bin/env python3
"""Turn restore-drill.sh's DRILL_RECORD lines into a dated drill report (KAN-85).

    DRILL_RECORD=/tmp/drill.tsv BACKUP_AGE_IDENTITY_FILE=... ./deploy/scripts/restore-drill.sh "$fetched"
    python3 deploy/scripts/restore_drill_report.py /tmp/drill.tsv --operator "<name>" \
        --target "Railway backup, B2 copy, key A" > docs/reports/RAILWAY_RESTORE_DRILL_<date>.md

Each input line is ``utc_time source encryption bytes verify_s restore_s total_s tables rows
result`` (tab-separated, see restore-drill.sh). The report states what the line proves and what
it does not: the drill restores Postgres into a throwaway container; Redis and Qdrant are checked
by hand. A line whose result is not ``OK`` (what restore-drill.sh writes; ``PASS`` is accepted too), or whose tables/rows are 0, makes the report say
FAILED, and the exit code is 1. Stdlib only.
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

FIELDS = ["utc_time", "source", "encryption", "bytes", "verify_s", "restore_s", "total_s", "tables", "rows", "result"]


@dataclass
class Drill:
    utc_time: str
    source: str
    encryption: str
    bytes: int
    verify_s: float
    restore_s: float
    total_s: float
    tables: int
    rows: int
    result: str

    @property
    def passed(self) -> bool:
        return self.result.strip().upper() in ("OK", "PASS") and self.tables >= 1 and self.rows >= 1


def parse(text: str) -> list[Drill]:
    drills = []
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        parts = line.rstrip("\n").split("\t")
        if len(parts) != len(FIELDS):
            raise ValueError(f"line {number}: expected {len(FIELDS)} tab-separated fields, got {len(parts)}")
        raw = dict(zip(FIELDS, parts))
        try:
            drills.append(Drill(
                raw["utc_time"], raw["source"], raw["encryption"], int(raw["bytes"]),
                float(raw["verify_s"]), float(raw["restore_s"]), float(raw["total_s"]),
                int(raw["tables"]), int(raw["rows"]), raw["result"],
            ))
        except ValueError as exc:
            raise ValueError(f"line {number}: {exc}") from exc
    if not drills:
        raise ValueError("no drill lines found")
    return drills


def render(drills: list[Drill], *, operator: str, target: str) -> str:
    ok = all(d.passed for d in drills)
    lines = [
        "# Railway restore drill report", "",
        f"- Target: {target or '(fill in)'}",
        f"- Operator: {operator or '(fill in)'}",
        f"- Result: **{'PASSED' if ok else 'FAILED'}** ({sum(d.passed for d in drills)} of {len(drills)} drills)", "",
        "| UTC | Source | Encryption | Bytes | Verify+decrypt s | pg_restore s | Total s (RTO) | Tables | Rows | Result |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for d in drills:
        lines.append(f"| {d.utc_time} | {d.source} | {d.encryption} | {d.bytes} | {d.verify_s} | "
                     f"{d.restore_s} | {d.total_s} | {d.tables} | {d.rows} | {d.result} |")
    lines += [
        "", "## What this proves", "",
        "- The set's checksums verified, it decrypted with the named key alone, and `pg_restore` loaded it "
        "into an empty throwaway Postgres with the table and row counts above.",
        "- `Total s` is the measured restore time for **this** data size, not a promise for a larger one.", "",
        "## What it does not prove (complete by hand)", "",
        "| Item | Done? | Notes |", "|---|---|---|",
        "| Second drill with the other age key (each key must open a set on its own) | | |",
        "| Redis RDB loads into a Redis (`backup-open.sh`) | | |",
        "| Each Qdrant snapshot recovers into a collection | | |",
        "| Application smoke test against the restored database | | |",
        "| Backup age at drill time (newest set timestamp) | | |", "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("record", type=Path, help="the DRILL_RECORD file")
    parser.add_argument("--operator", default="")
    parser.add_argument("--target", default="")
    args = parser.parse_args(argv)
    try:
        drills = parse(args.record.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(render(drills, operator=args.operator, target=args.target))
    return 0 if all(d.passed for d in drills) else 1


if __name__ == "__main__":
    sys.exit(main())
