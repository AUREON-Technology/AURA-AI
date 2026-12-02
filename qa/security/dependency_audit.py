"""Known-vulnerability audit of the locked dependencies.

    python dependency_audit.py python <output-dir>   # requirements.lock, via pip-audit
    python dependency_audit.py npm <output-dir>      # every package-lock.json in the repository

The Python reduction (strip hashes and the +cpu local segment, then require that nothing was
skipped) is the one backend-ci.yml uses, so the two cannot disagree.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NPM_PROJECTS = (".", "aura_admin", "aura_sandbox_broker")
NPM_SEVERITY = {"critical": "critical", "high": "high", "moderate": "medium", "low": "low"}


def python_audit() -> list[dict]:
    pins = []
    for line in (REPO / "aura_backend" / "requirements.lock").read_text(encoding="utf-8").splitlines():
        if re.match(r"^[A-Za-z0-9._-]+==", line):
            pins.append(re.sub(r"\+[A-Za-z0-9.]+$", "", line.rstrip(" \\\t")))
    reduced = Path(tempfile.mkdtemp()) / "audit.lock"
    reduced.write_text("\n".join(pins) + "\n", encoding="utf-8")
    done = subprocess.run(["pip-audit", "--disable-pip", "--no-deps", "-f", "json", "-r", str(reduced)],
                          capture_output=True, text=True, timeout=900)
    try:
        report = json.loads(done.stdout)
    except ValueError:
        return [{"name": "pip-audit ran", "status": "error", "message": done.stderr[-600:], "severity": "high"}]
    tests = []
    for package in report.get("dependencies", []):
        name = f"{package['name']}=={package.get('version', '?')}"
        if package.get("skip_reason"):
            tests.append({"name": name, "status": "failed", "severity": "high",
                          "message": f"not audited: {package['skip_reason']}"})
        elif package.get("vulns"):
            ids = ", ".join(f"{v['id']} (fixed in {', '.join(v.get('fix_versions', [])) or 'no release'})"
                            for v in package["vulns"])
            tests.append({"name": name, "status": "failed", "severity": "high", "message": ids})
        else:
            tests.append({"name": name, "status": "passed"})
    return tests


def npm_audit() -> list[dict]:
    npm = shutil.which("npm")
    tests: list[dict] = []
    for project in NPM_PROJECTS:
        if not (REPO / project / "package-lock.json").exists():
            continue
        done = subprocess.run([npm, "audit", "--json", "--package-lock-only"], cwd=REPO / project,
                              capture_output=True, text=True, encoding="utf-8", timeout=600)
        label = project if project != "." else "repository root"
        try:
            report = json.loads(done.stdout)
            found = report["vulnerabilities"]
        except (ValueError, KeyError):
            tests.append({"name": f"{label}: npm audit ran", "status": "error", "severity": "high",
                          "message": (done.stdout + done.stderr)[-600:]})
            continue
        tests.append({"name": f"{label}: npm audit ran", "status": "passed"})
        for name, entry in found.items():
            severity = NPM_SEVERITY.get(entry.get("severity", ""), "low")
            tests.append({"name": f"{label}: {name} {entry.get('range', '')}", "status": "failed",
                          "severity": severity,
                          "message": f"{entry.get('severity')} advisory; fix available: {bool(entry.get('fixAvailable'))}"})
    return tests


def main(kind: str, out: Path) -> int:
    tests = python_audit() if kind == "python" else npm_audit()
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps({"tests": tests}, indent=2), encoding="utf-8")
    bad = [t for t in tests if t["status"] != "passed"]
    for test in bad:
        print(f"{test.get('severity')}: {test['name']}: {test.get('message')}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
