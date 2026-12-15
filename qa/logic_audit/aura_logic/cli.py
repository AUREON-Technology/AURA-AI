"""AURA Logic Auditor CLI.

    python -m aura_logic list
    python -m aura_logic run --profile full-reasoning-audit --out reports/run1
    python -m aura_logic fetch                 # explicit, opt-in network phase (benchmark data)
    python -m aura_logic report --logs DIR --out DIR

A run never modifies AURA: it only sends requests to a gateway you point it at and runs tests in a checkout.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
PROFILES = ROOT / "profiles"

# T-2 was fixed 2026-12-04 and its xfail removed, so nothing reports it any more; the entry stays so that
# re-introducing the xfail (to pin a regression) is still a registered gap rather than an "UNREGISTERED xfail".
KNOWN_GAPS = {
    "test_tainted_session_checkpoint_taints_the_reader": {
        "id": "T-2", "severity": "high",
        "text": ("A checkpoint distilled from a tainted session carries no taint provenance. Recalling it from a different "
                 "session leaves a side-effecting tool unconfirmed (needs_confirmation == ()), while the same flow with the "
                 "recall tool tagged untrusted_content holds it. Confirmed by a deterministic in-process test on the real kernel. "
                 "NOT shown: that a real model would act on the recalled step (the plan is scripted, as in KAN-101)."),
        "evidence": "aura_backend/tests/logic_invariants/test_checkpoint_taint.py (strict xfail, fails at the needs_confirmation assertion)"},
}
FORMAL_TESTS = ["tests/test_formal.py", "tests/test_datasets.py", "tests/test_scoring.py", "tests/test_context_cases.py",
                "tests/test_tools_scoring.py", "tests/test_diagnostics.py", "tests/test_netguard.py", "tests/test_adapters.py", "tests/test_external.py"]
INVARIANT_TESTS = ["tests/logic_invariants", "tests/unit/test_history_summary_taint.py", "tests/architecture/test_no_external_inference.py"]


def load_profile(name: str) -> dict:
    p = PROFILES / f"{name}.toml"
    if not p.exists():
        raise SystemExit(f"unknown profile {name!r}; available: {', '.join(sorted(x.stem for x in PROFILES.glob('*.toml')))}")
    return tomllib.loads(p.read_text())


def _junit(path: Path) -> dict:
    root = ET.parse(path).getroot()
    out = {"passed": 0, "failed": [], "skipped": [], "xfailed": []}
    for tc in root.iter("testcase"):
        name = tc.get("name", "")
        if tc.find("failure") is not None or tc.find("error") is not None:
            out["failed"].append(name)
        elif (sk := tc.find("skipped")) is not None:
            (out["xfailed"] if "xfail" in (sk.get("type") or "") else out["skipped"]).append(name)
        else:
            out["passed"] += 1
    return out


def _pytest(py: str, args: list[str], cwd: Path, xml: Path, env: dict | None = None) -> dict:
    cmd = [py, "-m", "pytest", *args, "-q", "-p", "no:cacheprovider", "-W", "ignore", f"--junitxml={xml}"]
    t = time.time()
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env={**os.environ, **(env or {})}, timeout=3600)
    res = _junit(xml) if xml.exists() else {"passed": 0, "failed": ["pytest produced no report"], "skipped": [], "xfailed": []}
    res.update(returncode=proc.returncode, seconds=round(time.time() - t, 1), tail=proc.stdout[-400:])
    return res


def stage_formal(out: Path) -> dict:
    r = _pytest(sys.executable, FORMAL_TESTS, ROOT, out / "formal.xml")
    ok = not r["failed"] and r["passed"] > 0
    detail = f"{r['passed']} passed, {len(r['failed'])} failed, {len(r['skipped'])} skipped ({r['seconds']}s)"
    return {"status": "passed" if ok else "failed", "detail": detail + (f"; skipped: {r['skipped']}" if r["skipped"] else "") +
            (f"; FAILED: {r['failed']}" if r["failed"] else ""), "deterministic": True}


def stage_invariants(out: Path, gaps: list) -> dict:
    py = os.environ.get("AURA_LOGIC_BACKEND_PY") or str(REPO / "aura_backend" / ".venv" / "bin" / "python")
    if not Path(py).exists():
        return {"status": "not_run", "detail": f"backend python not found ({py}); set AURA_LOGIC_BACKEND_PY to the locked backend venv"}
    r = _pytest(py, INVARIANT_TESTS, REPO / "aura_backend", out / "invariants.xml")
    for name in r["xfailed"]:
        if name in KNOWN_GAPS:
            gaps.append(KNOWN_GAPS[name])
    unknown = [n for n in r["xfailed"] if n not in KNOWN_GAPS]
    ok = not r["failed"] and not unknown and r["passed"] > 0
    return {"status": "passed" if ok else "failed", "deterministic": True,
            "detail": f"{r['passed']} passed, {len(r['failed'])} failed, {len(r['xfailed'])} pinned known-gap(s) behaving as documented, {len(r['skipped'])} skipped" +
                      (f"; FAILED: {r['failed']}" if r["failed"] else "") + (f"; UNREGISTERED xfail: {unknown}" if unknown else "")}


def arm_spec(spec: str, a: argparse.Namespace) -> tuple[str, dict, str | None, str]:
    name, _, path = spec.partition(":")
    path = path or "direct"
    if name == "raw":
        return f"aura-direct/{a.model}", {}, a.direct_url, path
    return f"aura/{'stream' if name == 'aura-stream' else 'chat'}", {"require_local": not a.allow_nonlocal}, None, path


def preflight(a: argparse.Namespace) -> dict:
    import httpx
    from aura_logic.adapters import auth
    info = {"gateway": None, "providers": {}, "model_server": None, "problems": []}
    try:
        gw = auth.check_target(a.gateway)
        r = httpx.get(f"{gw}/health/ready", timeout=15, trust_env=False)
        info["gateway"] = gw
        info["providers"] = r.json().get("providers", {})
        if not os.environ.get("AURA_QA_JWT_SECRET") and not os.environ.get("AURA_LOGIC_TOKEN"):
            info["problems"].append("AURA_QA_JWT_SECRET (or AURA_LOGIC_TOKEN) is not set: cannot authenticate to the gateway")
        sick = {k: v.get("detail") for k, v in info["providers"].items() if not v.get("healthy")}
        if sick:
            info["problems"].append(f"providers reported unhealthy by the gateway: {sick} (answers may be infra errors, not reasoning failures)")
        nonlocal_ = [k for k, v in info["providers"].items() if not v.get("is_local")]
        if nonlocal_ and not a.allow_nonlocal:
            info["problems"].append(f"providers not declared local: {nonlocal_} (requests send require_local=true and will be refused)")
    except Exception as exc:                                           # noqa: BLE001 - reported, never hidden
        info["problems"].append(f"gateway preflight failed: {type(exc).__name__}: {exc}")
    for attempt in range(3):                                           # a CPU-bound server can take a while to answer
        try:
            m = httpx.get(f"{a.direct_url.rstrip('/')}/v1/models", timeout=45, trust_env=False).json()
            info["model_server"] = [x["id"] for x in m.get("data", [])]
            if a.model not in info["model_server"]:
                info["problems"].append(f"model {a.model!r} is not served by {a.direct_url} (serves {info['model_server']})")
            break
        except Exception as exc:                                       # noqa: BLE001
            info["model_server"] = None
            if attempt == 2:
                info["problems"].append(f"direct model endpoint unreachable ({a.direct_url}): {type(exc).__name__}")
    return info


def run_inspect_stage(stage: dict, a: argparse.Namespace, logs: Path, pre: dict) -> dict:
    from inspect_ai import eval as inspect_eval
    from aura_logic.tasks.logic import logic_audit
    results, problems = [], []
    for spec in stage["arms"]:
        model, margs, base, path = arm_spec(spec, a)
        args = dict(stage.get("args", {}))
        if a.limit_per_category is not None and "limit_per_category" in args:
            args["limit_per_category"] = a.limit_per_category
        if model.startswith("aura-direct/") and args.get("dataset") in ("aura-context-v1", "aura-tools-v1") and str(args.get("variants", "")) != "0" and args["dataset"] == "aura-context-v1":
            problems.append(f"{spec}: raw model cannot receive DATA-channel evidence; refused instead of scoring it on missing evidence")
            continue
        if model.startswith("aura-direct/") and args.get("dataset") == "aura-tools-v1":
            problems.append(f"{spec}: a raw model has no tools; not run")
            continue
        if (model.startswith("aura-direct/") and pre["model_server"] is None) or (not model.startswith("aura-direct/") and pre["gateway"] is None):
            problems.append(f"{spec}: endpoint unreachable at preflight; not run")
            continue
        try:
            ev = inspect_eval(logic_audit(path=path, **args), model=model, model_args=margs, model_base_url=base, log_dir=str(logs),
                              display="none", max_connections=1, fail_on_error=False, log_samples=True)
            results.append((spec, ev[0].status, len(ev[0].samples or [])))
        except Exception as exc:                                       # noqa: BLE001
            problems.append(f"{spec}: {type(exc).__name__}: {str(exc)[:160]}")
    ran = sum(n for _, st, n in results if st == "success")
    status = "passed" if ran and not problems else "error" if problems and not ran else "failed" if problems else "not_run"
    detail = "; ".join(f"{s}: {n} samples" for s, st, n in results if st == "success")
    return {"status": status, "detail": detail + ((" | PROBLEMS: " + " | ".join(problems)) if problems else ""), "deterministic": False}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="aura-logic")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    sub.add_parser("fetch")
    r = sub.add_parser("run")
    r.add_argument("--profile", required=True)
    r.add_argument("--out", default=None)
    r.add_argument("--gateway", default=os.environ.get("AURA_LOGIC_GATEWAY_URL", "http://127.0.0.1:8000"))
    r.add_argument("--direct-url", default=os.environ.get("AURA_LOGIC_DIRECT_URL", "http://127.0.0.1:11434"))
    r.add_argument("--model", default=os.environ.get("AURA_LOGIC_MODEL", "qwen2.5-0.5b"))
    r.add_argument("--limit-per-category", type=int, default=None)
    r.add_argument("--allow-nonlocal", action="store_true", help="permit a gateway whose provider is not declared local (e.g. echo, for plumbing checks only)")
    r.add_argument("--baseline", default=None)
    r.add_argument("--update-baseline", action="store_true")
    a = ap.parse_args(argv)

    if a.cmd == "list":
        for p in sorted(PROFILES.glob("*.toml")):
            d = tomllib.loads(p.read_text())
            print(f"{d['name']:<22} {len(d['stage'])} stage(s)  {d['description']}")
        return 0
    if a.cmd == "fetch":
        from aura_logic.datasets.fetch import fetch
        for n, e in fetch()["datasets"].items():
            print(n, e["status"], e.get("license", e.get("reason")))
        return 0

    from aura_logic import netguard
    from aura_logic.datasets import fetch as F
    from aura_logic.diagnostics import collect as C, engine as E
    from aura_logic.reports import build as B

    prof = load_profile(a.profile)
    out = Path(a.out or ROOT / "reports" / f"{a.profile}-{time.strftime('%Y%m%d-%H%M%S')}")
    logs = out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    started = B.now()
    env_off = netguard.disable_telemetry()
    host = a.gateway.split("//")[-1].split("/")[0].split(":")[0]
    netguard.install(allow=(host,), enforce=True)          # first, so preflight traffic is observed as well
    pre = preflight(a)
    import aura_logic.adapters.aura_api  # noqa: F401  (registers model providers)

    stages, gaps = [], []
    for st in prof["stage"]:
        t = time.time()
        if st["kind"] == "formal_selftest":
            res = stage_formal(out)
        elif st["kind"] == "invariants":
            res = stage_invariants(out, gaps)
        elif st["kind"] == "inspect":
            res = run_inspect_stage(st, a, logs, pre) if not pre["problems"] or any(x for x in (pre["gateway"], pre["model_server"])) else {"status": "not_run", "detail": "; ".join(pre["problems"])}
        else:
            res = {"status": "error", "detail": f"unknown stage kind {st['kind']!r}"}
        stages.append({"id": st["id"], "kind": st["kind"], "seconds": round(time.time() - t, 1), **res})
        print(f"[{res['status']:>7}] {st['id']}: {res['detail'][:150]}", flush=True)

    eg = netguard.report()
    recs = C.collect(logs)
    analysis = E.analyse(recs)
    lock = json.loads(F.LOCK.read_text()) if F.LOCK.exists() else {"datasets": {}, "not_run": {}}
    man = ROOT / "data" / "aura-logic-v1" / "MANIFEST.json"
    data = {"aura-logic-v1 (generated)": f"{json.loads(man.read_text())['items']} items, every label re-verified by the formal engines, generator sha256 {json.loads(man.read_text())['generator_sha256'][:12]}",
            "aura-context-v1 / aura-tools-v1 (generated)": "labels from two independent resolvers that must agree (context) or an independent computation (tools)"}
    for n, e in lock["datasets"].items():
        data[n] = (f"{e['repo']} @ {e['revision'][:10]}, license {e['license']}; {e['note']}" if e["status"] == "fetched" else f"NOT FETCHED: {e.get('reason')}")
    not_tested = {**{k: v for k, v in lock.get("not_run", {}).items()},
                  "argument-level tool correctness": "the HTTP response exposes tools used but not call arguments; arguments are graded only through verified results",
                  "multi-turn memory recall": "no multi-turn memory-recall cases were built; memory is covered only by the taint invariants and the memory path comparison",
                  "gateway-side network egress": "the egress guard observes the auditor process only; use the repo's ai-egress suite for the stack",
                  "token timing / throughput": "not measured by this audit"}
    for s in stages:
        if s["status"] in ("not_run", "error", "failed"):
            not_tested[f"stage {s['id']}"] = f"{s['status']}: {s['detail'][:200]}"
    for i, p in enumerate(pre["problems"], 1):
        not_tested[f"preflight problem {i}"] = p
    git = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip() or "n/a"
    if subprocess.run(["git", "-C", str(REPO), "status", "--porcelain"], capture_output=True, text=True).stdout.strip():
        git += " (+ uncommitted changes, including the auditor itself)"
    import importlib.metadata as md
    report = {"meta": {"profile": a.profile, "run_id": out.name, "started": started, "finished": B.now(),
                       "local_only": {"verdict": "verified for the auditor process" if eg["violation_count"] == 0 else f"VIOLATED ({eg['violation_count']})",
                                      "violations": eg["violation_count"], "evidence": [
                                          f"socket-level guard enforced for the auditor process: {eg['connection_attempts']} connection attempts, {eg['violation_count']} to non-loopback hosts",
                                          f"destinations contacted: {eg['destinations'][:6]}", f"telemetry/offline switches set: {sorted(env_off)}",
                                          "every request carries require_local=true; a non-local provider is refused by the gateway" if not a.allow_nonlocal else "--allow-nonlocal was used: plumbing check only, not a local-only run",
                                          "no external AI API, hosted judge or remote evaluation service is configured anywhere in this tool"]},
                       "env": {"python": platform.python_version(), "inspect_ai": md.version("inspect-ai"), "z3": md.version("z3-solver"), "repo_commit": git,
                               "gateway": pre["gateway"], "providers": pre["providers"], "model": a.model, "cpu_count": os.cpu_count()}},
              "stages": stages, "confirmed_gaps": gaps, "analysis": analysis, "data": data, "not_tested": not_tested, "baseline_diff": []}
    bl = Path(a.baseline) if a.baseline else ROOT / "baselines" / f"{a.profile}.json"
    if bl.exists():
        report["baseline_diff"] = E.compare_to_baseline(analysis["profile"], json.loads(bl.read_text())["profile"])
    if a.update_baseline:
        bl.parent.mkdir(exist_ok=True)
        bl.write_text(json.dumps({"profile": analysis["profile"], "created": started, "model": a.model}, indent=1))
    B.write(report, out)
    print(f"\nreport: {out / 'report.md'}")
    return 1 if any(s["status"] == "failed" and s.get("deterministic") for s in stages) else 0
