"""Shared user lookup/creation, used by every v2 router that needs the
internal Postgres user row for the caller's verified auth subject (see
infrastructure/db/models.py's User.auth_subject doc comment). Factored out
of api/v2/sync.py so api/v2/insights.py doesn't duplicate it.
"""
import logging
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .models import User

logger = logging.getLogger("aura_backend.user_repo")

#: The stand-in email of a row created before any token with an email was seen
#: (``aura_core/adapters/postgres_app_users.ensure_user_id``, and below when a token has none).
PLACEHOLDER_EMAIL_SUFFIX = "@unknown.local"


def is_placeholder_email(email: str | None) -> bool:
    return bool(email) and email.lower().endswith(PLACEHOLDER_EMAIL_SUFFIX)


class AccountDeletedError(RuntimeError):
    """The subject belongs to an archived (deleted) account. It is never silently recreated: that would
    resurrect it, and a fresh account needs a new owner key under a policy decision still open
    (docs/architecture/unified-schema/decision-register.md, D-ID-1). Mapped to HTTP 403 by the service."""


async def get_or_create_user(db: AsyncSession, user_info: dict) -> User:
    """The caller's row, created on first sight.

    Never writes ``role``. That column is the Access page's: a sign-in used to copy the token's
    resolved role into it (mostly an env-list role) and only ever upward, so the column ended up
    holding roles nobody assigned and kept them after the source was removed. Role resolution
    now reads the column when an operator assigned it (``role_assigned_at``), which only works if
    sign-in stops writing it.

    A placeholder email is replaced by the token's own when that one is verified (see
    ``_replace_placeholder_email``). Any other email on an existing row is left alone.
    """
    subject = user_info["uid"]
    user = await _find_by_subject(db, subject)
    if user is not None and getattr(user, "status", "active") == "deleted":
        raise AccountDeletedError("this account was deleted")
    if user is None:
        placeholder = f"{subject}{PLACEHOLDER_EMAIL_SUFFIX}"
        email = user_info.get("email") or placeholder
        if await _warn_if_email_held_elsewhere(db, subject, user_info):
            # Never linked, and never a 500 (F-01): the session gets its own row under a
            # placeholder, as ``_replace_placeholder_email`` already keeps one when the verified
            # address belongs to someone else. An operator resolves the split.
            email = placeholder
        try:
            user = await _insert(db, subject, email, user_info)
        except IntegrityError:
            # Lost a race between the lookups above and the insert: a concurrent request created
            # this subject's row (use it), or another account took the address (placeholder).
            user = await _find_by_subject(db, subject)
            if user is None:
                if email == placeholder:
                    raise
                logger.warning("email taken during sign-in; new row for subject %s kept a placeholder", subject)
                user = await _insert(db, subject, placeholder, user_info)
    elif is_placeholder_email(user.email):
        await _replace_placeholder_email(db, user, user_info)
    return user


async def _find_by_subject(db: AsyncSession, subject: str) -> User | None:
    result = await db.execute(select(User).where(User.auth_subject == subject))
    return result.scalar_one_or_none()


async def _insert(db: AsyncSession, subject: str, email: str, user_info: dict) -> User:
    """Insert inside a savepoint, so a unique violation undoes only this insert and leaves the
    caller's transaction usable for the retry (Postgres aborts the whole transaction otherwise)."""
    user = User(
        auth_subject=subject,
        email=email,
        display_name=user_info.get("name") or "",
        photo_url=user_info.get("picture"),
        role="User",
    )
    async with db.begin_nested():
        db.add(user)
        await db.flush()
    return user


