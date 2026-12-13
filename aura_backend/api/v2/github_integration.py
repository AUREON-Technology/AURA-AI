"""Per-user GitHub OAuth connect flow for the engineer agent.

Distinct from the deployment-wide admin PAT (`aura_core/config/settings.py`'s `GitHubSettings`,
configured once by an operator via `AURA_GITHUB_TOKEN`): this lets each logged-in user connect
their *own* GitHub account, so the engineer agent's GitHub tools act on exactly the repositories
that user granted the GitHub App during installation, not a deployment-wide token.

Routed like `api/v2/auth.py` and `api/v2/sync.py`: file lives under `api/v2/` but the URL prefix
is `/api/v3/...` (the v3-only-surface fitness test enforces this), and it talks to the legacy
Postgres schema directly via SQLAlchemy rather than going through `aura_core`'s ports -- the same
"permanent platform adapter mounted outside aura_core" exception those routers document.

Three of the five routes need the caller's identity from the existing backend JWT
(`services.jwt_auth.verify_access_token`), same as any other v2 endpoint. `/callback` and its
`/callback/confirm` are the exception: GitHub redirects a plain browser here with no
Authorization header at all, so the acting user has to come back out of the `state` value
`/connect` handed out (`services/github_oauth_state.py`), not a bearer token -- which is also why
the callback asks that browser to confirm the account before linking anything (F-08).
"""
import html
import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from aura_core.adapters.github_oauth import (
    GitHubOAuthError,
    exchange_code,
    fetch_authenticated_user,
    revoke_token,
)
from aura_core.config.settings import GitHubSettings
from infrastructure.db import github_identity_repo
from infrastructure.db.base import get_db
from infrastructure.db.models import User
from services.github_oauth_state import (
    clear_spent,
    consume_state,
    is_spent,
    mark_spent,
    peek_state,
    shared_store_available,
    store_state,
)
from services.jwt_auth import verify_access_token

logger = logging.getLogger("aura.github_integration")

router = APIRouter(prefix="/api/v3/integrations/github", tags=["integrations"])


def _settings() -> GitHubSettings:
    return GitHubSettings.from_env()


def _require_configured(settings: GitHubSettings) -> None:
    if not (settings.oauth_enabled and settings.oauth_client_id and settings.oauth_callback_url):
        raise HTTPException(
            status_code=503,
            detail=(
                "GitHub OAuth is not configured on this deployment "
                "(AURA_GITHUB_OAUTH_ENABLED / _CLIENT_ID / _CALLBACK_URL)."
            ),
        )


async def _get_user(db: AsyncSession, auth_subject: str) -> User:
    result = await db.execute(select(User).where(User.auth_subject == auth_subject))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(
            status_code=404,
            detail="No user record for this session -- sign in again before connecting GitHub.",
        )
    return user


@router.get("/connect")
async def connect(request: Request, user_info: dict = Depends(verify_access_token)):
    """Returns the GitHub authorization URL for the client to open itself, in a system browser
    or custom tab -- deliberately *not* a 302. A plain HTTP redirect only carries the caller's
    identity along when a browser session cookie does the authenticating; here the caller
    authenticates with a bearer JWT on this one authenticated call, and nothing forwards that
    header through a client-followed redirect. The client is expected to fetch this as JSON,
    then hand ``authorize_url`` to its own browser-launching code.
    """
    settings = _settings()
    _require_configured(settings)
    # Audit E5 (2026-11-30): GitHub is connected for the Engineer, which uses it; an account
    # without the Engineer stored a token it could never use.
    from api.v2.auth import require_engineer

    await require_engineer(request, user_info)

    if not shared_store_available():
        # More than one gateway worker and no Redis: /callback would usually land on a worker
        # that never saw this state and fail with "expired". Refuse now, with the reason.
        raise HTTPException(
            status_code=503,
            detail=(
                "GitHub connect needs the shared state store; Redis is not available "
                "(set AURA_REDIS_URL, or run a single worker)."
            ),
        )

    state = secrets.token_urlsafe(32)
    store_state(state, user_info["uid"])

    query = urlencode(
        {
            "client_id": settings.oauth_client_id,
            "redirect_uri": settings.oauth_callback_url,
            "state": state,
        }
    )
    return {"authorize_url": f"https://github.com/login/oauth/authorize?{query}"}


#: The pages below are the one HTML this API serves to a browser. They load nothing, run no script,
#: carry one inline ``style`` attribute and post one form to this same origin, so the policy allows
#: exactly that. ``SecurityHeadersMiddleware`` never overwrites a header a route set.
PAGE_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
    "frame-ancestors 'none'; base-uri 'none'"
)


