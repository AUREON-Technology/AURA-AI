"""Read/write helpers for the ``github_identities`` table, used by the OAuth connect flow
(``api/v2/github_integration.py``). Encryption of the stored tokens is handled here, at the
write boundary, using the same key ``aura_core``'s Postgres port decrypts with -- both read and
write the same row, so both must agree on how it is encrypted.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aura_core.adapters.secrets_crypto import decrypt_secret, encrypt_secret
from aura_core.domain.github_identity import token_usability

from .models import GitHubIdentity, User


async def get_by_user(db: AsyncSession, user: User) -> GitHubIdentity | None:
    result = await db.execute(
        select(GitHubIdentity).where(GitHubIdentity.user_id == user.id)
    )
    return result.scalar_one_or_none()


async def get_by_github_user_id(db: AsyncSession, github_user_id: int) -> GitHubIdentity | None:
    result = await db.execute(
        select(GitHubIdentity).where(GitHubIdentity.github_user_id == github_user_id)
    )
    return result.scalars().first()


async def upsert(
    db: AsyncSession,
    user: User,
    *,
    github_user_id: int,
    github_login: str,
    access_token: str,
    refresh_token: str | None,
    token_expires_at: datetime | None,
    refresh_token_expires_at: datetime | None,
    installation_id: int | None,
    scopes: str,
) -> GitHubIdentity:
    identity = await get_by_user(db, user)
    if identity is None:
        identity = GitHubIdentity(user_id=user.id)
        db.add(identity)
    identity.github_user_id = github_user_id
    identity.github_login = github_login
    identity.access_token_enc = encrypt_secret(access_token)
    identity.refresh_token_enc = encrypt_secret(refresh_token) if refresh_token else None
    identity.token_expires_at = token_expires_at
    identity.refresh_token_expires_at = refresh_token_expires_at
    identity.installation_id = installation_id
    identity.scopes = scopes
    await db.flush()
    return identity


async def delete(db: AsyncSession, user: User) -> bool:
    identity = await get_by_user(db, user)
    if identity is None:
        return False
    await db.delete(identity)
    await db.flush()
    return True


def access_token_of(identity: GitHubIdentity) -> str | None:
    """The plaintext access token, for the one caller that must hand it back to GitHub
    (revocation on disconnect). ``None`` if it cannot be decrypted -- never raises."""
    try:
        return decrypt_secret(identity.access_token_enc)
    except Exception:  # noqa: BLE001 -- a key change must not block a disconnect
        return None


def to_status_dict(identity: GitHubIdentity, *, now: datetime | None = None) -> dict:
    """Public shape for ``GET /status`` -- never the tokens themselves.

    ``usable``/``reason`` say whether the tools can act on the connection right now
    (:func:`aura_core.domain.github_identity.token_usability`); ``connected`` only says a row
    exists.
    """
    usable, reason = token_usability(
        token_expires_at=identity.token_expires_at,
        has_refresh_token=bool(identity.refresh_token_enc),
        refresh_token_expires_at=identity.refresh_token_expires_at,
        now=now or datetime.now(timezone.utc),
    )
    return {
        "connected": True,
        "github_login": identity.github_login,
        "github_user_id": identity.github_user_id,
        "scopes": identity.scopes,
        "connected_at": identity.created_at.isoformat(),
        "token_expires_at": (
            identity.token_expires_at.isoformat() if identity.token_expires_at else None
        ),
        "refresh_token_expires_at": (
            identity.refresh_token_expires_at.isoformat()
            if identity.refresh_token_expires_at else None
        ),
        "usable": usable,
        "reason": reason,
    }


__all__ = ["get_by_user", "upsert", "delete", "to_status_dict", "access_token_of"]
