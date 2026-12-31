"""Command line entry point: ``python scripts/aura-test.py --profile <name>``.

Exit codes: 0 gate passed, 1 gate blocked, 2 usage or configuration error.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import platform
import secrets
import subprocess
import sys
import time
from pathlib import Path

from . import gate, report
from .config import QA_ROOT, REPO_ROOT, ConfigError, load_gate_policy, load_registry, load_waivers
from .runner import Runner, missing_requirements, tool_versions

ENVIRONMENTS = ("local", "ci", "staging")


def _git(*args: str) -> str:
    done = subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True,
                          timeout=60, check=False)
    return done.stdout.strip() if done.returncode == 0 else ""


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="aura-test", description="AURA Assurance test orchestrator")
    p.add_argument("--profile", default="unit")
    p.add_argument("--suite", action="append", default=[], help="run only this suite (repeatable)")
    p.add_argument("--component", action="append", default=[],
                   help="backend, client, admin, hostd, broker, platform (repeatable)")
    p.add_argument("--env", dest="environment", choices=ENVIRONMENTS, default="local")
    p.add_argument("--jobs", type=int, default=1, help="parallel-safe suites to run at once")
    p.add_argument("--timeout-scale", type=float, default=1.0)
    p.add_argument("--out", type=Path, default=QA_ROOT / "reports" / "runs")
    p.add_argument("--keep-stack", action="store_true", help="leave the disposable stack running")
    p.add_argument("--image-digest", default=os.environ.get("AURA_QA_IMAGE_DIGEST", ""))
    p.add_argument("--list", action="store_true", help="list the profile's suites and prerequisites")
    p.add_argument("--verify-report", type=Path,
                   help="check a finished release report instead of running anything")
    p.add_argument("--sha", default="", help="with --verify-report: the commit about to be deployed")
    return p


def verify_report(path: Path, sha: str, image_digest: str) -> list[str]:
    """Why this report does not authorise deploying ``sha``. Empty means it does."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        outcome = data["decision"]["outcome"]
    except (OSError, ValueError, KeyError) as exc:
        return [f"unreadable report: {exc}"]
    problems = []
    if data.get("profile") not in ("release", "full"):
        problems.append(f"profile {data.get('profile')!r} is not a release profile")
    if data.get("filtered"):
        problems.append("the run was filtered to a subset of suites")
    if outcome not in (gate.PASS, gate.PASS_WITH_WAIVERS):
        problems.append(f"gate outcome is {outcome}")
    if not sha or data.get("commit") != sha:
        problems.append(f"report is for {data.get('commit', '?')[:12]}, not {sha[:12] or '(no sha given)'}")
    if data.get("dirty"):
        problems.append("the tested tree had uncommitted changes")
    if image_digest and data.get("image_digest") != image_digest:
        problems.append("the tested image digest differs from the one being promoted")
    return problems


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    if args.verify_report:
        problems = verify_report(args.verify_report, args.sha or _git("rev-parse", "HEAD"),
                                 args.image_digest)
        if problems:
            print("RELEASE NOT AUTHORISED")
            for problem in problems:
                print(f"  - {problem}")
            return 1
        print("Release authorised by report.")
        return 0

    try:
        registry = load_registry()
        suites = registry.select(args.profile, tuple(args.suite), tuple(args.component))
        policy = load_gate_policy()
        waivers = load_waivers()
    except (ConfigError, OSError, ValueError) as exc:
        print(f"configuration error: {exc}", file=sys.stderr)
        return 2
    if not suites:
        print("no suites match that selection", file=sys.stderr)
        return 2

    env = {k: v for k, v in os.environ.items() if k.startswith("AURA_QA_") or k in ("AURA_ADB",)}
    env["AURA_QA_ENVIRONMENT"] = args.environment

    if args.list:
        for suite in suites:
            missing = missing_requirements(suite, {**os.environ, **env})
            state = "ready" if not missing else "needs " + ", ".join(missing)
            print(f"{suite.id:32} {suite.category:12} {suite.severity:9} "
                  f"{'required' if suite.required else 'optional':9} {state}")
        return 0

    started = dt.datetime.now(dt.timezone.utc)
    run_id = started.strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(3)
    run_dir = (args.out / run_id).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    commit = _git("rev-parse", "HEAD")
    dirty = bool(_git("status", "--porcelain"))
    print(f"run {run_id}: profile {args.profile}, {len(suites)} suites, commit {commit[:12]}")

    runner = Runner(
        registry, run_dir, run_id, env,
        staging_hosts=tuple(policy.get("targets", {}).get("staging_hosts", [])),
        timeout_scale=args.timeout_scale, keep_stack=args.keep_stack,
        say=lambda line: print(line, flush=True),
    )
    clock = time.monotonic()
    results = runner.run(suites, jobs=args.jobs)
    decision = gate.evaluate(results, policy, waivers, profile=args.profile)
    meta = {
        "run_id": run_id,
        "profile": args.profile,
        "filtered": bool(args.suite or args.component),
        "environment": args.environment,
        "commit": commit,
        "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": dirty,
        "image_digest": args.image_digest,
        "started_at": started.isoformat(timespec="seconds"),
        "duration_s": round(time.monotonic() - clock, 1),
        "host": f"{platform.system()} {platform.release()}",
        "tools": tool_versions(),
    }
    paths = report.write_reports(run_dir, meta, results, decision)
    print()
    print(report.render_summary(json.loads(paths["json"].read_text(encoding="utf-8"))))
    print(f"HTML report: {paths['html']}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(paths["summary"].read_text(encoding="utf-8"))
    return 1 if decision.outcome == gate.BLOCK else 0
