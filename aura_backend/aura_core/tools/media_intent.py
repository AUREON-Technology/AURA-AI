"""Whether a message asks for a made file, chart, picture or video, so the planner runs (ADR-084).

``PlanningEngine.needs_plan`` skips planning for messages its prose heuristics do not recognise as
multi-step, and planning is the only path that runs a tool (ADR-006). "generate an image describe
the Agentic AI workflow" therefore reached the model alone, which answered "I'm unable to create
images directly" with ``create_image`` offered and unused (2026-12-20, first live picture test).
This is the same narrow exception as ``matching_web_tool``: it fires only when the matching tool is
actually offered, and the worst a false positive costs is one planning generation.

Five kinds, each with its own tool, matched in English and in Arabic (after :func:`fold_arabic`):

* a diagram -- "diagram", "flowchart", "workflow", "process", "pipeline", "سير العمل", "خريطه تدفق".
  A picture asked for *of* a workflow is a diagram too: the picture model cannot write words, so
  "generate an image of the agentic AI workflow" came back with made-up labels (2026-12-21);
* a picture -- "image", "picture", "photo", "illustration", "draw", "صوره", "ارسم";
* a chart -- "chart", "graph", "plot", "رسم بياني", "مخطط";
* a video -- "video", "clip", "فيديو";
* a file -- "pdf", "word", "excel", "spreadsheet", "csv", "markdown", "file", "ملف", "اكسل".

A noun alone is not enough in English ("what is in this image?" asks about one): it needs a verb of
making ("create", "generate", "make", "draw", "export"...) or "a/an ... of". Arabic requests are
matched on the making verb or the noun with a making verb nearby, for the same reason.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from ..domain.text import fold_arabic

__all__ = ["MEDIA_TOOLS", "media_intent", "matching_media_tool"]

#: Which tool each kind reaches, best first where a kind has a fallback.
MEDIA_TOOLS: dict[str, tuple[str, ...]] = {
    "diagram": ("make_diagram", "create_image"),
    "image": ("create_image",),
    "chart": ("make_chart", "make_files_with_code"),
    "video": ("make_video",),
    "file": ("make_file", "create_pdf", "make_files_with_code"),
}

_MAKE = (
    r"(?:create|generate|make|draw|design|paint|render|produce|build|export|convert|save|"
    r"give\s+me|send\s+me|prepare|turn\s+(?:it|this|that)\s+into|put\s+(?:it|this|that)\s+in(?:to)?)"
)
_NOUNS = {
    "image": r"(?:image|images|picture|pictures|photo|photos|illustration|drawing|artwork|art|logo|icon|"
             r"poster|wallpaper|portrait|sketch|infographic)",
    "chart": r"(?:chart|charts|graph|graphs|plot|bar\s+chart|pie\s+chart|line\s+chart|histogram)",
    "video": r"(?:video|videos|clip|animation|slideshow)",
    "diagram": r"(?:diagram|diagrams|flowchart|flowcharts|flow\s+chart|flow\s+diagram|mind\s*map|org(?:anisation|anization)?"
               r"\s+chart|process\s+map|workflow\s+(?:diagram|chart|map))",
    "file": r"(?:pdf|word\s+(?:file|document|doc)|docx|excel|xlsx|spreadsheet|sheet|csv|markdown|"
            r"\.md\b|md\s+file|file|document)",
}

_ENGLISH = {
    kind: re.compile(
        rf"\b{_MAKE}\b(?:\s+\w+){{0,6}}?\s+{noun}\b|\b(?:an?|the)\s+{noun}\s+(?:of|showing|that\s+shows|for)\b"
        + (r"|\bdraw\s+(?:me\s+)?(?:an?|the|some)\b" if kind == "image" else ""),
        re.IGNORECASE,
    )
    for kind, noun in _NOUNS.items()
}

# Folded forms (fold_arabic): ا for أ/إ/آ, ه for ة, ي for ى. An attached conjunction, preposition
# or article may sit in front of the stem.
_AR_PREFIX = r"(?:^|(?<=[^\w]))(?:و|ف|ب|ل|ك)?(?:ال)?"
_AR_MAKE = r"(?:اعمل|اعملي|اعملى|اعمللي|انشئ|انشيء|سوي|سويلي|اصنع|ولد|جهز|جهزلي|حضر|صمم|صممي|حول|حوللي|ابعت|ابعتلي|اكتب|عايز|عاوز|اريد|ابغي|ابي)"
_ARABIC = {
    "image": re.compile(
        _AR_PREFIX + r"(?:ارسم|ارسملي|ارسمي)(?=$|[^\w])"
        r"|" + _AR_MAKE + r"[^\n]{0,40}?" + _AR_PREFIX + r"(?:صوره|صور|رسمه|رسمه|لوحه|شعار|ايقونه|بوستر)(?=$|[^\w])"
    ),
    "diagram": re.compile(
        _AR_PREFIX + r"(?:مخطط\s+(?:ل)?(?:سير|تدفق|انسيابي)|خريطه\s+(?:ال)?تدفق|فلو\s*تشارت|دياجرام)(?=$|[^\w])"
    ),
    "chart": re.compile(
        _AR_PREFIX + r"(?:رسم\s+بياني|رسمه\s+بيانيه|مخطط|شارت|جراف)(?=$|[^\w])"
    ),
    "video": re.compile(
        _AR_MAKE + r"[^\n]{0,40}?" + _AR_PREFIX + r"(?:فيديو|مقطع)(?=$|[^\w])"
    ),
    "file": re.compile(
        _AR_MAKE + r"[^\n]{0,40}?" + _AR_PREFIX
        + r"(?:ملف|بي\s*دي\s*اف|pdf|وورد|word|اكسل|اكسيل|excel|جدول|csv|مستند|تقرير)(?=$|[^\w])",
        re.IGNORECASE,
    ),
}

#: Checked in this order: "a chart image" is a chart, "a video of the chart" a video, "a flowchart" a
#: diagram before it is a chart.
_ORDER = ("video", "diagram", "chart", "image", "file")

#: What a picture shows when it is really a diagram: steps with words in them.
_DIAGRAM_SUBJECT = re.compile(
    r"\b(?:workflow|work\s+flow|process|pipeline|lifecycle|life\s+cycle|steps|stages|architecture|"
    r"diagram|flowchart|sequence|procedure|roadmap)\b",
    re.IGNORECASE,
)
_AR_DIAGRAM_SUBJECT = re.compile(r"(?:سير\s+(?:ال)?عمل|تدفق|مراحل|خطوات|دوره\s+حياه|معماريه|هيكل)")


def media_intent(message: str) -> str | None:
    """``diagram``, ``image``, ``chart``, ``video`` or ``file`` when ``message`` asks for one to be made."""
    text = (message or "").strip()
    if not text:
        return None
    folded = fold_arabic(text)
    for kind in _ORDER:
        if _ENGLISH[kind].search(text) or _ARABIC[kind].search(folded):
            if kind == "image" and (_DIAGRAM_SUBJECT.search(text) or _AR_DIAGRAM_SUBJECT.search(folded)):
                return "diagram"
            return kind
    return None


def matching_media_tool(message: str, available_tools: Sequence[str]) -> str | None:
    """The made-file tool such a request should reach, or ``None`` when none of its kind is offered."""
    kind = media_intent(message)
    if kind is None:
        return None
    offered = set(available_tools)
    return next((name for name in MEDIA_TOOLS[kind] if name in offered), None)
