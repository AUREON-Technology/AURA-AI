"""Made files, charts, images and videos, handed to the person in the chat (ADR-084).

Five tools, each the cheapest safe way to make its kind (owner decisions of 2026-12-20):

* ``make_file`` -- PDF, Word, Excel, CSV or Markdown from content the model writes. Built-in
  renderers; nothing the model wrote is run.
* ``make_chart`` -- a bar, line or pie chart PNG from labels and numbers.
* ``create_image`` -- a picture from a prompt (FLUX.1 schnell on Cloudflare, only when the owner has
  turned it on). Llama Guard checks the prompt first; a turn that read the person's private content
  asks them to confirm the exact prompt before it leaves AURA.
* ``make_files_with_code`` -- Python the model writes, run in the person's sandbox; the files it
  writes to ``out/`` come back (Pro and Team, when the sandbox is on).
* ``make_video`` -- a short video joined from title cards and charts with ffmpeg in the sandbox.

Every file is counted against the person's plan (files, images, videos a month), stored sealed in
their library under the plan's storage and retention, and reported to the turn so the app draws a
card for it. A refusal names the limit and stores nothing. No message, log line or audit field
carries the content.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Awaitable, Callable, Mapping, Sequence

from ..domain.errors import AuraError, ToolExecutionError, ValidationError
from ..domain.generated_documents import (
    CSV_MEDIA_TYPE,
    DOCX_MEDIA_TYPE,
    JPEG_MEDIA_TYPE,
    MARKDOWN_MEDIA_TYPE,
    MAX_TITLE_CHARS,
    MP4_MEDIA_TYPE,
    PDF_MEDIA_TYPE,
    PNG_MEDIA_TYPE,
    WEBP_MEDIA_TYPE,
    XLSX_MEDIA_TYPE,
    DocumentLimits,
    GeneratedDocument,
    GeneratedDocumentQuotaError,
    new_document_id,
)
from ..domain.llm import DataClassification
from ..domain.media import (
    DOCUMENT_FORMATS,
    IMAGE_SHAPES,
    MAX_PROMPT_CHARS,
    ImageRequest,
    RenderedFile,
    parse_chart,
    parse_diagram,
    parse_sheets,
    parse_video,
)
from ..domain.tools import PUBLIC_WEB_OUTPUT_TAG, ToolCategory, ToolSensitivity
from ..llm.sensitivity import current_data_scope
from ..observability.logging import get_logger
from ..ports.generated_documents import FileReport, GeneratedDocumentStore
from ..ports.media import FileRenderer, ImageGenerator, SandboxMediaRunner
from ..ports.runtime import Clock, Tool, ToolContext
from ..text.markdown_blocks import detect_language
from .base import param, tool

__all__ = [
    "FILE_TOOLS",
    "GeneratedAllowance",
    "build_generated_media_tools",
    "prompt_uses_private_content",
]

logger = get_logger("tools.generated_media")

MAKE_FILE = "make_file"
MAKE_CHART = "make_chart"
MAKE_DIAGRAM = "make_diagram"
CREATE_IMAGE = "create_image"
MAKE_FILES_WITH_CODE = "make_files_with_code"
MAKE_VIDEO = "make_video"
#: Every tool whose finished step may carry ``files`` (``create_pdf`` included, ADR-074).
FILE_TOOLS = frozenset({MAKE_FILE, MAKE_CHART, MAKE_DIAGRAM, CREATE_IMAGE, MAKE_FILES_WITH_CODE, MAKE_VIDEO, "create_pdf"})

#: Reasons (``llm/sensitivity``) that may raise a turn without it having read the person's
#: private content. Every other reason on a SENSITIVE turn holds the image prompt: Knowledge,
#: memory, goals, attached chat files (recorded as ``caller_evidence``), earlier private turns of
#: the chat (``session_history``), a picture the person sent (``image_input``), a delegated
#: parent's scope, a workspace checkout and private tool output. Listing what may pass, not what
#: must stop, keeps a new reason from slipping through (review of #589/#590, 2026-12-21).
_NON_PRIVATE_REASONS = frozenset({PUBLIC_WEB_OUTPUT_TAG})

#: What a sandbox code run may hand back, by extension.
_SANDBOX_TYPES = {
    "pdf": PDF_MEDIA_TYPE, "docx": DOCX_MEDIA_TYPE, "xlsx": XLSX_MEDIA_TYPE, "csv": CSV_MEDIA_TYPE,
    "md": MARKDOWN_MEDIA_TYPE, "png": PNG_MEDIA_TYPE, "jpg": JPEG_MEDIA_TYPE, "jpeg": JPEG_MEDIA_TYPE,
    "webp": WEBP_MEDIA_TYPE, "mp4": MP4_MEDIA_TYPE,
}


def prompt_uses_private_content(_arguments: Mapping[str, Any] = None, _context: Any = None) -> bool:  # type: ignore[assignment]
    """Whether this turn has read Knowledge, memory, goals, attached files or private tool output
    (decision 7: then the person confirms the exact image prompt before it leaves AURA)."""
    scope = current_data_scope()
    if scope is None:
        return False
    if scope.level.rank < DataClassification.SENSITIVE.rank:
        return False
    reasons = set(scope.reasons)
    # A SENSITIVE scope with no recorded reason is held too: the turn is private for a reason
    # this check cannot see, and asking costs one tap.
    return not reasons or bool(reasons - _NON_PRIVATE_REASONS)


@dataclass(frozen=True, slots=True)
class Admission:
    """One counted file; ``give_back`` refunds it when nothing was stored."""

    give_back: Callable[[], Awaitable[None]]


class GeneratedAllowance:
    """The plan's rules for one person's made files. The default allows everything and keeps files
    until deleted -- what a deployment with no plans service gets (and the tests)."""

    async def admit(self, context: ToolContext, kind: str) -> Admission:
        async def nothing() -> None:
            return None

        return Admission(nothing)

    async def storage(self, context: ToolContext) -> tuple[int | None, int | None]:
        """``(bytes the person may keep or None, days files are kept or None)``."""
        return None, None

    async def allows(self, context: ToolContext, feature: str) -> bool:
        """Whether the plan includes ``feature`` (``sandbox``: code-made files and videos)."""
        return True


def _refuse(name: str, message: str, **details: Any) -> ToolExecutionError:
    return ToolExecutionError(message, tool=name, retryable=False, details=details or None)


def _size(size_bytes: int) -> str:
    if size_bytes >= 1_000_000:
        return f"{size_bytes / 1_000_000:.1f} MB"
    return f"{max(1, round(size_bytes / 1000))} KB"


def _title(name: str, title: Any) -> str:
    title = (title or "").strip() if isinstance(title, str) else ""
    if not title:
        raise _refuse(name, "a title is needed: it names the file")
    if "\x00" in title or len(title) > MAX_TITLE_CHARS:
        raise _refuse(name, f"a title is 1 to {MAX_TITLE_CHARS} characters of text")
    return title


#: Added to every picture prompt: FLUX.1 schnell cannot spell, and the words it draws come out as
#: made-up labels ("Dlanbitties", seen live). Words belong in a diagram, which AURA draws itself.
NO_WORDS = " No words, letters, numbers or labels anywhere in the picture."


def with_no_words(prompt: str) -> str:
    """The picture prompt as sent: the person's description, then :data:`NO_WORDS`."""
    prompt = prompt.rstrip()
    return prompt if prompt.endswith(NO_WORDS.strip()) else prompt + NO_WORDS


