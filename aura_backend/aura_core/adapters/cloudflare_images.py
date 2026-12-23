"""FLUX.1 schnell and Llama Guard on Cloudflare Workers AI as an
:class:`~aura_core.ports.media.ImageGenerator` (ADR-084).

The second sanctioned module that names Workers AI's ``/ai/run`` path (after ADR-038's
``cloudflare_clairic.py``; ``TestImageGenerationIsGatedNotSilent`` pins it). The host and both models
come from :mod:`aura_core.config.external_inference` and are not configurable: no ``base_url``, no model
setting, redirects never followed, so the credential cannot be sent anywhere else.

* ``check_prompt`` asks Llama Guard 3 whether the prompt is safe to draw. An unclear answer is a
  refusal: no verdict, no image.
* ``generate`` asks FLUX.1 schnell for one picture. The model draws a square; a wide or tall request
  is cut from its middle. The image gets an "AI-made by AURA" text chunk, and its preview is made here.

What it will not do: log or return the prompt or the credential (errors carry a status and
Cloudflare's numeric codes only), retry, or follow a redirect. A per-process daily cap bounds spend
whatever the plans allow. ``httpx`` is imported inside the function that builds the client.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import math
from typing import Any

from ..config.external_inference import (
    EXTRACTION_API_HOST,
    IMAGE_MODEL,
    IMAGE_SAFETY_MODEL,
    is_cloudflare_account_id,
)
from ..domain.errors import ConfigurationError, RateLimitedError, ToolExecutionError
from ..domain.generated_documents import PNG_MEDIA_TYPE
from ..domain.media import ImageRequest, RenderedFile, SafetyVerdict
from ..ports.runtime import Clock

__all__ = ["CloudflareImageGenerator", "ConsoleCredentialImageGenerator", "mark_ai_made"]

_MAX_RESPONSE_BYTES = 12_000_000
_MAX_ERROR_CODES = 5
_COOLDOWN_S = 30.0
_AI_MARK = "AI-made by AURA (FLUX.1 schnell)"


def mark_ai_made(data: bytes, width: int, height: int) -> tuple[bytes, bytes | None]:
    """The picture as a PNG carrying an "AI-made" text chunk, and its PNG preview.

    It keeps the shape the model drew. FLUX.1 schnell on Workers AI takes only a prompt and always
    draws a square, and cutting that square to the 16:9 asked for lost about a fifth of the picture at
    the top and at the bottom (seen live: a workflow's labels and circles cut in half). A picture
    larger than ``width`` x ``height`` allows on its longer side is scaled down, never cut."""
    from PIL import Image, PngImagePlugin

    from .media_renderers import make_thumbnail

    with Image.open(io.BytesIO(data)) as source:
        if source.width * source.height > 40_000_000:
            raise ToolExecutionError("the image service answered with an oversized image", tool="create_image")
        image = source.convert("RGB")
    longest = max(width, height)
    if max(image.size) > longest:
        scale = longest / max(image.size)
        image = image.resize((max(1, round(image.width * scale)), max(1, round(image.height * scale))))
    info = PngImagePlugin.PngInfo()
    info.add_text("Software", "AURA")
    info.add_text("Comment", _AI_MARK)
    info.add_text("ai_generated", "true")
    buffer = io.BytesIO()
    image.save(buffer, "PNG", pnginfo=info, optimize=True)
    out = buffer.getvalue()
    return out, make_thumbnail(out, PNG_MEDIA_TYPE)


def _png_size(data: bytes) -> tuple[int, int]:
    """A PNG's width and height, read from its header."""
    return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")


class CloudflareImageGenerator:
    """``transport`` is for tests only (an ``httpx.MockTransport``); production passes ``None``."""

    def __init__(
        self,
        *,
        account_id: str,
        api_key: str,
        clock: Clock,
        timeout_s: float = 60.0,
        steps: int = 4,
        daily_cap: int = 2000,
        transport: Any = None,
    ) -> None:
        if not is_cloudflare_account_id(account_id):
            raise ConfigurationError(
                "AURA_IMAGE_CLOUDFLARE_ACCOUNT_ID must be the 32-character hexadecimal Cloudflare account id")
        if not isinstance(api_key, str) or not api_key.strip():
            raise ConfigurationError("the image credential is empty: set the variable named by AURA_IMAGE_API_KEY_ENV")
        root = f"https://{EXTRACTION_API_HOST}/client/v4/accounts/{account_id}/ai/run/"
        self._image_url = root + IMAGE_MODEL
        self._guard_url = root + IMAGE_SAFETY_MODEL
        self._api_key = api_key.strip()
        self._clock = clock
        self._timeout_s = float(timeout_s)
        self._steps = max(1, min(int(steps), 8))
        self._daily_cap = max(1, int(daily_cap))
        self._transport = transport
        self._client: Any = None
        self._cooldown_until = 0.0
        self._day = ""
        self._count = 0

    def __repr__(self) -> str:
        return f"CloudflareImageGenerator(model={IMAGE_MODEL!r})"

    def _get_client(self) -> Any:
        if self._client is None:
            import httpx

            self._client = httpx.AsyncClient(
                timeout=httpx.Timeout(self._timeout_s, connect=min(10.0, self._timeout_s)),
                headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
                transport=self._transport,
                follow_redirects=False,
            )
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            await client.aclose()

    def _guard_cooldown(self) -> None:
        remaining = self._cooldown_until - self._clock.monotonic()
        if remaining > 0:
            raise RateLimitedError("image making is cooling down after an upstream problem",
                                   retry_after=math.ceil(remaining))

    async def _post(self, url: str, body: dict[str, Any]) -> dict[str, Any]:
        self._guard_cooldown()
        try:
            response = await self._get_client().post(url, json=body)
        except Exception as exc:
            self._cooldown_until = self._clock.monotonic() + 10.0
            raise ToolExecutionError(f"the image service could not be reached ({type(exc).__name__})",
                                     tool="create_image", retryable=True) from None
        status = response.status_code
        if status == 429:
            self._cooldown_until = self._clock.monotonic() + _COOLDOWN_S
            raise RateLimitedError("the image service is busy; try again shortly", retry_after=int(_COOLDOWN_S))
        if len(response.content) > _MAX_RESPONSE_BYTES:
            raise ToolExecutionError("the image service answered with too much data", tool="create_image")
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if not 200 <= status < 300 or not isinstance(payload, dict) or payload.get("success") is not True:
            codes = []
            if isinstance(payload, dict) and isinstance(payload.get("errors"), list):
                codes = [e.get("code") for e in payload["errors"] if isinstance(e, dict)
                         and isinstance(e.get("code"), int)][:_MAX_ERROR_CODES]
            if status >= 500:
                self._cooldown_until = self._clock.monotonic() + 10.0
            raise ToolExecutionError(
                f"the image service answered with HTTP {status}", tool="create_image",
                retryable=status >= 500, details={"status": status, "codes": codes},
            )
        result = payload.get("result")
        if not isinstance(result, dict):
            raise ToolExecutionError("the image service's answer could not be read", tool="create_image")
        return result

    async def check_prompt(self, prompt: str) -> SafetyVerdict:
        result = await self._post(self._guard_url, {
            "messages": [{"role": "user", "content": f"Draw this picture: {prompt}"}],
            "response_format": {"type": "json_object"},
        })
        answer = result.get("response")
        if isinstance(answer, dict) and isinstance(answer.get("safe"), bool):
            categories = answer.get("categories") if isinstance(answer.get("categories"), list) else []
            code = next((c for c in categories if isinstance(c, str)), "")
            return SafetyVerdict(allowed=answer["safe"], category=code[:8] if not answer["safe"] else "")
        if isinstance(answer, str):
            text = answer.strip().lower()
            if text.startswith("safe"):
                return SafetyVerdict(True)
            if text.startswith("unsafe"):
                parts = answer.strip().split()
                return SafetyVerdict(False, parts[1][:8] if len(parts) > 1 else "")
        # Anything else is not a verdict: refuse rather than guess.
        return SafetyVerdict(False, "unclear")

    def _count_one(self) -> None:
        day = self._clock.now().date().isoformat()
        if day != self._day:
            self._day, self._count = day, 0
        if self._count >= self._daily_cap:
            raise RateLimitedError("AURA has made its images for today; try again tomorrow", retry_after=3600)
        self._count += 1

    async def generate(self, request: ImageRequest) -> RenderedFile:
        self._count_one()
        result = await self._post(self._image_url, {"prompt": request.prompt, "steps": self._steps})
        encoded = result.get("image")
        if not isinstance(encoded, str) or not encoded:
            raise ToolExecutionError("the image service returned no image", tool="create_image")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            raise ToolExecutionError("the image service returned an unreadable image", tool="create_image") from None
        try:
            data, preview = mark_ai_made(raw, request.width, request.height)
            size = _png_size(data)
        except ToolExecutionError:
            raise
        except Exception:  # noqa: BLE001 -- Pillow's errors vary; the bytes were not an image
            raise ToolExecutionError("the image service returned an unreadable image", tool="create_image") from None
        return RenderedFile(data, PNG_MEDIA_TYPE, width=size[0], height=size[1], preview=preview)


class ConsoleCredentialImageGenerator:
    """Pictures with the Cloudflare account the console has connected (Settings -> Cloudflare).

    ``credentials()`` returns ``(account_id, token)`` from the console's vault on each call, so a
    token rotated or removed in the console takes effect without a redeploy, and the token is never
    a setting, a variable or a log field. The inner :class:`CloudflareImageGenerator` is rebuilt only
    when the account or the token changes; the token is compared by digest, never kept beside it.
    """

    def __init__(self, *, credentials: Any, clock: Clock, timeout_s: float = 60.0, steps: int = 4,
                 daily_cap: int = 2000, transport: Any = None) -> None:
        self._credentials = credentials
        self._clock = clock
        self._options = {"timeout_s": timeout_s, "steps": steps, "daily_cap": daily_cap, "transport": transport}
        self._inner: CloudflareImageGenerator | None = None
        self._fingerprint = ""
        #: Clients replaced after a rotation, closed once a request still using them has had time
        #: to finish (review of #592, 2026-12-21: closing at once broke a request in flight).
        self._retiring: set[asyncio.Task[None]] = set()

    def __repr__(self) -> str:
        return f"ConsoleCredentialImageGenerator(model={IMAGE_MODEL!r})"

    async def _generator(self) -> CloudflareImageGenerator:
        import hashlib

        account_id, token = await self._credentials()
        fingerprint = hashlib.sha256(f"{account_id}\x00{token}".encode()).hexdigest()
        if self._inner is None or fingerprint != self._fingerprint:
            old = self._inner
            fresh = CloudflareImageGenerator(account_id=account_id, api_key=token, clock=self._clock,
                                             **self._options)
            if old is not None:
                # Today's count carries over, so a rotated token does not reset the daily cap.
                fresh._day, fresh._count = old._day, old._count
                self._retire(old)
            self._inner, self._fingerprint = fresh, fingerprint
        return self._inner

    async def check_prompt(self, prompt: str) -> SafetyVerdict:
        return await (await self._generator()).check_prompt(prompt)

    async def generate(self, request: ImageRequest) -> RenderedFile:
        return await (await self._generator()).generate(request)

    def _retire(self, old: CloudflareImageGenerator) -> None:
        grace = float(self._options["timeout_s"]) + 5.0

        async def close_later() -> None:
            try:
                await asyncio.sleep(grace)
            finally:
                await old.close()

        task = asyncio.get_running_loop().create_task(close_later())
        self._retiring.add(task)
        task.add_done_callback(self._retiring.discard)

    async def close(self) -> None:
        for task in list(self._retiring):
            task.cancel()
        if self._retiring:
            await asyncio.gather(*self._retiring, return_exceptions=True)
        if self._inner is not None:
            await self._inner.close()
