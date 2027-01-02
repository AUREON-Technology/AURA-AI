"""Known-vulnerability audit of the locked dependencies.

    python dependency_audit.py python <output-dir>   # requirements.lock and the file reader's, via pip-audit
    python dependency_audit.py npm <output-dir>      # every package-lock.json in the repository

backend-ci.yml's ``pip-audit`` job runs this same script, so the two cannot disagree. The Python pins
are reduced first: hashes and the ``+cpu`` local segment go (``torch==2.13.0+cpu`` has no PyPI entry, and
pip-audit silently *skips* what it cannot resolve), then nothing may be skipped and torch must be there.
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
#: Findings accepted for now, by exact pin: ``{pin: {advisory id: why}}``. An entry covers that advisory on
#: that version only while no release fixes it: once one does, or the pin moves, the audit fails until the
#: entry is dealt with. Add one only with a reason that can be checked in this repository.
ACCEPTED = {
    "pillow==13.0.0": {
        "CVE-2026-137940": "ImageMath integer divide or modulo by -1 can crash the process; AURA never uses "
                           "PIL.ImageMath (qa/tests/test_dependency_audit.py checks), and no release fixes it yet",
    },
}
NPM_SEVERITY = {"critical": "critical", "high": "high", "moderate": "medium", "low": "low"}


def python_pins(lock: str) -> list[str]:
    """The lock's ``name==version`` lines, without hashes, continuations or a local version segment."""
    return [re.sub(r"\+[A-Za-z0-9.]+$", "", line.rstrip(" \\\t"))
            for line in lock.splitlines() if re.match(r"^[A-Za-z0-9._-]+==", line)]


def judge(report: dict, accepted: dict[str, dict[str, str]]) -> list[dict]:
    """One result per audited package, from pip-audit's JSON report, plus one per stale exception."""
    tests, used = [], set()
    for package in report.get("dependencies", []):
        name = f"{package['name']}=={package.get('version', '?')}"
        if package.get("skip_reason"):
            tests.append({"name": name, "status": "failed", "severity": "high",
                          "message": f"not audited: {package['skip_reason']}"})
            continue
        open_ids = []
        for vuln in package.get("vulns") or []:
            fixes = vuln.get("fix_versions") or []
            known = {vuln["id"], *(vuln.get("aliases") or [])} & accepted.get(name, {}).keys()
            if known:
                used |= {(name, advisory) for advisory in known}
            if not known or fixes:
                open_ids.append(f"{vuln['id']} (fixed in {', '.join(fixes) or 'no release'})")
        if open_ids:
            tests.append({"name": name, "status": "failed", "severity": "high", "message": ", ".join(open_ids)})
        else:
            tests.append({"name": name, "status": "passed"})
    for name, advisories in accepted.items():
        for advisory in advisories:
            if (name, advisory) not in used:
                tests.append({"name": f"accepted {advisory} on {name}", "status": "failed", "severity": "high",
                              "message": "no longer reported: remove it from ACCEPTED"})
    return tests


def python_audit() -> list[dict]:
    pins = python_pins((REPO / "aura_backend" / "requirements.lock").read_text(encoding="utf-8"))
    if not any(re.fullmatch(r"torch==[0-9.]+", pin) for pin in pins):
        return [{"name": "lock reduced to pins", "status": "error", "severity": "high",
                 "message": "requirements.lock no longer yields a plain torch==<version> pin"}]
    # The file reader's own image (ADR-096). Shared packages carry the same pin in both locks.
    reader = python_pins((REPO / "aura_backend" / "requirements-reader.lock").read_text(encoding="utf-8"))
    pins += [pin for pin in reader if pin not in pins]
    reduced = Path(tempfile.mkdtemp()) / "audit.lock"
    reduced.write_text("\n".join(pins) + "\n", encoding="utf-8")
    done = subprocess.run(["pip-audit", "--disable-pip", "--no-deps", "-f", "json", "-r", str(reduced)],
                          capture_output=True, text=True, timeout=900)
    try:
        report = json.loads(done.stdout)
    except ValueError:
        return [{"name": "pip-audit ran", "status": "error", "message": done.stderr[-600:], "severity": "high"}]
    return judge(report, ACCEPTED)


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
