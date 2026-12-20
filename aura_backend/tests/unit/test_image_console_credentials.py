"""Pictures with the Cloudflare account connected in the console (ADR-084, 2026-12-20).

The owner saved the Cloudflare account id and token in the console's Settings instead of Railway
variables. With AURA_ALLOW_IMAGE_INFERENCE on and no image variables, pictures read that account
from the console's vault on each call. Nothing here reaches the network: Cloudflare is a
``httpx.MockTransport``.
"""

from __future__ import annotations

import base64
import io
import json
from datetime import datetime, timezone

import pytest

from aura_core.adapters.cloudflare_images import ConsoleCredentialImageGenerator
from aura_core.domain.connectors import Credential
from aura_core.domain.control import Platform, PlatformCredential
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.media import ImageRequest

ACCOUNT = "0123456789abcdef0123456789abcdef"
OTHER = "fedcba9876543210fedcba9876543210"


def _png() -> bytes:
    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (1024, 1024), (40, 90, 160)).save(buffer, "PNG")
    return buffer.getvalue()


def _cloudflare(seen: list[tuple[str, str]]):
    import httpx

    picture = base64.b64encode(_png()).decode()

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, request.headers.get("authorization", "")))
        if "llama-guard" in request.url.path:
            return httpx.Response(200, json={"success": True, "result": {"response": "safe"}})
        return httpx.Response(200, json={"success": True, "result": {"image": picture}})

    return httpx.MockTransport(handler)


class _Console:
    def __init__(self, account: str, token: str) -> None:
        self.account, self.token, self.reads = account, token, 0

    async def __call__(self) -> tuple[str, str]:
        self.reads += 1
        return self.account, self.token


async def test_each_call_uses_the_consoles_account_and_token(clock) -> None:
    seen: list[tuple[str, str]] = []
    console = _Console(ACCOUNT, "first-token")
    images = ConsoleCredentialImageGenerator(credentials=console, clock=clock, transport=_cloudflare(seen))
    assert (await images.check_prompt("a lighthouse")).allowed
    made = await images.generate(ImageRequest("a lighthouse", 1024, 1024))
    assert made.media_type == "image/png"
    assert all(f"/accounts/{ACCOUNT}/ai/run/" in path for path, _ in seen)
    assert {auth for _, auth in seen} == {"Bearer first-token"}

    console.account, console.token = OTHER, "rotated-token"  # changed in the console, no redeploy
    await images.check_prompt("a boat")
    assert seen[-1] == (seen[-1][0], "Bearer rotated-token") and f"/accounts/{OTHER}/" in seen[-1][0]
    assert "token" not in repr(images)
    await images.close()


async def test_a_rotated_token_keeps_todays_count(clock) -> None:
    seen: list[tuple[str, str]] = []
    console = _Console(ACCOUNT, "first-token")
    images = ConsoleCredentialImageGenerator(credentials=console, clock=clock, daily_cap=1,
                                             transport=_cloudflare(seen))
    await images.generate(ImageRequest("one", 1024, 1024))
    console.token = "rotated-token"
    from aura_core.domain.errors import RateLimitedError

    with pytest.raises(RateLimitedError):
        await images.generate(ImageRequest("two", 1024, 1024))
    await images.close()


def _container(monkeypatch):
    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    for key in ("AURA_IMAGE_CLOUDFLARE_ACCOUNT_ID", "AURA_IMAGE_API_KEY_ENV"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("AURA_ALLOW_IMAGE_INFERENCE", "true")
    return Container(load_settings(refresh=True, validate=False))


async def test_with_no_image_variables_pictures_come_from_the_console(monkeypatch) -> None:
    container = _container(monkeypatch)
    assert isinstance(container.image_generator, ConsoleCredentialImageGenerator)
    assert container.generated_media_status()["image_credentials"] == "console"

    ready, why = await container.images_ready()
    assert ready is False and "connect Cloudflare" in why
    with pytest.raises(ToolExecutionError) as refused:
        await container._console_cloudflare_credentials()
    assert "connect Cloudflare" in refused.value.message

    saved = PlatformCredential(platform=Platform.CLOUDFLARE, secret_ref="ref-1", configured_by="root@aura.ai",
                               configured_at=datetime(2026, 12, 20, tzinfo=timezone.utc), target=ACCOUNT)

    async def get_credential(platform):
        return saved if platform is Platform.CLOUDFLARE else None

    async def token(platform):
        assert platform is Platform.CLOUDFLARE
        return Credential("console-token")

    monkeypatch.setattr(container.control_store, "get_credential", get_credential)
    monkeypatch.setattr(container.control, "token", token)
    assert await container.images_ready() == (True, None)
    assert await container._console_cloudflare_credentials() == (ACCOUNT, "console-token")


async def test_railway_variables_still_win_when_both_are_set(monkeypatch) -> None:
    from aura_core.adapters.cloudflare_images import CloudflareImageGenerator

    monkeypatch.setenv("AURA_IMAGE_CLOUDFLARE_ACCOUNT_ID", ACCOUNT)
    monkeypatch.setenv("AURA_IMAGE_API_KEY_ENV", "TEST_IMAGE_TOKEN")
    monkeypatch.setenv("TEST_IMAGE_TOKEN", "variable-token")
    monkeypatch.setenv("AURA_ALLOW_IMAGE_INFERENCE", "true")
    from aura_core.config.settings import load_settings
    from aura_core.container import Container

    container = Container(load_settings(refresh=True, validate=False))
    assert isinstance(container.image_generator, CloudflareImageGenerator)
    assert container.generated_media_status()["image_credentials"] == "variables"
    assert await container.images_ready() == (True, None)


def test_the_app_hides_create_image_until_the_console_has_cloudflare(monkeypatch) -> None:
    from fastapi.testclient import TestClient

    from aura_core.api import Principal, build_app
    from aura_core.domain.identifiers import UserId

    container = _container(monkeypatch)

    async def authenticate(request):
        return Principal(user_id=UserId("alice"), email="", role="User")

    with TestClient(build_app(container, authenticator=authenticate)) as client:
        made = client.get("/api/v3/capabilities", headers={"Authorization": "Bearer alice"}).json()
    assert made["generated_media"]["images"] is False
    assert json.dumps(made).find("console-token") == -1