def _page(title: str, body: str, *, status_code: int = 200) -> HTMLResponse:
    # no-store: the confirmation page carries the OAuth code in its form.
    return HTMLResponse(
        "<html><head><meta charset=\"utf-8\"><title>AURA</title></head>"
        "<body style=\"font-family: sans-serif; text-align: center; padding-top: 4rem;\">"
        f"<h2>{html.escape(title)}</h2>{body}</body></html>",
        status_code=status_code,
        headers={
            "Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": PAGE_CSP,
        },
    )


_CLOSE = "<p>You can close this window and return to AURA.</p>"
_RESTART = "<p>Close this window, return to AURA and start the connection again.</p>"


def _failure(title: str, reason: str, status_code: int, *, restart: bool = True) -> HTMLResponse:
    """A browser-facing failure: HTML, never the JSON ``{"detail": ...}`` an API client gets.
    ``reason`` is fixed text written here; nothing from the request or from GitHub is echoed."""
    return _page(
        title, f"<p>{html.escape(reason)}</p>{_RESTART if restart else _CLOSE}", status_code=status_code
    )


def _not_configured_page() -> HTMLResponse:
    return _failure(
        "GitHub connect is not available",
        "GitHub connection is not set up on this AURA deployment.",
        503, restart=False,
    )


def _is_configured(settings: GitHubSettings) -> bool:
    return bool(settings.oauth_enabled and settings.oauth_client_id and settings.oauth_callback_url)


_EXPIRED = ("This link expired", "This connection link has expired or was already used.")


@router.get("/callback", response_class=HTMLResponse)
async def callback(
    code: str | None = Query(None),
    state: str | None = Query(None),
    error: str | None = Query(None),
    error_description: str | None = Query(None),  # accepted, deliberately never echoed
    db: AsyncSession = Depends(get_db),
):
    """GitHub redirects here after the user approves -- or cancels -- the authorization request.

    It does not link anything (F-08). The flow is started by whoever holds a JWT, but finished by
    whichever browser opens GitHub's redirect, and those need not be the same person: anyone
    could call ``/connect`` with their own session, send the ``authorize_url`` to someone already
    signed in to GitHub (GitHub skips its consent screen for an app the user already authorized),
    and the callback would attach the victim's GitHub token to the attacker's AURA account -- the
    attacker's engineer agent then acting on the victim's repositories. So the callback shows
    which AURA account the GitHub account would be connected to, and only an explicit
    confirmation from this browser (``/callback/confirm``) spends the ``state`` and the code.

    Every outcome is an HTML page, because a person's browser is looking at it: a cancel on
    GitHub's page (``?error=access_denied&state=...``, no ``code`` -- assumed from GitHub's
    behaviour, the public docs do not spell out the web-flow parameters), a missing parameter, an
    expired state, an unknown user and an unconfigured deployment each get a short explanation
    and the right status code. A denial also spends the pending ``state`` so it cannot be
    replayed.
    """
    settings = _settings()
    if not _is_configured(settings):
        return _not_configured_page()

    if error:
        if state:
            consume_state(state)
        logger.info("GitHub authorization was not completed: %s", error[:40])
        if error == "access_denied":
            return _failure("Connection cancelled", "You cancelled the connection, so nothing was connected.", 400)
        return _failure("GitHub did not complete the connection", "GitHub did not authorize the connection.", 400)

    if not code or not state:
        return _failure("This link is incomplete", "The connection link is missing information.", 400)

    auth_subject = peek_state(state)
    if auth_subject is None:
        return _failure(*_EXPIRED, 400)
    try:
        user = await _get_user(db, auth_subject)
    except HTTPException:
        return _failure("Sign in again", "AURA could not find your account. Sign in to the app and try again.", 404)

    return _page(
        "Connect GitHub to AURA?",
        "<p>Your GitHub account will be connected to this AURA account:</p>"
        f"<p><strong>{html.escape(user.email)}</strong></p>"
        "<p>AURA's engineer agent will then act on your repositories for whoever signs in as "
        "that account. If it is not yours, or you did not just ask to connect GitHub, close this "
        "window.</p>"
        "<form method=\"post\" action=\"/api/v3/integrations/github/callback/confirm\">"
        f"<input type=\"hidden\" name=\"state\" value=\"{html.escape(state)}\">"
        f"<input type=\"hidden\" name=\"code\" value=\"{html.escape(code)}\">"
        "<button type=\"submit\">Connect</button></form>",
    )


