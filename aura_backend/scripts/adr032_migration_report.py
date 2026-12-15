#!/usr/bin/env python3
"""Run the ADR-032 data migration steps in order and write the evidence report (KAN-81).

    python scripts/adr032_migration_report.py                      # dry runs only, report to stdout
    python scripts/adr032_migration_report.py --apply --out /tmp/adr032.md

Steps, each an existing script with its own safety properties (idempotent, never prints content):

1. ``reencrypt_fields.py``          seal legacy plaintext / retired-key rows, re-wrap data keys
2. ``move_personal_os_records.py``  copy the agent's old personal-OS rows into the synced tables
3. ``rebuild_index.py``             rebuild, gate and promote the knowledge index and re-embed the memory index (KAN-226)

Every step first runs with ``--dry-run``. The writing pass starts only with ``--apply`` and only
if **every** dry run exited 0 -- a dry run that cannot decrypt a row would otherwise be found
half-way through the real one. The report records each command, its exit code, duration and
output (the scripts print ids and counts only, never content), and ends in the sign-off block the
operator completes: this script cannot prove the migration, it records what ran.
Exit status: 0 all steps passed, 1 a step failed (later steps are skipped).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent

#: (label, script, extra args for the writing pass). Every script takes --dry-run.
STEPS: list[tuple[str, str, list[str]]] = [
    ("Re-encrypt legacy rows and re-wrap data keys", "reencrypt_fields.py", []),
    ("Move personal-OS records into the synced tables", "move_personal_os_records.py", []),
    ("Rebuild the knowledge index and re-embed memory", "rebuild_index.py", ["--all"]),
]


@dataclass
class Run:
    label: str
    command: list[str]
    exit_code: int
    seconds: float
    output: str
    phase: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


@dataclass
class Result:
    runs: list[Run] = field(default_factory=list)
    stopped_at: str | None = None


def _execute(label: str, command: list[str], phase: str) -> Run:
    started = time.monotonic()
    proc = subprocess.run(command, capture_output=True, text=True, check=False)
    return Run(label, command, proc.returncode, round(time.monotonic() - started, 1),
               (proc.stdout + proc.stderr).strip(), phase)


def run_all(*, apply: bool, python: str = sys.executable) -> Result:
    result = Result()
    for label, script, extra in STEPS:
        run = _execute(label, [python, str(HERE / script), "--dry-run"], "dry-run")
        result.runs.append(run)
        if not run.ok:
            result.stopped_at = f"dry run of '{label}'"
            return result
    if not apply:
        return result
    for label, script, extra in STEPS:
        run = _execute(label, [python, str(HERE / script), *extra], "apply")
        result.runs.append(run)
        if not run.ok:
            result.stopped_at = f"apply of '{label}'"
            return result
    return result


def render(result: Result, *, apply: bool, when: str) -> str:
    verdict = "FAILED" if result.stopped_at else ("APPLIED" if apply else "DRY RUN ONLY")
    lines = [
        "# ADR-032 data migration report", "",
        f"- Generated: {when}",
        f"- Mode: {'apply' if apply else 'dry run only'}",
        f"- Result: **{verdict}**" + (f" (stopped at {result.stopped_at})" if result.stopped_at else ""), "",
        "| # | Phase | Step | Exit | Seconds |", "|---|---|---|---|---|",
    ]
    for i, run in enumerate(result.runs, 1):
        lines.append(f"| {i} | {run.phase} | {run.label} | {run.exit_code} | {run.seconds} |")
    for i, run in enumerate(result.runs, 1):
        lines += ["", f"## {i}. {run.phase}: {run.label}", "",
                  f"`{' '.join(Path(c).name if c.endswith('.py') else c for c in run.command[1:])}`",
                  "", "```", run.output[-4000:] or "(no output)", "```"]
    lines += ["", "## Sign-off (operator)", "",
              "| Field | Value |", "|---|---|",
              "| Environment / release SHA | |",
              "| Operator | |",
              "| `/health/ready` `schema.revision` before / after | |",
              "| Rows left under a retired key after step 1 (must be 0 before dropping the old key) | |",
              "| Search/recall spot check after step 3 | |",
              "| Anything skipped or waived, and why | |", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="run the writing pass after clean dry runs")
    parser.add_argument("--out", type=Path, help="write the report here (default: stdout)")
    args = parser.parse_args(argv)
    result = run_all(apply=args.apply)
    report = render(result, apply=args.apply, when=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(json.dumps({"report": str(args.out), "stopped_at": result.stopped_at}))
    else:
        print(report)
    return 1 if result.stopped_at else 0


if __name__ == "__main__":
    sys.exit(main())
