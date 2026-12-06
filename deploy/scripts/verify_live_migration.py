#!/usr/bin/env python3
"""Check a live gateway's database schema against this repository and write the evidence (KAN-88).

    python3 deploy/scripts/verify_live_migration.py https://aureon-ai.tech \
        --expect-sha "$(git rev-parse HEAD)" --operator "<name>" > docs/reports/LIVE_MIGRATION_<date>.md

Reads two unauthenticated endpoints and compares them with the repository:

* ``/health/ready``  -> ``checks.schema`` (the stamped Alembic revision, compared by the gateway
  itself against the head packaged in its image), ``healthy``;
* ``/health/version`` -> ``git_sha``, ``deployment_id``, ``build_time``;
* the repository's own Alembic head, read from ``aura_backend/alembic/versions`` (the revision
  no other revision names as its parent).

Passes only when the stamped revision **equals** that head, the schema check is healthy, and --
if ``--expect-sha`` is given -- the serving build is that commit. A 503 from ``/health/ready`` is
still parsed (it is how a stale schema announces itself). It cannot prove anything about data
(row counts, a migration's backfill): the report ends with a block for that, to be completed by
hand. Stdlib only. Exit 0 verified, 1 not verified, 2 could not reach or parse the gateway.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

VERSIONS = Path(__file__).resolve().parents[2] / "aura_backend" / "alembic" / "versions"
_REV = re.compile(r"""^revision\s*(?::\s*[^=]+)?=\s*["']([^"']+)["']""", re.MULTILINE)
_DOWN = re.compile(r"""^down_revision\s*(?::\s*[^=]+)?=\s*(.+)$""", re.MULTILINE)


def repo_head(versions: Path = VERSIONS) -> str:
    revisions: set[str] = set()
    parents: set[str] = set()
    for path in versions.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        rev = _REV.search(text)
        if not rev:
            continue
        revisions.add(rev.group(1))
        down = _DOWN.search(text)
        if down:
            parents.update(re.findall(r"""["']([^"']+)["']""", down.group(1)))
    heads = revisions - parents
    if len(heads) != 1:
        raise ValueError(f"expected exactly one Alembic head, found {sorted(heads)}")
    return heads.pop()


def fetch(url: str, timeout: float = 20.0) -> tuple[int, dict]:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "aura-verify/1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - operator-supplied https URL
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # a 503 body is the evidence
        return exc.code, json.loads(exc.read().decode("utf-8") or "{}")


def evaluate(ready: tuple[int, dict], version: tuple[int, dict], head: str, expect_sha: str | None) -> dict:
    ready_status, ready_body = ready
    _, version_body = version
    schema = (ready_body.get("checks") or {}).get("schema") or ready_body.get("schema") or {}
    stamped = schema.get("revision")
    checks = {
        "schema check present": bool(schema),
        "schema check healthy": bool(schema.get("healthy")),
        f"stamped revision equals repository head ({head})": stamped == head,
    }
    if expect_sha:
        serving = str(version_body.get("git_sha") or "")
        checks[f"serving build is {expect_sha[:12]}"] = bool(serving) and (
            serving.startswith(expect_sha) or expect_sha.startswith(serving))
    return {
        "ok": all(checks.values()),
        "checks": checks,
        "stamped": stamped,
        "head": head,
        "ready_status": ready_status,
        "healthy": ready_body.get("healthy"),
        "schema": schema,
        "version": {k: version_body.get(k) for k in ("git_sha", "git_ref", "deployment_id", "build_time", "app_version")},
    }


def render(result: dict, *, base_url: str, operator: str, when: str) -> str:
    lines = [
        "# Live migration verification", "",
        f"- Gateway: {base_url}", f"- Checked: {when}", f"- Operator: {operator or '(fill in)'}",
        f"- Result: **{'VERIFIED' if result['ok'] else 'NOT VERIFIED'}**", "",
        "| Check | Pass |", "|---|---|",
    ]
    lines += [f"| {name} | {'yes' if ok else '**NO**'} |" for name, ok in result["checks"].items()]
    lines += [
        "", "## Observed", "",
        f"- `/health/ready`: HTTP {result['ready_status']}, `healthy: {result['healthy']}`",
        f"- Stamped revision: `{result['stamped']}`; repository head: `{result['head']}`",
        f"- Schema check payload: `{json.dumps(result['schema'], sort_keys=True)}`",
        f"- Build: `{json.dumps(result['version'], sort_keys=True)}`", "",
        "## What this does not prove (complete by hand)", "",
        "| Item | Value |", "|---|---|",
        "| Pre-deploy log shows `revision before/after` and `=== MIGRATION OK ===` (Railway deployment id) | |",
        "| Row counts of any table a backfill touched, before / after | |",
        "| An authenticated request that reads a column added by the newest migration | |",
        "| Backup taken before the migration (set name) | |", "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("base_url")
    parser.add_argument("--expect-sha", default=None)
    parser.add_argument("--operator", default="")
    args = parser.parse_args(argv)
    base = args.base_url.rstrip("/")
    try:
        head = repo_head()
        result = evaluate(fetch(f"{base}/health/ready"), fetch(f"{base}/health/version"), head, args.expect_sha)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(render(result, base_url=base, operator=args.operator, when=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
