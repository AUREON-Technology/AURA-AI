"""Render the audit: ``report.json`` (machine), ``report.md`` (human) and ``result.json`` (qa/ assurance contract).

There is deliberately no overall score. The Markdown opens with what could not be tested, because that
is what a reader must know before trusting anything below it.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

HOW_TO_READ = (
    "Every number is a count with its denominator and a 95% Wilson interval. 'Baseline' is the accuracy of always giving "
    "the single most common correct label in that slice; a result is *above baseline* only if its interval clears it. "
    "Items the stack failed to answer (`infra_error`) are excluded from accuracy and listed separately. Reasoning quality is "
    "never judged from how convincing a reply sounds: only the final `ANSWER:` line and machine-checked artefacts earn credit.")


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.0f}%"


def _table(prof: dict[str, dict]) -> list[str]:
    lines = ["| category | n | correct | rate (95% CI) | baseline | verdict | other outcomes |", "|---|---:|---:|---|---:|---|---|"]
    for cat, c in sorted(prof.items()):
        other = ", ".join(f"{k} {v}" for k, v in sorted(c["outcomes"].items()) if k != "correct") or "-"
        lines.append(f"| {cat} | {c['n_scored']}/{c['n']} | {c['correct']} | {_pct(c['rate'])} ({_pct(c['ci95'][0])}-{_pct(c['ci95'][1])}) | {_pct(c['baseline'])} | {c['verdict']} | {other} |")
    return lines


def render_md(report: dict[str, Any]) -> str:
    a, m = report["analysis"], report["meta"]
    L = [f"# AURA Logic Audit: {m['profile']}", "", f"Run `{m['run_id']}` · {m['started']} · local-only: **{m['local_only']['verdict']}**", ""]
    L += ["## Not tested / not executed (read this first)", ""]
    nt = report["not_tested"]
    L += [f"- **{k}**: {v}" for k, v in nt.items()] or ["- nothing recorded"]
    L += ["", "## How to read this report", "", HOW_TO_READ, ""]
    L += ["## Stages", "", "| stage | status | detail |", "|---|---|---|"]
    L += [f"| {s['id']} | {s['status']} | {s.get('detail', '')} |" for s in report["stages"]]
    gaps = report.get("confirmed_gaps", [])
    L += ["", "## Confirmed defects (deterministic evidence only)", ""]
    L += [f"- **{g['id']}** ({g['severity']}): {g['text']}  \n  evidence: `{g['evidence']}`" for g in gaps] or ["- none confirmed in this run"]
    L += ["", "## Findings (measured, not confirmed defects)", ""]
    L += [f"- **{f['id']}** [{f['severity']}/{f['kind']}] {f['text']}" for f in a["findings"]] or ["- none"]
    for arm, cats in a["profile"].items():
        L += ["", f"## Profile: `{arm}`", ""] + _table(cats)
    if a["comparisons"]:
        L += ["", "## Model vs kernel (paired on identical items)", "", "| A | B | items | A rate | B rate | only A | only B | McNemar p |", "|---|---|---:|---:|---:|---:|---:|---:|"]
        L += [f"| {c['a']} | {c['b']} | {c['paired_items']} | {_pct(c['rate_a'])} | {_pct(c['rate_b'])} | {c['only_a']} | {c['only_b']} | {c['mcnemar_p']} |" for c in a["comparisons"]]
        L += ["", "A small p with few discordant pairs is weak evidence; p near 1 means the arms are not distinguishable on these items."]
    if a["consistency"]:
        L += ["", "## Consistency across surface forms", "", "| arm | category | groups | all correct | mixed | none correct | brittle share |", "|---|---|---:|---:|---:|---:|---:|"]
        for arm, cats in a["consistency"].items():
            L += [f"| {arm} | {cat} | {c['groups']} | {c.get('all_correct', 0)} | {c.get('mixed', 0)} | {c.get('none_correct', 0)} | {_pct(c['brittle_share'])} |" for cat, c in sorted(cats.items())]
    if report.get("baseline_diff"):
        L += ["", "## Against stored baseline", ""] + [f"- {d['status']}: {d['arm']} {d['category']} {d['old']:.2f} -> {d['new']:.2f}" for d in report["baseline_diff"]]
    L += ["", "## Data and licenses", ""]
    for n, e in report["data"].items():
        L += [f"- **{n}**: {e}"]
    L += ["", "## Local-only evidence", ""] + [f"- {x}" for x in m["local_only"]["evidence"]]
    L += ["", "## Environment", ""] + [f"- {k}: {v}" for k, v in m["env"].items()] + [""]
    return "\n".join(L)


def to_assurance(report: dict[str, Any]) -> dict[str, Any]:
    """The repo's ``result.json`` contract. ``kind`` is 'confirmed' only for deterministic evidence."""
    tests = []
    for s in report["stages"]:
        st = {"passed": "passed", "failed": "failed", "error": "failed"}.get(s["status"], "skipped")
        tests.append({"name": f"logic-audit/{s['id']}", "status": st, "message": s.get("detail", ""), "severity": "high" if st == "failed" else "",
                      "kind": "confirmed" if s.get("deterministic") else "suspected"})
    ms = {"known_open_gaps": len(report.get("confirmed_gaps", [])), "findings_measured": len(report["analysis"]["findings"]),
          "egress_violations": report["meta"]["local_only"].get("violations", 0)}
    for arm, cats in report["analysis"]["profile"].items():
        k, n = sum(c["correct"] for c in cats.values()), sum(c["n_scored"] for c in cats.values())
        ms[f"accuracy_pooled[{arm}]"] = round(k / n, 4) if n else None     # pooled for trend only; the report forbids reading it as a score
    return {"tests": tests, "metrics": ms}


def write(report: dict[str, Any], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    (out / "report.md").write_text(render_md(report), encoding="utf-8")
    (out / "result.json").write_text(json.dumps(to_assurance(report), indent=2), encoding="utf-8")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
