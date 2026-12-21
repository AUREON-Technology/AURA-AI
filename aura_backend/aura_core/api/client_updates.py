"""The minimum app build policy over HTTP (2026-12-21).

    GET /api/v3/client/update-policy          public, no sign-in: each platform's minimum build
    GET /api/v3/admin/client/update-policy    SuperAdmin: the figures, where each comes from, who set it
    PUT /api/v3/admin/client/update-policy    SuperAdmin: set some or all platforms (null: no minimum). Audited.

and :class:`ClientVersionMiddleware`, which answers a request from an installed app whose build is below
its platform's minimum with ``426 client_update_required`` before any route runs. The app says what it
is in ``X-AURA-Client-Platform`` and ``X-AURA-Client-Build``. Never blocked: requests without both
headers or with values that do not parse, ``web``, the public policy route, health and metrics, and the
sign-in routes (``/api/v3/auth/...``) -- an old app must always be able to read the policy and sign in
to reach its update screen. A failure to read the policy lets the request through (fail open): this
check must never take the service down.
"""

# No `from __future__ import annotations`: the request model is defined inside the register
# function, and FastAPI must resolve its annotation at decoration time (as in v3.py).
import json
from typing import Any, Callable, Optional

from ..domain.client_updates import BUILD_HEADER, CLIENT_PLATFORMS, PLATFORM_HEADER, parse_client, required_build
from ..domain.errors import ClientUpdateRequiredError
from ..observability.logging import get_logger

__all__ = ["register_client_update_ops", "ClientVersionMiddleware", "POLICY_PATH", "EXEMPT_PREFIXES"]

logger = get_logger("api.client_updates")

POLICY_PATH = "/api/v3/client/update-policy"
#: Paths (and everything under them) the version check never blocks.
EXEMPT_PREFIXES: tuple[str, ...] = (
    POLICY_PATH,
    "/health",
    "/metrics",
    "/api/v3/auth/",
)
_NO_STORE = {"Cache-Control": "no-store"}


def policy_body(policy: dict) -> dict:
    return {"platforms": {platform: {"min_build": policy.get(platform)} for platform in CLIENT_PLATFORMS}}


def register_client_update_ops(
    router: Any, container: Any, *, principal: Callable, require_super_admin: Callable,
    idempotent: list, Depends: Any, JSONResponse: Any,
) -> None:
    from pydantic import BaseModel, ConfigDict, Field

    @router.get("/client/update-policy")
    async def client_update_policy() -> Any:
        """Each platform's lowest installed build the server still serves (null: no minimum). Public:
        an app too old to be served must still be able to read it."""
        return JSONResponse(content=policy_body(await container.client_updates.policy()), headers=_NO_STORE)

    class ClientMinBuildRow(BaseModel):
        platform: str
        #: The figure in force; null means no minimum.
        min_build: Optional[int]
        #: ``console``, ``environment`` (``AURA_CLIENT_MIN_BUILD_<PLATFORM>``) or ``none``.
        source: str
        console_min_build: Optional[int]
        environment_min_build: Optional[int]
        updated_at: Optional[str]
        updated_by: Optional[str]

    class ClientUpdatePolicyView(BaseModel):
        platforms: list[ClientMinBuildRow]
        #: How long a gateway worker may keep serving the figures it read before a change.
        cache_seconds: int

    class ClientUpdatePolicyRequest(BaseModel):
        model_config = ConfigDict(extra="forbid")

        #: Platform -> minimum build; null (or 0) removes the console's figure. Platforms left out stay.
        platforms: dict[str, Optional[int]] = Field(min_length=1, max_length=len(CLIENT_PLATFORMS))

    async def admin_view() -> dict:
        service = container.client_updates
        return {"platforms": await service.table(), "cache_seconds": int(service.ttl_s)}

    @router.get("/admin/client/update-policy", response_model=ClientUpdatePolicyView)
    async def admin_client_update_policy(caller=Depends(principal)) -> dict:
        """Each platform's minimum build in force, the console's and the environment's figures, and who
        set the console's."""
        require_super_admin(caller)
        return await admin_view()

    @router.put("/admin/client/update-policy", dependencies=idempotent, response_model=ClientUpdatePolicyView)
    async def set_client_update_policy(payload: ClientUpdatePolicyRequest, caller=Depends(principal)) -> dict:
        """Set the minimum build for the platforms named. Takes effect at once on this worker and within
        ``cache_seconds`` on the others. Audited (``client.min_build``)."""
        require_super_admin(caller)
        await container.client_updates.set_policy(caller.email or str(caller.user_id), payload.platforms)
        return await admin_view()


def _header(scope: dict, name: bytes) -> Optional[str]:
    for key, value in scope.get("headers") or ():
        if key.lower() == name:
            try:
                return value.decode("latin-1")
            except Exception:  # pragma: no cover - latin-1 decodes any byte
                return None
    return None


def is_exempt(path: str) -> bool:
    return any(path == prefix.rstrip("/") or path.startswith(prefix) for prefix in EXEMPT_PREFIXES)


class ClientVersionMiddleware:
    """Answer ``426 client_update_required`` to an installed app older than its platform's minimum."""

    def __init__(self, app: Any, *, policy: Callable[[], Any]) -> None:
        self.app = app
        #: An async callable returning ``{platform: min_build or None}`` (cached by the service).
        self.policy = policy

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or is_exempt(str(scope.get("path", ""))):
            await self.app(scope, receive, send)
            return
        client = parse_client(_header(scope, PLATFORM_HEADER.encode()), _header(scope, BUILD_HEADER.encode()))
        if client is None or client[0] not in CLIENT_PLATFORMS:
            await self.app(scope, receive, send)
            return
        platform, build = client
        try:
            minimum = required_build(await self.policy(), platform, build)
        except Exception:  # noqa: BLE001 - fail open: a policy read error must never block the service
            logger.warning("client update policy unavailable; request let through", exc_info=True)
            minimum = None
        if minimum is None:
            await self.app(scope, receive, send)
            return
        error = ClientUpdateRequiredError(
            f"this app ({platform} build {build}) is too old; update to build {minimum} or later",
            details={"platform": platform, "build": build, "min_build": minimum},
        )
        body = json.dumps({**error.to_dict(), "platform": platform, "min_build": minimum}).encode()
        await send({"type": "http.response.start", "status": error.http_status, "headers": [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"cache-control", b"no-store"),
        ]})
        await send({"type": "http.response.body", "body": body})
