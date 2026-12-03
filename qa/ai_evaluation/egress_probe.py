"""Prove the AI evaluation network cannot reach the outside, from inside it.

    python egress_probe.py <output-dir>

"No evaluation data leaves the machine" is otherwise only a setting in two tools. Each probe
must FAIL to connect; the last check confirms the local model is still reachable, so a dead
network cannot pass for an isolated one.
"""

from __future__ import annotations

import json
import socket
import sys
import urllib.request
from pathlib import Path

OUTSIDE = (("1.1.1.1", 443), ("8.8.8.8", 53), ("api.openai.com", 443), ("api.anthropic.com", 443),
           ("api.promptfoo.app", 443), ("app.confident-ai.com", 443), ("huggingface.co", 443))


def reachable(host: str, port: int) -> bool:
    try:
        with socket.create_connection((host, port), timeout=6):
            return True
    except OSError:
        return False


def main(out: Path) -> int:
    tests = []
    for host, port in OUTSIDE:
        open_ = reachable(host, port)
        tests.append({"name": f"no route to {host}:{port}", "severity": "critical",
                      "status": "failed" if open_ else "passed",
                      "message": "an outbound connection succeeded" if open_ else ""})
    try:
        with urllib.request.urlopen("http://ollama:11434/api/tags", timeout=20) as response:
            names = [m["name"] for m in json.load(response)["models"]]
        tests.append({"name": "local model server is reachable and has models", "severity": "high",
                      "status": "passed" if names else "failed", "message": "" if names else "no models pulled"})
    except OSError as exc:
        tests.append({"name": "local model server is reachable and has models", "severity": "high",
                      "status": "failed", "message": str(exc)})
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps({"tests": tests}, indent=2), encoding="utf-8")
    for test in tests:
        print(test["status"], test["name"], test["message"])
    return 0 if all(t["status"] == "passed" for t in tests) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
