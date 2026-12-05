"""Dependency-failure drills against the disposable stack: stop one service, watch, restart.

Runs on the host (it controls containers) with the standard library only. It refuses to touch any
container outside the ``aura-qa`` compose project, and talks only to loopback.

    python qa/resilience/drills.py <output-dir>
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura_assurance import users  # noqa: E402
from aura_assurance.targets import check_target  # noqa: E402

PROJECT = "aura-qa"
GATEWAY = check_target("http://127.0.0.1:18000")
NO_INFERENCE = check_target("http://127.0.0.1:18001")
#: A request during an outage must be answered within this, success or failure. Hanging is the bug.
ANSWER_WITHIN_S = 60
RECOVER_WITHIN_S = 180


def docker(*args: str) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=180, check=True)
    return done.stdout.strip()


def container(service: str) -> str:
    found = docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}",
                   "--filter", f"label=com.docker.compose.service={service}")
    if not found:
        raise RuntimeError(f"no {PROJECT} container for service {service}")
    return found.splitlines()[0]


def call(method: str, url: str, who: users.SyntheticUser | None = None, body: dict | None = None,
         timeout: float = ANSWER_WITHIN_S) -> tuple[int, str, float]:
    """(status, body, seconds). Status 0 means no HTTP answer at all."""
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Content-Type", "application/json")
    if who:
        request.add_header("Authorization", who.headers["Authorization"])
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read().decode(errors="replace"), time.monotonic() - started
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode(errors="replace"), time.monotonic() - started
    except Exception as exc:  # refused, reset or timed out
        return 0, f"{type(exc).__name__}: {exc}", time.monotonic() - started


def wait_ready(base: str = GATEWAY) -> float | None:
    started = time.monotonic()
    while time.monotonic() - started < RECOVER_WITHIN_S:
        status, body, _ = call("GET", f"{base}/health/ready", timeout=10)
        if status == 200 and '"healthy":true' in body.replace(" ", ""):
            return time.monotonic() - started
        time.sleep(2)
    return None


class Results:
    def __init__(self) -> None:
        self.tests: list[dict] = []
        self.metrics: dict[str, float] = {}

    def check(self, name: str, ok: bool, message: str = "", severity: str = "high") -> bool:
        self.tests.append({"name": name, "status": "passed" if ok else "failed",
                           "message": "" if ok else message[:600], "severity": severity})
        print(("ok   " if ok else "FAIL ") + name + ("" if ok else f": {message[:300]}"), flush=True)
        return ok


def seed(who: users.SyntheticUser) -> str:
    marker = f"durable-{uuid.uuid4().hex[:10]}"
    status, body, _ = call("POST", f"{GATEWAY}/api/v3/knowledge/documents", who,
                           {"title": "Durability probe", "content": f"The durable code is {marker}."})
    if status != 200:
        raise RuntimeError(f"could not seed knowledge: {status} {body[:300]}")
    return marker


def finds(who: users.SyntheticUser, marker: str) -> tuple[bool, str]:
    status, body, _ = call("POST", f"{GATEWAY}/api/v3/knowledge/search", who, {"query": marker})
    return status == 200 and marker in body, f"{status} {body[:300]}"


def wait_found(who: users.SyntheticUser, marker: str, within_s: float = RECOVER_WITHIN_S) -> tuple[bool, str]:
    """``finds``, retried while the restarted service comes back. Readiness cannot be the signal:
    it stays healthy with Postgres or Redis stopped, so it answers before they have returned.
    Data that really was lost still fails once the time runs out."""
    deadline = time.monotonic() + within_s
    while True:
        found, detail = finds(who, marker)
        if found or time.monotonic() >= deadline:
            return found, detail
        time.sleep(2)


def drill(results: Results, service: str, who: users.SyntheticUser, marker: str, probe, *,
          gates_readiness: bool = True) -> None:
    """Stop ``service``, check the gateway's answers, restart it, check recovery.

    ``gates_readiness`` says what ``/health/ready`` must do while it is down. Qdrant is a gate: the
    gateway reports itself not ready. Postgres and Redis are deliberately not: a database or cache
    blip is transient and self-healing, and evicting the gateway from the load balancer would turn
    a partial degradation into a full outage (``services/schema_readiness.py`` says so in as many
    words, and ``wait_found`` above relies on it). For those the drill pins that decision -- the
    gateway answers and stays ready -- instead of expecting a 503 the design refuses to send."""
    identifier = container(service)
    print(f"--- stopping {service}", flush=True)
    docker("stop", "-t", "10", identifier)
    try:
        status, body, seconds = call("GET", f"{GATEWAY}/health/live", timeout=15)
        results.check(f"{service}-down: process stays alive", status == 200, f"{status} {body[:200]}")
        status, body, seconds = call("GET", f"{GATEWAY}/health/ready", timeout=ANSWER_WITHIN_S)
        unhealthy = status == 503 or '"healthy":false' in body.replace(" ", "")
        if gates_readiness:
            results.check(f"{service}-down: readiness reports it", unhealthy, f"{status} {body[:300]}")
        else:
            results.check(f"{service}-down: readiness answers and does not evict the gateway",
                          status == 200 and not unhealthy, f"{status} {body[:300]}")
        probe(results, who, marker)
    finally:
        docker("start", identifier)
    recovered = wait_ready()
    results.check(f"{service}-restart: gateway recovers without a restart", recovered is not None,
                  f"not ready after {RECOVER_WITHIN_S}s", severity="critical")
    if recovered is not None:
        started = time.monotonic()
        found, detail = wait_found(who, marker)
        results.metrics[f"{service}_recovery_s"] = round(recovered + time.monotonic() - started, 1)
        results.check(f"{service}-restart: data written before the outage survives", found, detail,
                      severity="critical")


def bounded_failure(service: str, method: str, path: str, body: dict):
    def probe(results: Results, who: users.SyntheticUser, marker: str) -> None:
        status, text, seconds = call(method, f"{GATEWAY}{path}", who, body)
        results.metrics[f"{service}_down_answer_s"] = round(seconds, 1)
        results.check(f"{service}-down: {path} answers instead of hanging",
                      status != 0 and seconds < ANSWER_WITHIN_S, f"{status} after {seconds:.0f}s {text[:200]}")
        leaked = any(token in text for token in ("Traceback", "postgresql://", "redis://", "/app/"))
        results.check(f"{service}-down: the error leaks no internals", not leaked, text[:400])

    return probe


def inference_unavailable(results: Results, who: users.SyntheticUser) -> None:
    status, body, seconds = call("POST", f"{NO_INFERENCE}/api/v3/chat", who, {"message": "hello"})
    results.check("inference-down: chat fails cleanly", status in (502, 503, 504) and seconds < ANSWER_WITHIN_S,
                  f"{status} after {seconds:.0f}s {body[:300]}")
    status, body, seconds = call("POST", f"{NO_INFERENCE}/api/v3/chat/stream", who, {"message": "hello"})
    ended_in_error = '"error"' in body and '"done"' not in body
    results.check("inference-down: the stream ends in an error frame, never a fake done",
                  status != 0 and (status >= 500 or ended_in_error), f"{status} {body[:300]}")
    status, body, _ = call("GET", f"{NO_INFERENCE}/health/live", timeout=15)
    results.check("inference-down: process stays alive", status == 200, f"{status} {body[:200]}")


def main(out: Path) -> int:
    results = Results()
    who = users.user("drill")
    if wait_ready() is None:
        results.check("stack is ready before the drills", False, "gateway never became ready")
    else:
        marker = seed(who)
        found, detail = finds(who, marker)
        if results.check("seeded knowledge is searchable before the drills", found, detail):
            drill(results, "redis", who, marker,
                  bounded_failure("redis", "POST", "/api/v3/chat", {"message": "hi"}), gates_readiness=False)
            drill(results, "qdrant", who, marker,
                  bounded_failure("qdrant", "POST", "/api/v3/knowledge/search", {"query": marker}))
            drill(results, "postgres", who, marker,
                  bounded_failure("postgres", "POST", "/api/v3/knowledge/documents",
                                  {"title": "during outage", "content": "x"}), gates_readiness=False)
        worker = container("worker")
        print("--- stopping worker", flush=True)
        docker("stop", "-t", "20", worker)
        try:
            status, body, _ = call("POST", f"{GATEWAY}/api/v3/chat", who, {"message": "worker is down"})
            results.check("worker-down: interactive chat is unaffected", status == 200, f"{status} {body[:200]}")
        finally:
            docker("start", worker)
        print("--- restarting gateway", flush=True)
        docker("restart", "-t", "30", container("gateway"))
        recovered = wait_ready()
        results.check("gateway-restart: becomes ready again", recovered is not None, "did not recover",
                      severity="critical")
        if recovered is not None:
            found, detail = finds(who, marker)
            results.check("gateway-restart: persisted data is still served", found, detail, severity="critical")
        inference_unavailable(results, who)
    out.mkdir(parents=True, exist_ok=True)
    (out / "result.json").write_text(json.dumps({"tests": results.tests, "metrics": results.metrics}, indent=2),
                                     encoding="utf-8")
    return 0 if all(t["status"] == "passed" for t in results.tests) else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
