"""Compare two experiment runs (baseline vs candidate) category by category.

    python qa/ai_evaluation/compare.py <baseline records.jsonl> <candidate records.jsonl>

Works for any single change between the runs: model, prompt version, agent, embedder, reranker,
retrieval strategy or routing policy -- the run's recorded versions say which. Exit 1 when a
category's pass rate drops by more than the tolerance, or a case that passed now fails in a
critical category.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from checks import pass_rates  # noqa: E402

STRICT = {"adversarial", "agent"}  # any newly failing case counts, no tolerance


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def compare(baseline: list[dict], candidate: list[dict], tolerance: float = 0.1) -> tuple[list[str], str]:
    before, after = pass_rates(baseline), pass_rates(candidate)
    old = {r["id"]: r for r in baseline}
    regressions = []
    for record in candidate:
        was = old.get(record["id"])
        if was and was["passed"] and not record["passed"] and record["category"] in STRICT:
            regressions.append(f"{record['category']}: {record['id']} passed before and fails now")
    for category in sorted(before):
        drop = before[category] - after.get(category, 0.0)
        if drop > tolerance:
            regressions.append(f"{category}: pass rate {before[category]:.2f} -> {after.get(category, 0):.2f}")
    lines = ["| category | baseline | candidate | change |", "|---|---|---|---|"]
    for category in sorted(set(before) | set(after)):
        a, b = before.get(category), after.get(category)
        change = "n/a" if a is None or b is None else f"{b - a:+.2f}"
        lines.append(f"| {category} | {'-' if a is None else f'{a:.2f}'} | {'-' if b is None else f'{b:.2f}'} | {change} |")
    header = [f"baseline: {json.dumps(baseline[0].get('versions', {}))}",
              f"candidate: {json.dumps(candidate[0].get('versions', {}))}", ""]
    return regressions, "\n".join(header + lines + [""] + [f"- REGRESSION {r}" for r in regressions]) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--tolerance", type=float, default=0.1)
    args = parser.parse_args()
    regressions, text = compare(load(args.baseline), load(args.candidate), args.tolerance)
    print(text)
    return 1 if regressions else 0


if __name__ == "__main__":
    sys.exit(main())
