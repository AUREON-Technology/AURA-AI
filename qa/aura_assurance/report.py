"""Report rendering: report.json, junit.xml, report.html and summary.md."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from .gate import Decision
from .junit import write_junit
from .model import CONFIRMED, SuiteResult, Status, suite_from_dict
from .redact import redact_obj

_COLOURS = {"passed": "#1a7f37", "failed": "#cf222e", "error": "#cf222e", "flaky": "#9a6700",
            "skipped": "#6e7781", "incomplete": "#9a6700", "not_run": "#6e7781"}


def totals(results: list[SuiteResult]) -> dict[str, int]:
    keys = ("total", "passed", "failed", "errors", "skipped", "flaky")
    out = {k: sum(getattr(r.counts, k) for r in results) for k in keys}
    for status in Status:
        out[f"suites_{status.value}"] = sum(1 for r in results if r.status is status)
    out["suites"] = len(results)
    return out


def write_reports(run_dir: Path, meta: dict[str, Any], results: list[SuiteResult],
                  decision: Decision) -> dict[str, Path]:
    payload = redact_obj({
        **meta,
        "totals": totals(results),
        "decision": decision.to_dict(),
        "suites": [r.to_dict() for r in results],
    })
    paths = {
        "json": run_dir / "report.json",
        "junit": run_dir / "junit.xml",
        "html": run_dir / "report.html",
        "summary": run_dir / "summary.md",
    }
    paths["json"].write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    write_junit([suite_from_dict(s) for s in payload["suites"]], paths["junit"])  # redacted copy
    paths["html"].write_text(render_html(payload), encoding="utf-8")
    paths["summary"].write_text(render_summary(payload), encoding="utf-8")
    return paths


def render_summary(report: dict[str, Any]) -> str:
    decision, count = report["decision"], report["totals"]
    lines = [
        f"## AURA Assurance: {decision['outcome']}",
        "",
        f"Run `{report['run_id']}` · profile `{report['profile']}` · environment "
        f"`{report['environment']}` · commit `{report['commit'][:12]}`"
        + (" (uncommitted changes)" if report.get("dirty") else ""),
        "",
        f"Suites: {count['suites']} ({count['suites_passed']} passed, {count['suites_failed']} failed, "
        f"{count['suites_error']} errored, {count['suites_flaky']} flaky, "
        f"{count['suites_incomplete']} incomplete, {count['suites_not_run']} not run, "
        f"{count['suites_skipped']} skipped)",
        f"Tests: {count['total']} ({count['passed']} passed, {count['failed']} failed, "
        f"{count['errors']} errors, {count['skipped']} skipped)",
        "",
        "| Suite | Status | Tests | Time | Note |",
        "|---|---|---|---|---|",
    ]
    for s in report["suites"]:
        note = (s["reason"] or "").replace("|", "/").replace("\n", " ")[:140]
        c = s["counts"]
        lines.append(f"| {s['id']} | {s['status']} | {c['passed']}/{c['total']} | "
                     f"{s['duration_s']:.0f}s | {note} |")
    for title, key in (("Blocking", "blockers"), ("Waived", "waived"), ("Warnings", "warnings")):
        issues = decision[key]
        if not issues:
            continue
        lines += ["", f"### {title} ({len(issues)})", ""]
        for i in issues[:40]:
            where = f"{i['suite']} · {i['test']}" if i["test"] else i["suite"]
            lines.append(f"- **{i['severity']}** {where}: {i['reason']}"
                         + (f" _(waiver {i['waiver']})_" if i["waiver"] else ""))
        if len(issues) > 40:
            lines.append(f"- … {len(issues) - 40} more in report.json")
    return "\n".join(lines) + "\n"


def render_html(report: dict[str, Any]) -> str:
    e = html.escape
    decision = report["decision"]
    verdict_colour = "#cf222e" if decision["outcome"] == "BLOCK" else "#1a7f37"

    def table(rows: list[tuple[str, str]]) -> str:
        return "<table>" + "".join(f"<tr><th>{e(k)}</th><td>{e(v)}</td></tr>" for k, v in rows) + "</table>"

    parts = [
        "<!doctype html><html lang='en'><meta charset='utf-8'>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'>",
        f"<title>AURA Assurance {e(report['run_id'])}</title><style>",
        "body{font:14px/1.45 system-ui,sans-serif;margin:24px;max-width:1100px;color:#1f2328}",
        "table{border-collapse:collapse;margin:8px 0}th,td{border:1px solid #d0d7de;padding:4px 8px;"
        "text-align:left;vertical-align:top}pre{background:#f6f8fa;padding:8px;overflow:auto;"
        "max-height:340px;white-space:pre-wrap}details{margin:6px 0}.s{font-weight:600}</style>",
        f"<h1>AURA Assurance: <span style='color:{verdict_colour}'>{e(decision['outcome'])}</span></h1>",
        table([
            ("Run", report["run_id"]), ("Profile", report["profile"]),
            ("Environment", report["environment"]), ("Commit", report["commit"]),
            ("Uncommitted changes", "yes" if report.get("dirty") else "no"),
            ("Image digest", report.get("image_digest") or "none"),
            ("Started", report["started_at"]), ("Duration", f"{report['duration_s']:.0f}s"),
        ]),
        "<h2>Tool versions</h2>", table(list(report.get("tools", {}).items())),
    ]
    for title, key in (("Blocking issues", "blockers"), ("Waived", "waived"), ("Warnings", "warnings")):
        issues = decision[key]
        if issues:
            parts.append(f"<h2>{title} ({len(issues)})</h2><table><tr><th>Severity</th><th>Suite</th>"
                         "<th>Test</th><th>Reason</th></tr>")
            parts += [f"<tr><td>{e(i['severity'])}</td><td>{e(i['suite'])}</td><td>{e(i['test'])}</td>"
                      f"<td>{e(i['reason'])} {e(i['waiver'])}</td></tr>" for i in issues]
            parts.append("</table>")
    parts.append("<h2>Suites</h2>")
    for s in report["suites"]:
        c = s["counts"]
        opened = " open" if s["status"] in ("failed", "error") else ""
        parts.append(
            f"<details{opened}><summary><span class='s' style='color:{_COLOURS[s['status']]}'>"
            f"{e(s['status'])}</span> {e(s['id'])}: {e(s['title'])} "
            f"({c['passed']}/{c['total']}, {s['duration_s']:.0f}s) {e(s['reason'])}</summary>")
        parts.append(table([
            ("Subsystem", s["subsystem"]), ("Severity", s["severity"]),
            ("Reproduce", s["reproduce"]), ("Command", s["command"]),
        ]))
        for f in s["failures"][:60]:
            label = "Confirmed defect" if f["kind"] == CONFIRMED else (
                "Suspected (not confirmed)" if f["kind"] == "suspected" else "Environment problem")
            parts.append(f"<h4>{e(label)} · {e(f['severity'])} · {e(f['test'])}</h4><p>{e(f['message'])}</p>")
            if f["hypothesis"]:
                parts.append(f"<p><em>Hypothesis (automated guess, unverified): {e(f['hypothesis'])}</em></p>")
            if f["detail"]:
                parts.append(f"<pre>{e(f['detail'])}</pre>")
        if s["metrics"]:
            parts.append(f"<h4>Metrics</h4><pre>{e(json.dumps(s['metrics'], indent=2))}</pre>")
        if s["skipped_tests"]:
            parts.append(f"<details><summary>Skipped ({len(s['skipped_tests'])})</summary><pre>"
                         + e("\n".join(s["skipped_tests"])) + "</pre></details>")
        if s["artifacts"]:
            parts.append("<p>Evidence: " + " · ".join(
                f"<a href='{e(a)}'>{e(a.rsplit('/', 1)[-1])}</a>" for a in s["artifacts"][:40]) + "</p>")
        if s["status"] not in ("passed", "not_run") and s["output_tail"]:
            parts.append(f"<details><summary>Output tail</summary><pre>{e(s['output_tail'])}</pre></details>")
        parts.append("</details>")
    return "\n".join(parts) + "</html>\n"
