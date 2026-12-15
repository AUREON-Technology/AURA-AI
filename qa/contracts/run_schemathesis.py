"""Property-based API testing of the gateway's real OpenAPI document with Schemathesis.

    python run_schemathesis.py <critical|conformance> <role> <output-dir>

``critical`` asks only what must never happen (a 5xx, authentication ignored); ``conformance``
runs every check and is advisory. Positive, negative, boundary and stateful phases all run.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura_assurance import users  # noqa: E402
from aura_assurance.targets import check_target  # noqa: E402

CHECKS = {"critical": "unexpected_server_error,ignored_auth", "conformance": "all"}


def main(mode: str, role: str, out: Path) -> None:
    base = check_target(os.environ["AURA_QA_GATEWAY_URL"])
    who = users.user("fuzz", role=role, ttl_s=7200)
    arguments = [
        "st", "run", f"{base}/openapi.json",
        "--header", f"Authorization: Bearer {who.token}",
        "--checks", CHECKS[mode],
        "--max-examples", os.environ.get("AURA_QA_FUZZ_EXAMPLES", "20"),
        "--request-timeout", "60",
        "--max-response-time", "60",
        "--seed", os.environ.get("AURA_QA_FUZZ_SEED", "20261203"),
        "--report", "junit", "--report-junit-path", str(out / "junit.xml"),
        # Excluded, and why. admin/: can disable the stack under test. auth/ and account/: end the
        # fuzzing user (account deletion once left 156 of 166 operations answering 401, which looked
        # like a run and tested almost nothing). The billing webhooks answer 503 "not configured" on
        # this stack by design. The GitHub callback is a browser page, not an API; it has dummy
        # OAuth settings on gateway-open so that ZAP exercises its validation.
        "--exclude-path-regex", os.environ.get(
            "AURA_QA_FUZZ_EXCLUDE",
            r"^/api/v3/(admin|auth|account)(/|$)|^/api/v3/billing/[^/]+/notify|^/api/v3/integrations/github/callback"),
    ]
    os.environ["SCHEMATHESIS_HOOKS"] = "schemathesis_hooks"  # defines unexpected_server_error
    os.environ["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(Path(__file__).resolve().parent), os.environ.get("PYTHONPATH", "")) if p)
    os.execvp("st", arguments)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], Path(sys.argv[3]))