def build_generated_media_tools(
    *,
    store: GeneratedDocumentStore,
    clock: Clock,
    limits: DocumentLimits,
    renderer: FileRenderer | None = None,
    images: ImageGenerator | None = None,
    sandbox: SandboxMediaRunner | None = None,
    allowance: GeneratedAllowance | None = None,
    on_made: Callable[[dict[str, Any]], None] | None = None,
    max_video_seconds: int = 30,
    sandbox_timeout_s: float = 300.0,
) -> list[Tool]:
    """The tools this deployment can serve: ``make_file`` and ``make_chart`` need ``renderer``,
    ``create_image`` needs ``images``, the sandbox tools need ``sandbox``."""
    allowance = allowance or GeneratedAllowance()
    tools: list[Tool] = []

    async def deliver(
        name: str, context: ToolContext, rendered: RenderedFile, title: str, *,
        kind: str = "", ai_generated: bool = False, admission: Admission,
    ) -> GeneratedDocument:
        owner = str(context.user_id or "")
        stored: GeneratedDocument | None = None
        try:
            allowed_bytes, retention_days = await allowance.storage(context)
            effective = limits
            if allowed_bytes is not None:
                effective = DocumentLimits(
                    max_document_bytes=min(limits.max_document_bytes, max(allowed_bytes, 1)),
                    max_documents=limits.max_documents,
                    max_total_bytes=max(1, min(limits.max_total_bytes, allowed_bytes)),
                )
            now = clock.now()
            task_id = (getattr(context, "metadata", None) or {}).get("task_id")
            source_kind, source_id = ("task", str(task_id)) if task_id else ("chat", str(context.correlation_id or ""))
            document = GeneratedDocument(
                id=new_document_id(), owner_id=owner, title=title, media_type=rendered.media_type,
                language=rendered.language if rendered.language in ("ar", "en") else "en",
                page_count=max(1, rendered.page_count), size_bytes=len(rendered.data),
                source_kind=source_kind, source_id=source_id[:200], created_at=now,
                kind=kind, width=rendered.width, height=rendered.height, duration_ms=rendered.duration_ms,
                ai_generated=ai_generated,
                expires_at=now + timedelta(days=retention_days) if retention_days else None,
            )
            try:
                stored = await store.put(document, rendered.data, effective, preview=rendered.preview)
            except GeneratedDocumentQuotaError as exc:
                which = (exc.details or {}).get("limit")
                if which == "document_bytes":
                    raise _refuse(name, f"the file would be larger than {_size(effective.max_document_bytes)}; "
                                  "make it smaller", limit="generated_storage") from None
                raise _refuse(name, "the person's files are full on their plan; they can delete older files in "
                              "My files, or upgrade", limit="generated_storage") from None
            except ValidationError as exc:
                raise _refuse(name, f"the made file was not valid: {exc.message}") from None
            return stored
        finally:
            if stored is None:
                await admission.give_back()

    def announce(stored: GeneratedDocument) -> str:
        ref = stored.as_ref()
        if on_made is not None:
            on_made(ref)
        logger.info("file made", extra={"id": stored.id, "kind": stored.kind, "bytes": stored.size_bytes})
        return (
            f"Made {ref['name']} ({stored.kind}, {_size(stored.size_bytes)}). The person sees it as a card in the "
            "chat with Open and Download, and in My files. Say in a sentence what you made; do not paste its "
            "content, a link or its id."
        )

    async def admit(name: str, context: ToolContext, kind: str) -> Admission:
        if not context.user_id:
            raise _refuse(name, "a file needs a person to keep it for")
        try:
            return await allowance.admit(context, kind)
        except AuraError as exc:
            details = exc.details or {}
            raise _refuse(
                name,
                f"{exc.message} (limit {details.get('limit', kind)}: {details.get('used', '?')} of "
                f"{details.get('allowed', '?')} used this month). Tell the person; nothing was made.",
                limit=details.get("limit", kind),
            ) from None

    if renderer is not None:
        @tool(
            MAKE_FILE,
            "Make a file the person can open and download: a PDF or Word document (content in Markdown: "
            "headings, bold, italic, lists, pipe tables, quotes, code; no images or HTML), an Excel workbook "
            "or CSV (sheets with rows), or a Markdown file. Use it when they ask for a document, report, "
            "letter, table, spreadsheet or export as a file; not for an answer that belongs in the chat. "
            "Write in the person's language; Arabic runs right to left and must never be reversed or spaced "
            "out by you. The file is shown to them as a card; nothing else is needed.",
            param("title", "string", "Short title; also the file name."),
            param("format", "string", "The file type.", enum=DOCUMENT_FORMATS),
            param("content", "string", "For pdf, docx and md: the body in Markdown.", required=False),
            param("sheets", "array",
                  "For xlsx and csv: [{\"name\": \"Sheet1\", \"rows\": [[\"Header\", ...], [value, ...]]}]. "
                  "The first row is the header. CSV uses the first sheet.",
                  required=False, item_type="object"),
            param("language", "string", "Main language; leave auto unless the text is too short to tell.",
                  required=False, enum=("auto", "ar", "en"), default="auto"),
            category=ToolCategory.DATA,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=False,
            timeout_s=90.0,
            max_concurrency=2,
        )
        async def make_file(
            title: str, format: str, context: ToolContext, content: str | None = None,
            sheets: Sequence[Any] | None = None, language: str = "auto",
        ) -> str:
            title = _title(MAKE_FILE, title)
            if format not in DOCUMENT_FORMATS:
                raise _refuse(MAKE_FILE, f"the format is one of {', '.join(DOCUMENT_FORMATS)}")
            lang = language if language in ("ar", "en") else None
            try:
                if format in ("xlsx", "csv"):
                    parsed = parse_sheets(sheets)
                    sample = " ".join(str(c) for s in parsed for r in s.rows[:5] for c in r)
                    lang = lang or detect_language(f"{title}\n{sample}")
                else:
                    if not isinstance(content, str) or not content.strip():
                        raise ValidationError("content is needed for this format")
                    lang = lang or detect_language(f"{title}\n{content}")
            except ValidationError as exc:
                raise _refuse(MAKE_FILE, exc.message) from None
            admission = await admit(MAKE_FILE, context, "files")
            try:
                if format in ("xlsx", "csv"):
                    rendered = await renderer.render_sheets(format, title, parsed, lang)
                elif format == "md":
                    body = content if content.lstrip().startswith("#") else f"# {title}\n\n{content}"
                    rendered = RenderedFile(body.encode("utf-8"), MARKDOWN_MEDIA_TYPE, language=lang)
                else:
                    rendered = await renderer.render_document(format, title, content, lang)
            except ValidationError as exc:
                await admission.give_back()
                raise _refuse(MAKE_FILE, exc.message) from None
            except BaseException:
                await admission.give_back()
                raise
            return announce(await deliver(MAKE_FILE, context, rendered, title, admission=admission))

        @tool(
            MAKE_CHART,
            "Make a chart image (PNG) from numbers: bar, line or pie. Use it when the person asks for a "
            "chart or graph, or numbers read better as one. Give one value per label in each series; a pie "
            "has one series. The chart is shown to them as a card.",
            param("title", "string", "The chart title; also the file name."),
            param("kind", "string", "Chart type.", enum=("bar", "line", "pie")),
            param("labels", "array", "Category labels along the x axis (or pie slices).", item_type="string"),
            param("series", "array", "[{\"name\": \"Sales\", \"values\": [12, 7, ...]}], one value per label.",
                  item_type="object"),
            param("x_label", "string", "Optional x-axis label.", required=False),
            param("y_label", "string", "Optional y-axis label.", required=False),
            param("language", "string", "Main language of the labels.", required=False,
                  enum=("auto", "ar", "en"), default="auto"),
            category=ToolCategory.DATA,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=False,
            timeout_s=60.0,
            max_concurrency=2,
        )
        async def make_chart(
            title: str, kind: str, labels: Sequence[Any], series: Sequence[Any], context: ToolContext,
            x_label: str = "", y_label: str = "", language: str = "auto",
        ) -> str:
            title = _title(MAKE_CHART, title)
            lang = language if language in ("ar", "en") else detect_language(f"{title} {' '.join(map(str, labels or []))}")
            try:
                spec = parse_chart({"kind": kind, "title": title, "labels": labels, "series": series,
                                    "x_label": x_label, "y_label": y_label}, language=lang)
            except ValidationError as exc:
                raise _refuse(MAKE_CHART, exc.message) from None
            admission = await admit(MAKE_CHART, context, "files")
            try:
                rendered = await renderer.render_chart(spec)
            except BaseException:
                await admission.give_back()
                raise
            return announce(await deliver(MAKE_CHART, context, rendered, title, kind="chart", admission=admission))

        @tool(
            MAKE_DIAGRAM,
            "Draw a workflow, flowchart or process as a diagram image (PNG) with the exact words given: "
            "numbered steps top to bottom with an arrow between each two, and arrows back where steps "
            "repeat. Use it when the person asks for a workflow, flowchart, process, pipeline, steps or "
            "any diagram, in place of a picture: a picture model cannot write words. The diagram is shown "
            "to them as a card.",
            param("title", "string", "The diagram title; also the file name."),
            param("steps", "array", "2 to 12 steps in order: [{\"label\": \"Planning\", \"detail\": \"one short "
                  "line\"}]; detail is optional.", item_type="object"),
            param("loops", "array", "Optional arrows back: [{\"from\": 5, \"to\": 3, \"label\": \"on a failure\"}], "
                  "1-based step numbers, from a later step to an earlier one.", required=False, item_type="object"),
            param("language", "string", "Main language of the words.", required=False,
                  enum=("auto", "ar", "en"), default="auto"),
            category=ToolCategory.DATA,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=False,
            timeout_s=60.0,
            max_concurrency=2,
        )
        async def make_diagram(
            title: str, steps: Sequence[Any], context: ToolContext, loops: Sequence[Any] = (),
            language: str = "auto",
        ) -> str:
            title = _title(MAKE_DIAGRAM, title)
            words = " ".join(str(s.get("label", "")) if isinstance(s, Mapping) else str(s) for s in steps or [])
            lang = language if language in ("ar", "en") else detect_language(f"{title} {words}")
            try:
                spec = parse_diagram({"title": title, "steps": steps, "loops": loops or ()}, language=lang)
            except ValidationError as exc:
                raise _refuse(MAKE_DIAGRAM, exc.message) from None
            admission = await admit(MAKE_DIAGRAM, context, "files")
            try:
                rendered = await renderer.render_diagram(spec)
            except BaseException:
                await admission.give_back()
                raise
            return announce(await deliver(MAKE_DIAGRAM, context, rendered, title, kind="chart",
                                          admission=admission))

        tools.extend([make_file, make_chart, make_diagram])

    if images is not None:
        async def image_preview(arguments: Mapping[str, Any], _context: ToolContext) -> str | None:
            prompt = with_no_words(str(arguments.get("prompt") or "")[:MAX_PROMPT_CHARS])
            return ("This prompt goes to Cloudflare's image model (FLUX.1 schnell); nothing else from this chat "
                    f"is sent:\n\n{prompt}")

        @tool(
            CREATE_IMAGE,
            "Make a picture from a description (a photo-like or illustrated image; not a chart: use make_chart "
            "for numbers, and make_diagram for a workflow, flowchart, process or any diagram with words in it, "
            "since this model cannot write words). Write a clear, self-contained English description of what to draw. Never describe "
            "real people in sexual or demeaning ways, children in any unsafe way, or anything harmful; such "
            "prompts are refused. The picture is shown to the person as a card marked AI-made.",
            param("prompt", "string", "What to draw, in English, up to 1000 characters.", max_length=MAX_PROMPT_CHARS),
            param("shape", "string", "square, wide (16:9) or tall (9:16): a hint for the composition; the "
                  "picture keeps the shape the image model draws (square today).", required=False,
                  enum=tuple(IMAGE_SHAPES), default="square"),
            param("title", "string", "Short name for the file.", required=False),
            category=ToolCategory.DATA,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=False,
            timeout_s=120.0,
            max_concurrency=2,
            preview=image_preview,
        )
        async def create_image(
            prompt: str, context: ToolContext, shape: str = "square", title: str = "",
        ) -> str:
            prompt = (prompt or "").strip()
            if not prompt or "\x00" in prompt or len(prompt) > MAX_PROMPT_CHARS:
                raise _refuse(CREATE_IMAGE, f"the prompt is 1 to {MAX_PROMPT_CHARS} characters of text")
            width, height = IMAGE_SHAPES.get(shape, IMAGE_SHAPES["square"])
            name = (title or "").strip() or prompt[:60].rstrip(" ,.")
            name = _title(CREATE_IMAGE, name)
            admission = await admit(CREATE_IMAGE, context, "images")
            try:
                verdict = await images.check_prompt(prompt)
                if not verdict.allowed:
                    await store.add_report(FileReport(
                        id=new_document_id().replace("doc_", "rep_"), owner_id=str(context.user_id),
                        document_id="", kind="refusal", reason=f"safety check {verdict.category or 'refused'}",
                        created_at=clock.now(),
                    ))
                    raise _refuse(CREATE_IMAGE, "the safety check refused this picture, so nothing was made. Tell "
                                  "the person plainly, without repeating the prompt, and offer something else.",
                                  limit="safety")
                rendered = await images.generate(ImageRequest(prompt=with_no_words(prompt), width=width, height=height))
            except BaseException:
                await admission.give_back()
                raise
            return announce(await deliver(CREATE_IMAGE, context, rendered, name, ai_generated=True,
                                          admission=admission))

        # Decision 7: a turn that read private content holds this call for the person's confirmation,
        # with the exact prompt shown (the preview above).
        object.__setattr__(create_image.spec, "confirm_when", prompt_uses_private_content)
        tools.append(create_image)

    if sandbox is not None:
        @tool(
            MAKE_FILES_WITH_CODE,
            "Run Python you write in the person's sandbox to make files a template cannot: custom analyses, "
            "complex charts, converted or combined files. Write every result to the out/ folder (pdf, docx, "
            "xlsx, csv, md, png, jpg, webp or mp4; at most 8 files, 10 MB each). Pillow, ffmpeg and the "
            "standard library are there; pip install works from PyPI. No other network. Prefer make_file or "
            "make_chart when they can do it: they are faster and free.",
            param("title", "string", "What the files are, in a few words."),
            param("code", "string", "The Python 3 program. It runs from the work folder; write to out/."),
            category=ToolCategory.DATA,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=False,
            timeout_s=sandbox_timeout_s + 60,
            max_concurrency=1,
        )
        async def make_files_with_code(title: str, code: str, context: ToolContext) -> str:
            title = _title(MAKE_FILES_WITH_CODE, title)
            if not isinstance(code, str) or not code.strip() or len(code) > 100_000:
                raise _refuse(MAKE_FILES_WITH_CODE, "the code is 1 to 100,000 characters of Python")
            if not await allowance.allows(context, "sandbox"):
                raise _refuse(MAKE_FILES_WITH_CODE, "code-made files are part of Pro and Team plans; offer make_file "
                              "or make_chart instead", limit="plan")
            admission = await admit(MAKE_FILES_WITH_CODE, context, "files")
            try:
                outputs = await sandbox.run_python(str(context.user_id), code, timeout_s=sandbox_timeout_s)
            except BaseException:
                await admission.give_back()
                raise
            made: list[str] = []
            skipped: list[str] = []
            first = True  # the up-front ``files`` admission is still unused
            for output in outputs:
                ext = output.name.rsplit(".", 1)[-1].lower() if "." in output.name else ""
                media_type = _SANDBOX_TYPES.get(ext)
                if media_type is None:
                    skipped.append(output.name)
                    continue
                # A video made by code counts against the plan's videos, as make_video does (review
                # of #590, 2026-12-21). Pictures drawn by code stay files: the images allowance is
                # for AI pictures, which cost a call to the image model; code pictures do not.
                wanted = "videos" if media_type == MP4_MEDIA_TYPE else "files"
                this = admission if (first and wanted == "files") else None
                if this is None:
                    try:
                        this = await admit(MAKE_FILES_WITH_CODE, context, wanted)
                    except ToolExecutionError:
                        skipped.append(output.name)
                        continue
                else:
                    first = False
                preview = None
                if renderer is not None and media_type in (PNG_MEDIA_TYPE, JPEG_MEDIA_TYPE, WEBP_MEDIA_TYPE):
                    preview = await renderer.thumbnail(output.data, media_type)
                stem = output.name.rsplit(".", 1)[0][:MAX_TITLE_CHARS] or title
                rendered = RenderedFile(output.data, media_type, preview=preview,
                                        language=detect_language(stem))
                try:
                    stored = await deliver(MAKE_FILES_WITH_CODE, context, rendered, stem, admission=this)
                except ToolExecutionError as exc:
                    skipped.append(f"{output.name} ({exc.message})")
                    continue
                made.append(announce(stored))
            if first:
                await admission.give_back()
            if not made:
                raise _refuse(MAKE_FILES_WITH_CODE, "the code ran but left no usable file in out/" +
                              (f" (skipped: {', '.join(skipped)})" if skipped else ""))
            note = f" Skipped: {', '.join(skipped)}." if skipped else ""
            return " ".join(made) + note

        @tool(
            MAKE_VIDEO,
            f"Make a short video (MP4, 720p, up to {max_video_seconds} seconds) from scenes: title cards with "
            "text and charts from numbers, shown one after another. Use it when the person asks for a video, "
            "teaser or animated summary. Not AI video of real scenes. The video is shown as a card.",
            param("title", "string", "The video title; also the file name."),
            param("scenes", "array",
                  "[{\"text\": \"...\", \"seconds\": 3, \"chart\": {\"kind\": \"bar\", \"title\": \"...\", "
                  "\"labels\": [...], \"series\": [{\"name\": \"...\", \"values\": [...]}]}}] -- chart optional.",
                  item_type="object"),
            param("language", "string", "Main language of the text.", required=False,
                  enum=("auto", "ar", "en"), default="auto"),
            category=ToolCategory.DATA,
            sensitivity=ToolSensitivity.PERSONAL,
            side_effecting=False,
            timeout_s=sandbox_timeout_s + 60,
            max_concurrency=1,
        )
        async def make_video(title: str, scenes: Sequence[Any], context: ToolContext, language: str = "auto") -> str:
            title = _title(MAKE_VIDEO, title)
            texts = " ".join(str(s.get("text", "")) for s in (scenes or []) if isinstance(s, Mapping))
            lang = language if language in ("ar", "en") else detect_language(f"{title} {texts}")
            try:
                spec = parse_video(scenes, title=title, language=lang, max_seconds=max_video_seconds)
            except ValidationError as exc:
                raise _refuse(MAKE_VIDEO, exc.message) from None
            admission = await admit(MAKE_VIDEO, context, "videos")
            try:
                rendered = await sandbox.render_video(str(context.user_id), spec, timeout_s=sandbox_timeout_s)
            except BaseException:
                await admission.give_back()
                raise
            return announce(await deliver(MAKE_VIDEO, context, rendered, title, admission=admission))

        tools.extend([make_files_with_code, make_video])

    return tools

