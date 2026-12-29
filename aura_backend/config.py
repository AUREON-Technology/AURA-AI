import os

from pydantic import AliasChoices, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings

from aura_core.config.settings import Environment
from aura_core.domain.errors import ConfigurationError


def native_ollama_base_url(configured_host: str = "") -> str:
    """Native Ollama API origin (no OpenAI ``/v1`` suffix).

    Production compose already sets ``AURA_PROVIDER_LOCAL_BASE_URL`` to the
    OpenAI-compatible endpoint on the compose service (``http://ollama:11434/v1``).
    The legacy client and ``/api/tags`` health probe talk to the native API, so
    that URL is reused with ``/v1`` stripped rather than falling back to
    localhost — which is unreachable from a Docker service.
    """
    provider = os.environ.get("AURA_PROVIDER_LOCAL_BASE_URL", "").strip()
    if provider:
        host = provider.rstrip("/")
        if host.endswith("/v1"):
            host = host[:-3].rstrip("/")
        return host
    host = (configured_host or "").strip() or "http://localhost:11434"
    return host.rstrip("/")


LOCAL_ALLOWED_ORIGINS = (
    "http://localhost,http://127.0.0.1,"
    "http://localhost:8080,http://127.0.0.1:8080,"
    "http://localhost:3000,http://127.0.0.1:3000"
)


def default_allowed_origins() -> str:
    """Local Flutter-web origins for a local environment; nothing for a production-like one, where
    the operator names the real origin(s) in ALLOWED_ORIGINS (audit FSA-010)."""
    return "" if environment_is_production_like() else LOCAL_ALLOWED_ORIGINS


def environment_is_production_like() -> bool:
    """Same staging/production gate v3 ``Environment.is_production_like`` uses."""
    raw = (
        os.environ.get("AURA_ENVIRONMENT")
        or os.environ.get("ENVIRONMENT")
        or "local"
    ).strip().lower()
    try:
        return Environment(raw).is_production_like
    except ValueError:
        return False


def debug_bypass_allowed(debug_mode: bool) -> bool:
    """Mock-auth / attestation bypass is only for tests and local/dev.

    Production-like environments ignore ``DEBUG_MODE`` even if someone flipped
    the singleton after boot. ``TESTING=True`` remains the unittest escape hatch.
    """
    if os.environ.get("TESTING") == "True":
        return True
    if environment_is_production_like():
        return False
    return bool(debug_mode)


