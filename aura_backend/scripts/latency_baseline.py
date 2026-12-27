"""Latency baseline for one deployment: TTFT and whole-turn time, unplanned vs planned (KAN-140).

A thin layer over ``python -m scripts.loadtest run``. The load-test harness already times every
streamed turn; this adds only what a baseline needs on top of it:

* two scenarios, ``chat`` (no planning) and ``agent`` (``plan: true`` with search and a calculator),
  one virtual user, a fixed count of turns each, so the numbers are a latency, not a load;
* the revision the target reports in ``/health/ready`` is read before and after, and the run is
  marked INVALID if it changed (a deploy mid-run measures two builds);
* the run is marked INVALID if any turn was refused (a ``plan_limit`` refusal is a fast 4xx, not a
  latency), failed, or if "planned" turns ran no planning steps.

It prints a markdown table with the revision. It does not write into the repository: copy it into a
dated report under ``docs/reports/`` after reading it. A baseline against production needs a test
account whose plan covers ``2 * --turns`` messages (the built-in Free plan allows 4 an hour), and the
turns cost real inference.

    python -m scripts.latency_baseline --base-url https://api.example.test --tokens-file token.txt
    python -m scripts.latency_baseline --in-process            # harness check only; not a latency
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from typing import Any, Mapping, Sequence

SCENARIOS = ("chat", "agent")
LABELS = {"chat": "unplanned (`chat`)", "agent": "planned (`agent`, `plan: true`)"}


def revision_of(ready: Mapping[str, Any]) -> str | None:
    """The git sha a ``/health/ready`` body reports, or ``None`` when it does not identify one."""
    release = ready.get("release") if isinstance(ready, Mapping) else None
    sha = release.get("git_sha") if isinstance(release, Mapping) else None
    return sha or None


def fetch_revision(base_url: str, *, timeout: float = 20.0) -> str | None:
    try:
        with urllib.request.urlopen(base_url.rstrip("/") + "/health/ready", timeout=timeout) as resp:
            return revision_of(json.loads(resp.read().decode("utf-8")))
    except Exception:
        return None


def problems(result: Mapping[str, Any], before: str | None, after: str | None, *, check_revision: bool) -> list[str]:
    """Why this run is not a valid baseline. Empty means it is."""
    found: list[str] = []
    if check_revision:
        if before is None or after is None:
            found.append("the target did not report a revision before and after the run")
        elif before != after:
            found.append(f"the revision changed during the run ({before[:12]} -> {after[:12]})")
    for run in result.get("runs", []):
        for step in run.get("steps", []):
            for name, data in step.get("by_scenario", {}).items():
                if data.get("errors") and any(data["errors"].values()):
                    details = "; ".join(f"{k} x{n}" for k, n in data.get("top_error_details", []))
                    found.append(f"{name}: {data.get('requests', 0) - data.get('ok_iterations', 0)} "
                                 f"turn(s) failed or were refused ({details or 'see the JSON'})")
            counters = step.get("counters", {})
            if counters.get("agent.turns_without_steps"):
                found.append(f"agent: {counters['agent.turns_without_steps']} planned turn(s) ran no "
                             "planning steps, so they are not planned-turn latencies")
    return found


def _ms(value: Any) -> str:
    return "-" if value is None else f"{value:,.0f}"


def render(result: Mapping[str, Any], *, revision: str | None, target: str, issues: Sequence[str]) -> str:
    rows = []
    for run in result.get("runs", []):
        for step in run.get("steps", []):
            for name in SCENARIOS:
                data = step.get("by_scenario", {}).get(name)
                if not data:
                    continue
                ttft, e2e = data["ttft_ms"], data["e2e_ms"]
                rows.append(
                    f"| {LABELS[name]} | {data['requests']} | {_ms(ttft.get('p50'))} | {_ms(ttft.get('p95'))} "
                    f"| {_ms(e2e.get('p50'))} | {_ms(e2e.get('p95'))} | {_ms(e2e.get('max'))} |"
                )
    verdict = "VALID" if not issues else "INVALID, do not record these as a baseline"
    lines = [
        f"Target: {target}", f"Revision: {revision or 'not reported'}", f"Run: {verdict}", "",
        "| Turn | n | TTFT p50 ms | TTFT p95 ms | Total p50 ms | Total p95 ms | Total max ms |",
        "|---|---|---|---|---|---|---|", *rows,
    ]
    if issues:
        lines += ["", *[f"* {issue}" for issue in issues]]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", help="the deployment's API host, e.g. https://api.example.test")
    parser.add_argument("--in-process", action="store_true", help="run against an in-process gateway (harness check)")
    parser.add_argument("--tokens-file", help="one access token for a test account")
    parser.add_argument("--turns", type=int, default=10, help="turns per scenario (default 10)")
    parser.add_argument("--think", default="1",
                        help="seconds a person would pause between turns, 'N' or 'MIN-MAX' (default 1). A quick "
                             "burst can hit a provider's per-minute limit and measure that, not the latency")
    parser.add_argument("--max-output-tokens", type=int, default=256)
    parser.add_argument("--timeout", type=float, default=300.0, help="per-turn timeout in seconds")
    parser.add_argument("--out-dir", default=None, help="where the harness writes its JSON (default: a temp dir)")
    args = parser.parse_args(argv)
    if not args.base_url and not args.in_process:
        parser.error("--base-url is required (or --in-process)")
    if args.in_process and args.base_url:
        parser.error("--in-process and --base-url are exclusive")

    out_dir = args.out_dir or tempfile.mkdtemp(prefix="latency-baseline-")
    check_revision = bool(args.base_url)
    before = fetch_revision(args.base_url) if check_revision else None
    cmd = [
        sys.executable, "-m", "scripts.loadtest", "run", "--scenarios", ",".join(SCENARIOS), "--matrix", "1",
        "--iterations", str(args.turns), "--think", args.think, "--ramp", "0", "--cooldown", "0", "--no-model-probe",
        "--max-output-tokens", str(args.max_output_tokens), "--timeout", str(args.timeout),
        "--label", "latency-baseline", "--out-dir", out_dir,
    ]
    if args.in_process:
        cmd += ["--in-process", "--auth", "mint"]
    else:
        cmd += ["--base-url", args.base_url, "--auth", "tokens"]
        if args.tokens_file:
            cmd += ["--tokens-file", args.tokens_file]
    completed = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, env=os.environ)
    after = fetch_revision(args.base_url) if check_revision else None
    files = sorted(glob.glob(os.path.join(out_dir, "latency-baseline-*.json")))
    if completed.returncode not in (0, 1) or not files:
        print(f"the load-test harness did not produce a result (exit {completed.returncode})", file=sys.stderr)
        print(completed.stderr[-2000:], file=sys.stderr)
        return 2
    with open(files[-1], encoding="utf-8") as handle:
        result = json.load(handle)
    issues = problems(result, before, after, check_revision=check_revision)
    target = args.base_url or "in-process echo gateway (not a latency)"
    print(render(result, revision=after or before, target=target, issues=issues))
    print(f"harness output: {files[-1]}")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
