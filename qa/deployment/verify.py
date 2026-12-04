"""Deployment contract checks.

    python verify.py image <output-dir>     # the built backend image (AURA_QA_BACKEND_IMAGE)
    python verify.py staging <output-dir>   # a deployed staging URL (AURA_QA_STAGING_URL)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura_assurance.config import load_gate_policy  # noqa: E402
from aura_assurance.targets import check_target  # noqa: E402


class Checks:
    def __init__(self) -> None:
        self.tests: list[dict] = []

    def add(self, name: str, ok: bool, message: str = "", severity: str = "high") -> None:
        self.tests.append({"name": name, "status": "passed" if ok else "failed",
                           "message": "" if ok else message[:600], "severity": severity})
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {message[:300]}"))


def docker(*args: str, timeout: int = 600) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, text=True, timeout=timeout)


def image_contract(checks: Checks) -> None:
    image = os.environ.get("AURA_QA_BACKEND_IMAGE") or "aura-qa-gateway:local"
    inspected = docker("image", "inspect", image)
    if inspected.returncode != 0:
        checks.add("the backend image exists", False, f"{image}: {inspected.stderr}", "critical")
        return
    config = json.loads(inspected.stdout)[0]["Config"]
    checks.add("image runs as a non-root user", config.get("User") not in ("", "root", "0", None),
               f"User={config.get('User')!r}", "critical")
    environment = dict(item.split("=", 1) for item in config.get("Env", []))
    expected = os.environ.get("AURA_QA_EXPECTED_SHA", "")
    if expected:
        checks.add("image carries the commit it was built from", environment.get("AURA_GIT_SHA") == expected,
                   f"AURA_GIT_SHA={environment.get('AURA_GIT_SHA')!r}, expected {expected}", "critical")
    baked = [k for k in environment if any(w in k for w in ("SECRET", "PASSWORD", "API_KEY", "TOKEN"))
             and environment[k]]
    checks.add("no secret-named variable is baked into the image", not baked, str(baked), "critical")
    for environment_name in ("production", "staging"):
        # Misconfiguration must stop the process, not start an unsafe one.
        name = f"aura-qa-refuse-{environment_name}"
        docker("rm", "-f", name)
        try:
            done = docker("run", "--name", name, "-e", f"AURA_ENVIRONMENT={environment_name}",
                          "-e", "AURA_ALLOW_MOCK_AUTH=true", "-e", "AURA_WORKERS=1", image,
                          "python", "-c", "import aura_service", timeout=180)
            code, output = done.returncode, done.stderr + done.stdout
        except subprocess.TimeoutExpired:
            code, output = 0, "still running after 180s"
        finally:
            docker("rm", "-f", name)
        checks.add(f"refuses to start as {environment_name} with mock auth and no configuration",
                   code != 0, output[-500:], "critical")


def get(url: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(url, timeout=30) as response:
            return response.status, response.read().decode(errors="replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace")
    except OSError as exc:
        return 0, str(exc)


def staging_contract(checks: Checks) -> None:
    hosts = tuple(load_gate_policy().get("targets", {}).get("staging_hosts", []))
    extra = os.environ.get("AURA_QA_STAGING_HOST", "")
    base = check_target(os.environ["AURA_QA_STAGING_URL"].rstrip("/"), hosts + ((extra,) if extra else ()))
    expected = os.environ.get("AURA_QA_EXPECTED_SHA", "")
    deadline = time.monotonic() + 600
    served = ""
    while time.monotonic() < deadline:
        status, body = get(f"{base}/health/version")
        served = json.loads(body).get("git_sha", "") if status == 200 else ""
        if served and (not expected or served == expected):
            break
        time.sleep(10)
    checks.add("staging serves the tested commit", bool(served) and (not expected or served == expected),
               f"served {served!r}, expected {expected!r}", "critical")
    status, body = get(f"{base}/health/ready")
    checks.add("staging is ready (stores, providers, schema)",
               status == 200 and '"healthy":true' in body.replace(" ", ""), f"{status} {body[:500]}", "critical")
    status, _ = get(f"{base}/openapi.json")
    checks.add("the API description is not exposed", status == 404, f"HTTP {status}")
    status, _ = get(f"{base}/api/v3/memory")
    checks.add("an anonymous request is refused", status == 401, f"HTTP {status}", "critical")


def main(kind: str, out: Path) -> int:
    checks = Checks()
    {"image": image_contract, "staging": staging_contract}[kind](checks)
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps({"tests": checks.tests}, indent=2), encoding="utf-8")
    return 0 if all(t["status"] == "passed" for t in checks.tests) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], Path(sys.argv[2])))
