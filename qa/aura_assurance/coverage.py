"""Render the feature-to-test matrix from ``qa/config/coverage.toml``.

    python qa/aura_assurance/coverage.py            # rewrite docs/testing/coverage-matrix.md

The orchestrator's tests check that every listed path and suite exists and that the committed
document matches, so the matrix cannot drift into fiction. Status describes what tests exist,
never what has passed: that is the run report's job.
"""

from __future__ import annotations

import tomllib
from pathlib import Path

QA = Path(__file__).resolve().parents[1]
REPO = QA.parent
SOURCE = QA / "config" / "coverage.toml"
TARGET = REPO / "docs" / "testing" / "coverage-matrix.md"
STATUSES = {"covered": "covered", "partial": "**partial**", "missing": "**missing**"}


def load() -> list[dict]:
    return tomllib.loads(SOURCE.read_text(encoding="utf-8"))["feature"]


def render(features: list[dict]) -> str:
    lines = [
        "# Feature-to-test coverage matrix",
        "",
        "Generated from `qa/config/coverage.toml` by `python qa/aura_assurance/coverage.py`. Do not edit.",
        "It says which tests exist, not that they pass: read the run report for that.",
        "",
    ]
    counts = {key: sum(1 for f in features if f["status"] == key) for key in STATUSES}
    lines.append(f"{len(features)} features: {counts['covered']} covered, {counts['partial']} partial, "
                 f"{counts['missing']} missing.")
    for area in dict.fromkeys(f["area"] for f in features):
        lines += ["", f"## {area}", "", "| Feature | Status | Suites | Tests | Gap |", "|---|---|---|---|---|"]
        for feature in (f for f in features if f["area"] == area):
            tests = "<br>".join(f"`{t}`" for t in feature.get("tests", []))
            suites = "<br>".join(feature.get("suites", []))
            lines.append(f"| {feature['name']} | {STATUSES[feature['status']]} | {suites} | {tests} "
                         f"| {feature.get('gap', '')} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(render(load()), encoding="utf-8", newline="\n")
    print(TARGET)