class Settings(BaseSettings):
    port: int = 8000
    # `gemini_api_key` used to live here. Removed with the provider: a settings field for a
    # banned API is an invitation to wire it back up, and the /health endpoint was reporting
    # `gemini: {configured: ...}` off the back of it long after nothing read the value.
    qdrant_host: str = ""
    qdrant_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("QDRANT_API_KEY", "AURA_QDRANT_API_KEY"),
    )
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3"
    local_embedding_model: str = "all-MiniLM-L6-v2"
    # Native Android/iOS ignore CORS. Flutter web (local :8080 and production
    # https://$AURA_DOMAIN) does not. Compose overrides this with ALLOWED_ORIGINS. The default
    # is the local Flutter-web list only outside production-like environments (audit FSA-010):
    # in staging/production an unset ALLOWED_ORIGINS allows no browser origin at all, which
    # native clients never notice, rather than every developer's localhost with credentials.
    allowed_origins: str = Field(default_factory=lambda: default_allowed_origins())
    
    # Production Authentication Settings
    google_client_id: str = "87789110323-5picq501c0834g6g0amjqqpk628jaoh2.apps.googleusercontent.com"
    # A *separate* OAuth client, registered as Google's "Desktop app" type, not the "Web
    # application" type google_client_id above is. Google restricts the loopback-IP redirect
    # URI (http://127.0.0.1:<port>/) aura_client's desktop login (ADR-011 Unit 7,
    # aura_client/lib/core/auth/desktop_oauth_client.dart) needs to Desktop-type clients only, so
    # the same client id can't be reused for that authorization step -- but the resulting ID
    # token is still verified here (services/security.py::verify_identity_token accepts either
    # audience). Registered 2026-09-10 (Google Cloud project aura-ai-anas-gnedy) and hardcoded
    # here the same way google_client_id above is -- an OAuth client id is not a secret, it's a
    # public identifier embedded in the app itself; only the id is needed here, since
    # verify_identity_token checks it as an audience, not a credential. Still overridable via
    # AURA_GOOGLE_DESKTOP_CLIENT_ID for a deployment that registers its own.
    google_desktop_client_id: str = Field(
        default="87789110323-pprobmjkf4f16rem4kacr2nqgi9ql1i0.apps.googleusercontent.com",
        validation_alias=AliasChoices("GOOGLE_DESKTOP_CLIENT_ID", "AURA_GOOGLE_DESKTOP_CLIENT_ID"),
    )
    # The matching client *secret*. Confirmed live (2026-11-17): Google's token endpoint answers a
    # PKCE-only exchange for this correctly registered "Desktop app" client with
    # `invalid_request: client_secret is missing`, so the code exchange cannot run in the
    # shipped app without compiling a secret into every binary -- which has already forced one
    # rotation. It runs here instead (`POST /api/v3/auth/desktop/exchange`,
    # services/google_oauth.py): the app sends the one-time code and its PKCE verifier, the
    # server adds this secret, and only the resulting ID token goes back. Never committed --
    # environment only (tests/architecture/test_no_committed_client_secrets.py) -- and a
    # SecretStr so no log line or settings dump prints it. Empty means "not configured": the
    # exchange route then says so (503) instead of guessing.
    google_desktop_client_secret: SecretStr = Field(
        default=SecretStr(""),
        validation_alias=AliasChoices(
            "GOOGLE_DESKTOP_CLIENT_SECRET", "AURA_GOOGLE_DESKTOP_CLIENT_SECRET"
        ),
    )
    # Must match aura_client/android/app/build.gradle.kts `applicationId`.
    # Play Integrity rejects any token whose requestDetails.requestPackageName differs,
    # so a drift between these two values silently breaks all Android auth —
    # single-sourced here rather than hardcoded at the call sites.
    android_package_name: str = "com.auraai.aura_client"
    # Must match aura_client/ios PRODUCT_BUNDLE_IDENTIFIER.
    ios_bundle_id: str = Field(
        default="com.auraai.auraClient",
        validation_alias=AliasChoices("IOS_BUNDLE_ID", "AURA_IOS_BUNDLE_ID"),
    )
    # Apple Developer Team ID used as the App Attest app ID prefix (TEAMID.bundle).
    apple_team_id: str = Field(
        default="",
        validation_alias=AliasChoices("APPLE_TEAM_ID", "AURA_APPLE_TEAM_ID"),
    )
    firebase_service_account_path: str = "credentials.json"
    firebase_credentials_json: str = ""
    debug_mode: bool = False
    # Env: ALLOW_MOCK_ATTESTATION. Default False for production safety.
    # When true, verify_device_integrity accepts only the known mock-token
    # allowlist — not arbitrary tokens, and not an auth bypass (use DEBUG_MODE
    # for that, which must stay false in production).
    allow_mock_attestation: bool = False

    # V2: Postgres is the relational source of truth for tasks/calendar/
    # finance/health/memories (see Doc/V2_BLUEPRINT.md §6). Empty by default
    # so the app still boots without Postgres configured — the /api/v2/sync
    # router degrades to a clear 503 rather than crashing at import time.
    database_url: str = Field(
        default="",
        validation_alias=AliasChoices("DATABASE_URL", "AURA_DATABASE_URL"),
    )

    # V2: signs access/refresh JWTs issued by /api/v2/auth/token (§9).
    # MUST be set to a stable, random value in production — if left empty,
    # services/jwt_auth.py generates a random one at process startup as a
    # dev-mode convenience, which invalidates every session on each
    # restart/redeploy (acceptable for local dev, not for production).
    # Compose hydrates AURA_JWT_SECRET from the Docker secret file; accept
    # that name too so v2 jwt_auth and v3 share one signing key across workers.
    jwt_secret: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_SECRET", "AURA_JWT_SECRET"),
    )
    # The `iss` / `aud` claims services/jwt_auth.py stamps on every token it mints and requires
    # on every token it verifies (F-03). Empty means "derive from AURA_ENVIRONMENT":
    # `aura-<environment>` / `aura-api-<environment>`, so the prod and dev stacks on the shared
    # VPS disagree by default even before their signing keys differ. Set them explicitly only
    # when two deployments of the *same* environment must not accept each other's tokens.
    jwt_issuer: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_ISSUER", "AURA_JWT_ISSUER"),
    )
    jwt_audience: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_AUDIENCE", "AURA_JWT_AUDIENCE"),
    )
    # ISO-8601 instant until which a token carrying *neither* `iss` nor `aud` (one minted before
    # those claims existed) is still honoured -- see services/jwt_auth.py::_decode_access_token.
    # Empty means the built-in default there; set a past date (e.g. 1970-01-01T00:00:00Z) to stop
    # accepting such tokens immediately.
    jwt_legacy_tokens_until: str = Field(
        default="",
        validation_alias=AliasChoices("JWT_LEGACY_TOKENS_UNTIL", "AURA_JWT_LEGACY_TOKENS_UNTIL"),
    )

    # Writable directory for the JSON-file state the learning pipeline keeps
    # (feedback logs, compiled LoRA datasets, telemetry). Defaults to the app
    # working directory, which is INSIDE the container image — anything written
    # there is destroyed by `docker compose up --force-recreate`. Point this at
    # a mounted volume in any deployment where the feedback corpus matters.
    data_dir: str = Field(
        default=".",
        validation_alias=AliasChoices("DATA_DIR", "AURA_DATA_DIR"),
    )

    # V2 observability (§10). Both no-op when unset — safe defaults for
    # local dev, wire real values in the target deploy environment.
    sentry_dsn: str = ""
    otel_exporter_otlp_endpoint: str = ""
    otel_service_name: str = "aura-backend"
    log_format: str = "text"  # "json" for structured logs (Cloud Run/any log aggregator)

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"
        populate_by_name = True

    @model_validator(mode="after")
    def _refuse_debug_mode_in_production(self) -> "Settings":
        if self.debug_mode and environment_is_production_like() and os.environ.get("TESTING") != "True":
            raise ConfigurationError(
                "DEBUG_MODE must be false in staging/production",
                details={"problems": ["debug_mode must be false in staging/production"]},
            )
        return self

settings = Settings()

