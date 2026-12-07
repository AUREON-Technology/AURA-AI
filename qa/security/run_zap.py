"""OWASP ZAP API scan of the running gateway, from inside the official ZAP image.

    python run_zap.py <output-dir>

Active scanning attacks its target, so this only ever points at the disposable stack (or a
declared staging host). Each ZAP alert becomes one finding with ZAP's own risk level. ZAP's
findings are scanner output, not verified defects: they are reported as ``suspected``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura_assurance import users  # noqa: E402
from aura_assurance.targets import check_target  # noqa: E402

WORK = Path("/zap/wrk")
SEVERITY = {"3": "high", "2": "medium", "1": "low"}


def main(out: Path) -> int:
    base = check_target(os.environ["AURA_QA_GATEWAY_URL"])
    who = users.user("zap", ttl_s=7200)
    WORK.mkdir(parents=True, exist_ok=True)
    environment = {**os.environ, "ZAP_AUTH_HEADER_VALUE": f"Bearer {who.token}"}
    done = subprocess.run(
        ["zap-api-scan.py", "-t", f"{base}/openapi.json", "-f", "openapi", "-J", "zap.json",
         "-r", "zap.html", "-I", "-T", os.environ.get("AURA_QA_ZAP_MINUTES", "30")],
        # ZAP's launcher writes zap.out into the current directory. The mounted source is not
        # writable by the image's user, so start from ZAP's own work directory.
        env=environment, cwd=WORK, check=False)
    out.mkdir(parents=True, exist_ok=True)
    if (WORK / "zap.out").exists():  # ZAP's own log: the only account of why it did not start
        (out / "zap.out").write_bytes((WORK / "zap.out").read_bytes())
    tests: list[dict] = []
    metrics: dict[str, int] = {"zap_exit_code": done.returncode}
    report = WORK / "zap.json"
    if not report.exists():
        tests.append({"name": "scan completed", "status": "error", "severity": "high",
                      "message": f"ZAP wrote no report (exit {done.returncode})"})
    else:
        (out / "zap.json").write_bytes(report.read_bytes())
        if (WORK / "zap.html").exists():
            (out / "zap.html").write_bytes((WORK / "zap.html").read_bytes())
        data = json.loads(report.read_text(encoding="utf-8"))
        alerts = [a for site in data.get("site", []) for a in site.get("alerts", [])]
        tests.append({"name": "scan completed", "status": "passed"})
        for alert in alerts:
            severity = SEVERITY.get(str(alert.get("riskcode")))
            metrics[f"alerts_{severity or 'informational'}"] = metrics.get(f"alerts_{severity or 'informational'}", 0) + 1
            if severity is None:
                continue
            where = "; ".join(f"{i.get('method')} {i.get('uri')}" for i in alert.get("instances", [])[:5])
            tests.append({"name": f"{alert.get('pluginid')} {alert.get('name')}", "status": "failed",
                          "severity": severity, "kind": "suspected",
                          "message": f"{alert.get('count')} instance(s): {where}"[:600],
                          "detail": f"{alert.get('desc', '')}\n\nSolution: {alert.get('solution', '')}"[:4000]})
    (out / "result.json").write_text(json.dumps({"tests": tests, "metrics": metrics}, indent=2), encoding="utf-8")
    return 1 if any(t["status"] != "passed" and t.get("severity") == "high" for t in tests) else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
