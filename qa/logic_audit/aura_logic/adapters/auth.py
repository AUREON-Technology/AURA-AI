"""Credentials for the local stack. Reuses the repo's own synthetic-user minter (qa/aura_assurance)."""
from __future__ import annotations

import os
import sys
from pathlib import Path

_QA = Path(__file__).resolve().parents[3]
if str(_QA) not in sys.path:
    sys.path.insert(0, str(_QA))

from aura_assurance import users  # noqa: E402
from aura_assurance.targets import UnsafeTarget, check_target  # noqa: E402

__all__ = ["UnsafeTarget", "check_target", "headers_for", "new_user"]


def new_user(prefix: str = "logic"):
    """A fresh synthetic user (own sessions, own memory). Needs ``AURA_QA_JWT_SECRET`` matching the stack."""
    return users.user(prefix, ttl_s=4 * 3600)


def headers_for(user_id_prefix: str, token: str | None = None) -> dict[str, str]:
    tok = token or os.environ.get("AURA_LOGIC_TOKEN")
    if tok:
        return {"Authorization": f"Bearer {tok}"}
    return new_user(user_id_prefix).headers
