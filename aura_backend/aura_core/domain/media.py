"""What a chat turn may ask to make, checked before any work is done (ADR-084). Stdlib only (ADR-001).

The tools turn the model's arguments into these value objects; the renderers (inline or on the
``render`` queue) take them as plain data. Every bound is here, so a hostile or confused argument is
refused before it reaches a renderer, the image service or a sandbox.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from .errors import ValidationError

__all__ = [
    "CHART_KINDS",
    "DOCUMENT_FORMATS",
    "ChartSpec",
    "ChartSeries",
    "DiagramLoop",
    "DiagramSpec",
    "DiagramStep",
    "ImageRequest",
    "IMAGE_SHAPES",
    "RenderedFile",
    "SafetyVerdict",
    "SheetSpec",
    "VideoScene",
    "VideoSpec",
    "parse_chart",
    "parse_diagram",
    "parse_sheets",
    "parse_video",
]

#: What ``make_file`` writes. PDF and Word come from Markdown; Excel and CSV from rows; Markdown as is.
DOCUMENT_FORMATS = ("pdf", "docx", "xlsx", "csv", "md")
CHART_KINDS = ("bar", "line", "pie")
#: Image sizes the image model is asked for: square, wide (16:9) and tall (9:16), multiples of 64.
IMAGE_SHAPES: Mapping[str, tuple[int, int]] = {
    "square": (1024, 1024),
    "wide": (1024, 576),
    "tall": (576, 1024),
}

MAX_SHEETS = 10
MAX_ROWS = 5_000
MAX_COLUMNS = 50
MAX_CELL_CHARS = 2_000
MAX_CHART_POINTS = 60
MAX_CHART_SERIES = 6
MAX_LABEL_CHARS = 60
MAX_PROMPT_CHARS = 1_000
MAX_DIAGRAM_STEPS = 12
MAX_DIAGRAM_LOOPS = 4
MAX_DIAGRAM_DETAIL = 140
MAX_SCENES = 12
MAX_SCENE_TEXT = 300


@dataclass(frozen=True, slots=True)
class RenderedFile:
    """What a renderer, the image service or a sandbox handed back."""

    data: bytes
    media_type: str
    page_count: int = 1
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    #: A PNG thumbnail (at most 512 KB), or ``None``.
    preview: bytes | None = None
    language: str = "en"


@dataclass(frozen=True, slots=True)
class SheetSpec:
    name: str
    rows: tuple[tuple[Any, ...], ...]


@dataclass(frozen=True, slots=True)
class ChartSeries:
    name: str
    values: tuple[float, ...]


@dataclass(frozen=True, slots=True)
class ChartSpec:
    kind: str
    title: str
    labels: tuple[str, ...]
    series: tuple[ChartSeries, ...]
    x_label: str = ""
    y_label: str = ""
    language: str = "en"

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind, "title": self.title, "labels": list(self.labels),
            "series": [{"name": s.name, "values": list(s.values)} for s in self.series],
            "x_label": self.x_label, "y_label": self.y_label, "language": self.language,
        }


@dataclass(frozen=True, slots=True)
class DiagramStep:
    label: str
    detail: str = ""


@dataclass(frozen=True, slots=True)
class DiagramLoop:
    """An arrow back from a later step to an earlier one ("on a failure, back to planning")."""

    source: int
    target: int
    label: str = ""


@dataclass(frozen=True, slots=True)
class DiagramSpec:
    """A workflow drawn by AURA itself (``make_diagram``): steps top to bottom, an arrow between each
    two, and arrows back where steps repeat. Every word is the model's own text, drawn exactly."""

    title: str
    steps: tuple[DiagramStep, ...]
    loops: tuple[DiagramLoop, ...] = ()
    language: str = "en"

    def as_dict(self) -> dict[str, Any]:
        return {
            "title": self.title, "language": self.language,
            "steps": [{"label": s.label, "detail": s.detail} for s in self.steps],
            "loops": [{"from": l.source + 1, "to": l.target + 1, "label": l.label} for l in self.loops],
        }


@dataclass(frozen=True, slots=True)
class ImageRequest:
    prompt: str
    width: int
    height: int


@dataclass(frozen=True, slots=True)
class SafetyVerdict:
    """The image-prompt check's answer. ``category`` is the checker's code (``S1``...), never text."""

    allowed: bool
    category: str = ""


@dataclass(frozen=True, slots=True)
class VideoScene:
    """One part of a made video: a title card, a line of text, or a chart, for ``seconds``."""

    text: str
    seconds: float
    #: Optional: a chart drawn for this scene instead of plain text.
    chart: ChartSpec | None = None


