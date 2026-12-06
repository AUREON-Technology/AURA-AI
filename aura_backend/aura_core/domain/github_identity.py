"""A user's connected GitHub identity (per-user OAuth connect flow).

Distinct from the deployment-wide admin token in ``config/settings.py``'s ``GitHubSettings``:
that is one shared PAT for the whole deployment, configured by an operator. This is one row per
AURA user who has authorized AURA's GitHub App, holding the token that lets the engineer agent
act on GitHub *as that user*, against exactly the repositories they granted during installation
-- not a deployment-wide allowlist.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

__all__ = ["GitHubIdentity", "token_usability"]


@dataclass(frozen=True, slots=True)
class GitHubIdentity:
    github_user_id: int
    github_login: str
    #: Plaintext in memory -- callers of :class:`~aura_core.ports.storage.GitHubIdentityPort`
    #: never see ciphertext. Encryption at rest is the storing adapter's concern
    #: (``adapters/postgres_github_identity.py``), the same split ``GoalSnapshot`` draws around
    #: client-side ``*_enc`` columns, just for the opposite direction: this secret both goes in
    #: and comes out in the clear, only its resting state is encrypted.
    access_token: str
    refresh_token: str | None
    token_expires_at: datetime | None
    refresh_token_expires_at: datetime | None
    installation_id: int | None
    scopes: str
    connected_at: datetime
    updated_at: datetime


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def token_usability(
    *,
    token_expires_at: datetime | None,
    has_refresh_token: bool,
    refresh_token_expires_at: datetime | None,
    now: datetime,
) -> tuple[bool, str]:
    """Whether a stored connection can still produce a working GitHub client, and why not.

    Stateless, from the stored timestamps only, and the single rule both ``GET /status`` and the
    per-user client resolver (``Container._build_github_client_resolver``) apply:

    * ``ok`` -- the access token has not expired, or it has and a refresh token that has not
      expired can replace it (the resolver refreshes lazily, on next use);
    * ``token_expired`` -- the access token expired and no refresh token was ever stored;
    * ``refresh_expired`` -- the access token expired and so did the refresh token.

    A refresh that GitHub *rejects* (revoked grant, token already used elsewhere) cannot be told
    from the timestamps; that case is not computed here.
    """
    now = _aware(now)
    expires = _aware(token_expires_at)
    if expires is None or expires > now:
        return True, "ok"
    if not has_refresh_token:
        return False, "token_expired"
    refresh_expires = _aware(refresh_token_expires_at)
    if refresh_expires is not None and refresh_expires <= now:
        return False, "refresh_expired"
    return True, "ok"
