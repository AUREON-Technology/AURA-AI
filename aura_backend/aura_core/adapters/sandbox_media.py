"""Made files and videos in the person's sandbox (ADR-084): a
:class:`~aura_core.ports.media.SandboxMediaRunner` over the server-side sandbox runner (Railway or
Docker, whichever this deployment has).

Every run is a fresh per-task sandbox that is destroyed afterwards. Code files: the model's Python is
written to ``make.py`` and run with ``python3``; the regular files it wrote directly under ``out/``
come back, at most ``max_files`` of at most ``max_file_bytes`` each. Videos: the frames are drawn here
with Pillow (the same chart code as ``make_chart``), sent in as base64 text, and the sandbox only runs
ffmpeg to join them into an H.264 MP4 -- so a video costs a minute or less of sandbox time.

The sandbox's own fences still hold: no network but the package mirrors, no secrets, a time limit.
"""

from __future__ import annotations

import base64
import io
import json
from typing import Any, Mapping, Sequence

from ..domain.errors import ToolExecutionError
from ..domain.generated_documents import MP4_MEDIA_TYPE, PNG_MEDIA_TYPE
from ..domain.identifiers import UserId
from ..domain.media import RenderedFile, VideoScene, VideoSpec
from ..observability.logging import get_logger

__all__ = ["SandboxFile", "ServerSandboxMediaRunner", "draw_scene"]

logger = get_logger("adapters.sandbox_media")

_LIST_OUT = (
    "import json, os\n"
    "out = []\n"
    "if os.path.isdir('out'):\n"
    "    for name in sorted(os.listdir('out')):\n"
    "        path = os.path.join('out', name)\n"
    "        if os.path.isfile(path) and not os.path.islink(path):\n"
    "            out.append([name, os.path.getsize(path)])\n"
    "print(json.dumps(out))\n"
)
_B64_DECODE = (
    "import base64, glob, os\n"
    "for path in glob.glob('frames/*.b64'):\n"
    "    with open(path) as f: data = base64.b64decode(f.read())\n"
    "    with open(path[:-4], 'wb') as f: f.write(data)\n"
    "    os.remove(path)\n"
)


class SandboxFile:
    __slots__ = ("name", "data")

    def __init__(self, name: str, data: bytes) -> None:
        self.name = name
        self.data = data


def draw_scene(scene: VideoScene, title: str, language: str, width: int, height: int) -> bytes:
    """One video frame as a PNG: a chart, or the scene's text centred on a dark card."""
    from PIL import Image, ImageDraw

    from .media_renderers import _draw_text, _font, _is_rtl, draw_chart

    if scene.chart is not None:
        chart = draw_chart(scene.chart, width=width, height=height)
        if not scene.text:
            return chart
        image = Image.open(io.BytesIO(chart)).convert("RGB")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, height - 90, width, height), fill=(15, 12, 27))
        _draw_text(draw, (width / 2, height - 45), scene.text[:120], _font(34), (248, 250, 252), "mm")
    else:
        image = Image.new("RGB", (width, height), (15, 12, 27))
        draw = ImageDraw.Draw(image)
        font = _font(56, True)
        words = scene.text.split()
        lines: list[str] = []
        line = ""
        for word in words:
            trial = f"{line} {word}".strip()
            if draw.textlength(trial, font=font) > width * 0.8 and line:
                lines.append(line)
                line = word
            else:
                line = trial
        if line:
            lines.append(line)
        lines = lines[:6]
        y = height / 2 - (len(lines) - 1) * 40
        for text in lines:
            _draw_text(draw, (width / 2, y), text, font, (248, 250, 252), "mm")
            y += 80
        rtl = language == "ar" or _is_rtl(title)
        _draw_text(draw, (width - 48 if rtl else 48, 40), title[:80], _font(28), (148, 163, 184), "ra" if rtl else "la")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