@dataclass(frozen=True, slots=True)
class VideoSpec:
    title: str
    scenes: tuple[VideoScene, ...]
    language: str = "en"
    width: int = 1280
    height: int = 720

    @property
    def seconds(self) -> float:
        return sum(scene.seconds for scene in self.scenes)

    def as_dict(self) -> dict[str, Any]:
        return {
            "title": self.title, "language": self.language,
            "scenes": [{"text": s.text, "seconds": s.seconds,
                        "chart": s.chart.as_dict() if s.chart else None} for s in self.scenes],
        }


def _text(value: Any, what: str, limit: int, *, required: bool = True) -> str:
    if value is None:
        value = ""
    if not isinstance(value, str):
        raise ValidationError(f"{what} must be text")
    value = value.strip()
    if "\x00" in value:
        raise ValidationError(f"{what} must be text")
    if required and not value:
        raise ValidationError(f"{what} must not be empty")
    if len(value) > limit:
        raise ValidationError(f"{what} is longer than {limit} characters")
    return value


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, bool):
        return "" if value is None else str(value).upper()
    if isinstance(value, (int, float)):
        if value != value or value in (float("inf"), float("-inf")):
            raise ValidationError("a cell number must be finite")
        return value
    if isinstance(value, str):
        if "\x00" in value:
            raise ValidationError("a cell must be text or a number")
        return value[:MAX_CELL_CHARS]
    raise ValidationError("a cell must be text or a number")


def parse_sheets(raw: Any) -> tuple[SheetSpec, ...]:
    """``[{"name": str, "rows": [[cell, ...], ...]}, ...]``, the first row usually being headers."""
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or not raw:
        raise ValidationError("sheets must be a non-empty list")
    if len(raw) > MAX_SHEETS:
        raise ValidationError(f"a workbook has at most {MAX_SHEETS} sheets")
    sheets: list[SheetSpec] = []
    total = 0
    names: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise ValidationError("each sheet is an object with a name and rows")
        name = _text(item.get("name") or f"Sheet{index + 1}", "a sheet name", 31)
        for bad in "[]:*?/\\":
            name = name.replace(bad, " ")
        if name.lower() in names:
            raise ValidationError("sheet names must differ")
        names.add(name.lower())
        rows_raw = item.get("rows")
        if not isinstance(rows_raw, Sequence) or isinstance(rows_raw, (str, bytes)):
            raise ValidationError("a sheet's rows must be a list of lists")
        rows: list[tuple[Any, ...]] = []
        for row in rows_raw:
            if not isinstance(row, Sequence) or isinstance(row, (str, bytes)):
                raise ValidationError("each row must be a list of cells")
            if len(row) > MAX_COLUMNS:
                raise ValidationError(f"a row has at most {MAX_COLUMNS} cells")
            rows.append(tuple(_cell(c) for c in row))
        total += len(rows)
        if total > MAX_ROWS:
            raise ValidationError(f"a workbook has at most {MAX_ROWS} rows in all")
        sheets.append(SheetSpec(name=name, rows=tuple(rows)))
    if total == 0:
        raise ValidationError("a workbook needs at least one row")
    return tuple(sheets)


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError("chart values must be numbers")
    value = float(value)
    if value != value or value in (float("inf"), float("-inf")):
        raise ValidationError("chart values must be finite numbers")
    return value


def parse_chart(raw: Mapping[str, Any], *, language: str = "en") -> ChartSpec:
    """A chart from the model's arguments: ``kind``, ``title``, ``labels`` and ``series``
    (``[{"name", "values"}]``, one value per label)."""
    if not isinstance(raw, Mapping):
        raise ValidationError("a chart is an object")
    kind = raw.get("kind", "bar")
    if kind not in CHART_KINDS:
        raise ValidationError(f"a chart kind is one of {', '.join(CHART_KINDS)}")
    title = _text(raw.get("title"), "the chart title", 120)
    labels_raw = raw.get("labels")
    if not isinstance(labels_raw, Sequence) or isinstance(labels_raw, (str, bytes)) or not labels_raw:
        raise ValidationError("a chart needs labels")
    if len(labels_raw) > MAX_CHART_POINTS:
        raise ValidationError(f"a chart has at most {MAX_CHART_POINTS} labels")
    labels = tuple(_text(str(l), "a label", MAX_LABEL_CHARS) for l in labels_raw)
    series_raw = raw.get("series")
    if not isinstance(series_raw, Sequence) or isinstance(series_raw, (str, bytes)) or not series_raw:
        raise ValidationError("a chart needs at least one series")
    if len(series_raw) > MAX_CHART_SERIES:
        raise ValidationError(f"a chart has at most {MAX_CHART_SERIES} series")
    if kind == "pie" and len(series_raw) != 1:
        raise ValidationError("a pie chart has exactly one series")
    series: list[ChartSeries] = []
    for item in series_raw:
        if not isinstance(item, Mapping):
            raise ValidationError("each series is an object with a name and values")
        values_raw = item.get("values")
        if not isinstance(values_raw, Sequence) or isinstance(values_raw, (str, bytes)):
            raise ValidationError("a series' values must be a list of numbers")
        values = tuple(_number(v) for v in values_raw)
        if len(values) != len(labels):
            raise ValidationError("each series needs one value per label")
        if kind == "pie" and any(v < 0 for v in values):
            raise ValidationError("a pie chart's values must not be negative")
        series.append(ChartSeries(name=_text(item.get("name") or title, "a series name", MAX_LABEL_CHARS),
                                  values=values))
    if kind == "pie" and sum(series[0].values) <= 0:
        raise ValidationError("a pie chart needs a positive total")
    return ChartSpec(
        kind=kind, title=title, labels=labels, series=tuple(series),
        x_label=_text(raw.get("x_label"), "the x-axis label", MAX_LABEL_CHARS, required=False),
        y_label=_text(raw.get("y_label"), "the y-axis label", MAX_LABEL_CHARS, required=False),
        language=language,
    )