@router.post("/callback/confirm", response_class=HTMLResponse)
async def confirm_callback(
    code: str | None = Form(None),
    state: str | None = Form(None),
    db: AsyncSession = Depends(get_db),
):
    """The confirmation the callback page posts. Spends the single-use ``state`` and the code.

    A second POST of the same form (double click, browser retry) finds the state already spent;
    if that state was spent in the last two minutes it gets a friendly "already submitted" page
    instead of an error. That marker never allows a second exchange or a second link: the
    exchange still requires ``consume_state`` to succeed.
    """
    settings = _settings()
    if not _is_configured(settings):
        return _not_configured_page()
    if not code or not state:
        return _failure("This link is incomplete", "The connection request is missing information.", 400)

    auth_subject = consume_state(state)
    if auth_subject is None:
        if is_spent(state):
            return _page("Already submitted", "<p>This connection was already submitted.</p>" + _CLOSE)
        return _failure(*_EXPIRED, 400)
    mark_spent(state)

    try:
        user = await _get_user(db, auth_subject)
    except HTTPException:
        clear_spent(state)
        return _failure("Sign in again", "AURA could not find your account. Sign in to the app and try again.", 404)

    token = None
    try:
        token = await exchange_code(
            client_id=settings.oauth_client_id,
            client_secret=settings.oauth_client_secret,
            code=code,
            redirect_uri=settings.oauth_callback_url,
        )
        github_user = await fetch_authenticated_user(token.access_token)
    except GitHubOAuthError as exc:
        logger.warning("GitHub OAuth exchange failed: %s", exc)
        clear_spent(state)
        if token is not None:
            await _revoke(settings, token.access_token)
        return _failure("GitHub did not accept the request", "GitHub did not accept the connection request.", 502)

    existing = await github_identity_repo.get_by_github_user_id(db, github_user["id"])
    if existing is not None and existing.user_id != user.id:
        # One GitHub account belongs to one AURA account. Without this, the page above is the
        # only thing standing between an attacker's link and a victim who clicks through it.
        # The token just obtained is not stored anywhere, so end it at GitHub too.
        clear_spent(state)
        await _revoke(settings, token.access_token)
        return _page(
            "This GitHub account is already connected",
            "<p>It is connected to a different AURA account. Disconnect it there first.</p>",
            status_code=409,
        )

    now = datetime.now(timezone.utc)
    await github_identity_repo.upsert(
        db,
        user,
        github_user_id=github_user["id"],
        github_login=github_user.get("login", ""),
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        token_expires_at=(now + timedelta(seconds=token.expires_in)) if token.expires_in else None,
        refresh_token_expires_at=(
            now + timedelta(seconds=token.refresh_token_expires_in)
            if token.refresh_token_expires_in else None
        ),
        installation_id=None,
        scopes=token.scope,
    )
    await db.commit()

    login = github_user.get("login") or "your GitHub account"
    return _page(
        f"Connected to GitHub as {login}",
        "<p>You can close this window and return to AURA. The app shows the connection when you come back.</p>",
    )


async def _revoke(settings: GitHubSettings, access_token: str) -> bool:
    return await revoke_token(
        client_id=settings.oauth_client_id,
        client_secret=settings.oauth_client_secret,
        access_token=access_token,
    )


@router.get("/status")
async def status(
    user_info: dict = Depends(verify_access_token),
    db: AsyncSession = Depends(get_db),
):
    """The caller's connection. Existing keys are unchanged; additive since the 2026-12 audit:

    * ``usable`` (bool) -- whether the engineer's GitHub tools can act on the connection right
      now. ``connected`` only says a row exists.
    * ``reason`` (str) -- ``"ok"``; ``"token_expired"`` (access token expired, no refresh token
      stored); ``"refresh_expired"`` (both expired). An expired access token with a live refresh
      token is ``usable`` (refreshed on next use). A refresh GitHub rejects is not detectable
      from stored data, so ``"refresh_failed"`` is never emitted here.
    * ``refresh_token_expires_at`` (ISO 8601 | null).

    Not connected: ``{"connected": false}`` as before.
    """
    user = await _get_user(db, user_info["uid"])
    identity = await github_identity_repo.get_by_user(db, user)
    if identity is None:
        return {"connected": False}
    return github_identity_repo.to_status_dict(identity)


@router.post("/disconnect")
async def disconnect(
    user_info: dict = Depends(verify_access_token),
    db: AsyncSession = Depends(get_db),
):
    """Deletes the stored connection, after a best-effort revoke of the access token at GitHub.

    ``revoked`` is additive and says whether GitHub confirmed the revoke; a failed or skipped
    revoke never blocks the local delete. Note GitHub's endpoint ends that access token only --
    the user's authorization of the App itself stays until they remove it in GitHub settings.
    """
    user = await _get_user(db, user_info["uid"])
    revoked = False
    identity = await github_identity_repo.get_by_user(db, user)
    if identity is not None:
        token = github_identity_repo.access_token_of(identity)
        if token:
            revoked = await _revoke(_settings(), token)
    removed = await github_identity_repo.delete(db, user)
    await db.commit()
    return {"disconnected": removed, "revoked": revoked}
