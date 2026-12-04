"""Synthetic users for the disposable stack.

Mints the same HS256 access token ``services/jwt_auth.create_access_token`` mints, with the
standard library so host-side suites (resilience, load, browser) need nothing installed. It only
works against a stack that was given the same throwaway secret: the stack's issuer and audience
(``aura-qa``) match no real deployment.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from dataclasses import dataclass

ISSUER = "aura-qa"
AUDIENCE = "aura-qa-api"


@dataclass(frozen=True)
class SyntheticUser:
    uid: str
    email: str
    role: str
    token: str

    @property
    def headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def mint(claims: dict, secret: str) -> str:
    head = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps(claims, separators=(",", ":")).encode())
    signature = hmac.new(secret.encode(), f"{head}.{body}".encode(), hashlib.sha256).digest()
    return f"{head}.{body}.{_b64(signature)}"


def claims_for(uid: str, role: str = "User", ttl_s: int = 900, **extra) -> dict:
    now = int(time.time())
    return {"sub": uid, "email": f"{uid}@example.com", "name": uid, "role": role,
            "email_verified": True, "iat": now, "exp": now + ttl_s,
            "iss": ISSUER, "aud": AUDIENCE, **extra}


def user(prefix: str = "qa", role: str = "User", secret: str | None = None, ttl_s: int = 900) -> SyntheticUser:
    """A fresh user per call, so tests never share state by accident."""
    uid = f"{prefix}-{secrets.token_hex(6)}"
    key = secret or os.environ["AURA_QA_JWT_SECRET"]
    claims = claims_for(uid, role, ttl_s)
    return SyntheticUser(uid, claims["email"], role, mint(claims, key))