class ServerSandboxMediaRunner:
    """``runner`` is the deployment's server-side sandbox runner (``None`` when it has none);
    ``admit(user_id)`` raises when the person may not use it now (the cloud gate: consent, hours,
    capacity)."""

    def __init__(
        self, *, runner: Any, admit: Any, enabled: bool, max_files: int = 8,
        max_file_bytes: int = 10_000_000,
    ) -> None:
        self._runner = runner
        self._admit = admit
        self._enabled = enabled
        self._max_files = max_files
        self._max_file_bytes = max_file_bytes

    async def available(self, user_id: str) -> bool:
        return bool(self._enabled and self._runner is not None)

    async def _read_bytes(self, handle: Any, path: str) -> bytes:
        reader = getattr(self._runner, "read_file_bytes", None)
        if reader is not None:
            return await reader(handle, path)
        # Runners that read text only: pass the bytes through base64 on stdout.
        result = await self._runner.run(
            handle, ["python3", "-c", f"import base64,sys;sys.stdout.write(base64.b64encode(open({path!r},'rb').read()).decode())"],
            timeout_s=60,
        )
        if result.exit_code != 0:
            raise ToolExecutionError("a made file could not be read back from the sandbox", tool="make_files_with_code")
        return base64.b64decode(result.stdout)

    async def _session(self, user_id: str) -> Any:
        if not await self.available(user_id):
            raise ToolExecutionError("the sandbox is not available on this deployment", tool="make_files_with_code",
                                     retryable=False)
        await self._admit(user_id)
        return await self._runner.create_task(user_id=UserId(user_id))

    async def run_python(
        self, user_id: str, script: str, *, files: Mapping[str, bytes] | None = None, timeout_s: float,
    ) -> Sequence[SandboxFile]:
        handle = await self._session(user_id)
        try:
            await self._runner.write_file(handle, "make.py", script)
            for name, data in (files or {}).items():
                await self._runner.write_file(handle, f"in/{name}.b64", base64.b64encode(data).decode())
            await self._runner.run(handle, ["mkdir", "-p", "out"], timeout_s=30)
            result = await self._runner.run(handle, ["python3", "make.py"], timeout_s=timeout_s)
            if result.exit_code != 0:
                tail = (result.stderr or result.stdout or "")[-1500:]
                raise ToolExecutionError(
                    f"the code stopped with exit code {result.exit_code}: {tail}",
                    tool="make_files_with_code", retryable=False,
                )
            listing = await self._runner.run(handle, ["python3", "-c", _LIST_OUT], timeout_s=30)
            try:
                entries = json.loads(listing.stdout.strip() or "[]")
            except ValueError:
                entries = []
            made: list[SandboxFile] = []
            for name, size in entries[: self._max_files]:
                if not isinstance(name, str) or not isinstance(size, int) or size <= 0:
                    continue
                if size > self._max_file_bytes:
                    raise ToolExecutionError(
                        f"{name} is larger than {self._max_file_bytes // 1_000_000} MB; make it smaller",
                        tool="make_files_with_code", retryable=False,
                    )
                made.append(SandboxFile(name, await self._read_bytes(handle, f"out/{name}")))
            return made
        finally:
            try:
                await self._runner.destroy(handle)
            except Exception:  # noqa: BLE001 -- the reaper removes what a failed destroy leaves
                logger.warning("sandbox destroy failed after a media run", exc_info=True)

    async def render_video(self, user_id: str, spec: VideoSpec, *, timeout_s: float) -> RenderedFile:
        import asyncio

        frames = [
            await asyncio.to_thread(draw_scene, scene, spec.title, spec.language, spec.width, spec.height)
            for scene in spec.scenes
        ]
        handle = await self._session(user_id)
        try:
            lines = []
            for index, frame in enumerate(frames):
                await self._runner.write_file(handle, f"frames/{index:02d}.png.b64", base64.b64encode(frame).decode())
                lines.append(f"file '{index:02d}.png'\nduration {spec.scenes[index].seconds:.2f}")
            # The concat demuxer needs the last file named again to honour its duration.
            lines.append(f"file '{len(frames) - 1:02d}.png'")
            await self._runner.write_file(handle, "frames/list.txt", "\n".join(lines) + "\n")
            await self._runner.write_file(handle, "decode.py", _B64_DECODE)
            decoded = await self._runner.run(handle, ["python3", "decode.py"], timeout_s=60)
            if decoded.exit_code != 0:
                raise ToolExecutionError("the video frames could not be prepared", tool="make_video")
            command = [
                "ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "frames/list.txt",
                "-vf", f"fps=25,scale={spec.width}:{spec.height},format=yuv420p",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "26", "-movflags", "+faststart",
                "-metadata", f"title={spec.title[:100]}", "-metadata", "comment=Made by AURA",
                "video.mp4",
            ]
            result = await self._runner.run(handle, command, timeout_s=timeout_s)
            if result.exit_code != 0:
                tail = (result.stderr or "")[-500:]
                raise ToolExecutionError(f"the video could not be made: {tail}", tool="make_video", retryable=False)
            data = await self._read_bytes(handle, "video.mp4")
        finally:
            try:
                await self._runner.destroy(handle)
            except Exception:  # noqa: BLE001
                logger.warning("sandbox destroy failed after a video", exc_info=True)
        from .media_renderers import make_thumbnail

        poster = make_thumbnail(frames[0], PNG_MEDIA_TYPE)
        return RenderedFile(
            data, MP4_MEDIA_TYPE, width=spec.width, height=spec.height,
            duration_ms=int(spec.seconds * 1000), preview=poster, language=spec.language,
        )