def parse_diagram(raw: Mapping[str, Any], *, language: str = "en") -> DiagramSpec:
    """A diagram from the model's arguments: ``title``, ``steps`` (``[{"label", "detail"?}]``, or plain
    strings) and ``loops`` (``[{"from", "to", "label"?}]``, 1-based step numbers, back to an earlier step)."""
    if not isinstance(raw, Mapping):
        raise ValidationError("a diagram is an object")
    title = _text(raw.get("title"), "the diagram title", 120)
    steps_raw = raw.get("steps")
    if not isinstance(steps_raw, Sequence) or isinstance(steps_raw, (str, bytes)) or len(steps_raw) < 2:
        raise ValidationError("a diagram needs at least two steps")
    if len(steps_raw) > MAX_DIAGRAM_STEPS:
        raise ValidationError(f"a diagram has at most {MAX_DIAGRAM_STEPS} steps")
    steps: list[DiagramStep] = []
    for item in steps_raw:
        if isinstance(item, str):
            item = {"label": item}
        if not isinstance(item, Mapping):
            raise ValidationError("each step is a label, or an object with a label and a detail")
        steps.append(DiagramStep(
            label=_text(item.get("label"), "a step label", MAX_LABEL_CHARS),
            detail=_text(item.get("detail"), "a step detail", MAX_DIAGRAM_DETAIL, required=False),
        ))
    loops_raw = raw.get("loops") or ()
    if not isinstance(loops_raw, Sequence) or isinstance(loops_raw, (str, bytes)):
        raise ValidationError("loops must be a list")
    if len(loops_raw) > MAX_DIAGRAM_LOOPS:
        raise ValidationError(f"a diagram has at most {MAX_DIAGRAM_LOOPS} loops")
    loops: list[DiagramLoop] = []
    for item in loops_raw:
        if not isinstance(item, Mapping):
            raise ValidationError("each loop is an object with from and to")
        source, target = item.get("from"), item.get("to")
        if (isinstance(source, bool) or isinstance(target, bool) or not isinstance(source, int)
                or not isinstance(target, int)):
            raise ValidationError("a loop's from and to are step numbers")
        if not (1 <= target < source <= len(steps)):
            raise ValidationError("a loop goes from a later step back to an earlier one")
        loops.append(DiagramLoop(source - 1, target - 1,
                                 _text(item.get("label"), "a loop label", MAX_LABEL_CHARS, required=False)))
    return DiagramSpec(title=title, steps=tuple(steps), loops=tuple(loops), language=language)


def parse_video(raw_scenes: Any, *, title: str, language: str, max_seconds: int) -> VideoSpec:
    """Scenes for a made video: ``[{"text": str, "seconds": number, "chart": chart?}]``."""
    if not isinstance(raw_scenes, Sequence) or isinstance(raw_scenes, (str, bytes)) or not raw_scenes:
        raise ValidationError("a video needs at least one scene")
    if len(raw_scenes) > MAX_SCENES:
        raise ValidationError(f"a video has at most {MAX_SCENES} scenes")
    scenes: list[VideoScene] = []
    for item in raw_scenes:
        if not isinstance(item, Mapping):
            raise ValidationError("each scene is an object")
        seconds = item.get("seconds", 3)
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 1 <= seconds <= 15:
            raise ValidationError("a scene lasts 1 to 15 seconds")
        chart = parse_chart(item["chart"], language=language) if item.get("chart") else None
        text = _text(item.get("text"), "a scene's text", MAX_SCENE_TEXT, required=chart is None)
        scenes.append(VideoScene(text=text, seconds=float(seconds), chart=chart))
    spec = VideoSpec(title=_text(title, "the video title", 120), scenes=tuple(scenes), language=language)
    if spec.seconds > max_seconds:
        raise ValidationError(f"a made video is at most {max_seconds} seconds")
    return spec