async def _warn_if_email_held_elsewhere(db: AsyncSession, subject: str, user_info: dict) -> bool:
    """Log, never act: a *new* subject is signing in with an address another account already holds.

    That is the signature of a returning customer who reached AURA under a different subject than
    the one their data is stored under (for instance a Firebase uid that is not their old Google
    ``sub``; see ``docs/deployment/customer-sign-in.md`` step 5). The sign-in does **not** link to
    the other account: that would hand its data to whoever presents the address, and a token's
    email is only as good as ``email_verified``. Returns whether the address is held (matched
    case-insensitively), so the caller creates this subject's row under a placeholder instead of
    colliding with ``users.email``'s unique constraint -- which used to surface as a 500 on every
    legacy route (F-01). Surfacing it here is what lets an operator notice the split. Logs
    subjects only, never the address. Never raises.
    """
    email = (user_info.get("email") or "").strip()
    if not email or is_placeholder_email(email):
        return False
    try:
        held = await db.execute(select(User).where(func.lower(User.email) == email.lower()))
        other = held.scalar_one_or_none()
    except Exception:  # noqa: BLE001 - a diagnostic must not break sign-in
        return False
    if other is None or other.auth_subject == subject:
        return False
    logger.warning(
        "new subject %s signed in with an email already held by subject %s "
        "(email_verified=%s, provider=%s); NOT linked. Run scripts/audit_user_continuity.py.",
        subject, other.auth_subject, user_info.get("email_verified") is True,
        user_info.get("sign_in_provider"),
    )
    return True


async def _replace_placeholder_email(db: AsyncSession, user: User, user_info: dict) -> None:
    """Give a ``…@unknown.local`` row the person's real address.

    The Access page finds people by exact email, so a row left on its placeholder can never be
    given a role, however many times its owner signs in with a real address afterwards.

    Only a verified email counts: an unverified one is whatever the person typed. Only another
    placeholder is replaced, never a real address. And never an address another account holds --
    the column is unique, and taking one over would be a takeover, so that sign-in keeps its
    placeholder and is left for an operator to resolve.
    """
    email = (user_info.get("email") or "").strip()
    if not email or is_placeholder_email(email) or user_info.get("email_verified") is not True:
        return
    taken = await db.execute(
        select(User).where(func.lower(User.email) == email.lower(), User.id != user.id)
    )
    if taken.scalar_one_or_none() is not None:
        logger.warning("kept a placeholder email: the verified address belongs to another account")
        return
    user.email = email
    await db.flush()


class RoleLookupUnavailable(RuntimeError):
    """The Access-page assignment could not be read -- the database failed -- as opposed to "no
    role assigned". Raised only inside ``role_lookup_must_succeed``."""


_strict_role_lookup: ContextVar[bool] = ContextVar("aura_strict_role_lookup", default=False)


@contextmanager
def role_lookup_must_succeed() -> Iterator[None]:
    """Within this block ``assigned_role`` raises ``RoleLookupUnavailable`` on a database error
    instead of reading it as "none assigned".

    For a caller whose *refusal* depends on the assignment: a desktop refresh ends the session of
    anyone below the console role, and has already spent the refresh token, so an outage read as
    "no assignment" would demote an operator and sign them out (INT-104). Opt-in, so every other
    caller (``services.rbac.stamp_role`` at sign-in) keeps the lenient reading. A context
    variable rather than a parameter because the read sits behind ``stamp_role``."""
    token = _strict_role_lookup.set(True)
    try:
        yield
    finally:
        _strict_role_lookup.reset(token)


async def assigned_role(subject: str) -> str | None:
    """The role an operator assigned this subject on the Access page, or None.

    None also when Postgres is not configured or cannot be reached: an assignment that cannot be
    read is not granted, so an outage can only lower a role to what the env lists and roles.json
    give, never raise one. Inside ``role_lookup_must_succeed`` an unreachable database raises
    ``RoleLookupUnavailable`` instead.
    """
    from .base import get_session_factory, is_configured

    if not subject or not is_configured():
        return None
    try:
        async with get_session_factory()() as db:
            return await db.scalar(
                select(User.role).where(
                    User.auth_subject == subject, User.role_assigned_at.is_not(None)
                )
            )
    except Exception as exc:
        if _strict_role_lookup.get():
            logger.warning("could not read the assigned role", exc_info=True)
            raise RoleLookupUnavailable("the role assignment could not be read") from exc
        logger.exception("could not read the assigned role; resolving without it")
        return None
