"""The sources a person sees under an answer, in words they can read (2026-12-20).

A turn's ``citations`` are provenance strings: ``doc-8634af...@v1 (chunk 3)`` for a knowledge
passage, ``chat-file-dbd4dd91-4d3-0`` for a piece of a chat's file (ADR-082), a caller's own
context id. They are right for checking, and wrong for a phone screen: one attached file shows as
several ids, a document shows without its title, and passages the answer never used are listed
beside the one it did. Models also copy the DATA fence's ``source="..."`` label into the answer as
``【source=...】``.

:func:`answer_sources` turns the same inputs into one :class:`AnswerSource` per thing that was
read (one per file, one per document), with its title, what kind of thing it is, where in it the
passage was, and whether the answer pointed at it. :func:`rewrite_source_tags` swaps the copied
labels in an answer for ``[n]``, the number of the source they name, so the text and the cards
agree. ``citations`` keeps its old shape for every existing client; ``sources`` is additive.

2026-12-24: each source also says whether the answer *used* it (it pointed at it, or its words come
from it), so an app can show those and fold the rest instead of listing everything whenever an
answer names no source. A pinned document (ADR-010) travels with every message, so it is listed
under its own title, and only when the answer used it.

Stdlib only (``domain/``): the kernel passes chunks and chat file reports in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

from .web_reads import link_target

__all__ = ["AnswerSource", "PinnedSource", "SOURCE_TAG", "WebSource", "answer_sources", "is_internal_ref", "rewrite_source_tags"]

#: A source label copied into an answer: ``【source=x】``, ``[source=x]``, ``[source: x]``,
#: ``(source="x")``, ``[src=x]``. The value stops at the closing bracket, a quote or whitespace.
SOURCE_TAG = re.compile(
    r"\s?[\[【(]\s*(?:source|src)\s*[=:]\s*[\"']?(?P<ref>[^\]】)\"'\s]+)[\"']?\s*[\]】)]",
    re.IGNORECASE,
)

_CHAT_FILE = re.compile(r"^chat-file-(?P<id>[0-9A-Za-z-]+?)-(?:h|p?\d+)$")
_DOCUMENT = re.compile(r"^(?P<doc>.+?)@v(?P<version>\S+?)(?:\s*\((?P<location>.+)\))?$")
_WEB_REF = re.compile(r"^web-\d+$", re.IGNORECASE)
_CHUNK_ONLY = re.compile(r"^chunk \d+$")


@dataclass(frozen=True, slots=True)
class AnswerSource:
    """One thing the answer was given to read.

    ``kind`` is ``chat_file`` (attached to this chat), ``knowledge`` (the person's own library),
    ``library`` (AURA's public library), ``web`` or ``context`` (something the caller sent).
    ``title`` is what to show; ``detail`` the place in it (a page or heading) or ``""``.
    ``refs`` are the raw provenance strings this source stands for, so a client can match a
    label in older text. ``cited`` is true when the answer pointed at it; ``used`` when it did, or
    when the answer's words come from it, or when that cannot be told.
    """

    n: int
    kind: str
    title: str
    detail: str = ""
    refs: tuple[str, ...] = ()
    cited: bool = False
    used: bool = True
    #: A page this turn found on the web: its address and site, and whether AURA opened it or only saw
    #: it in the search results. Empty and ``None`` for every other source.
    url: str = ""
    site: str = ""
    opened: bool | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "n": self.n, "kind": self.kind, "title": self.title, "detail": self.detail,
            "refs": list(self.refs), "cited": self.cited, "used": self.used,
            **({"url": self.url, "site": self.site, "opened": bool(self.opened)} if self.url else {}),
        }


@dataclass(frozen=True, slots=True)
class WebSource:
    """A page this turn found on the web (``domain/web_reads.py``), cited as ``web-01``."""

    ref: str
    title: str
    url: str
    site: str = ""
    opened: bool = False
    detail: str = ""
    supported: bool | None = None


@dataclass(frozen=True, slots=True)
class PinnedSource:
    """A document pinned to every message: its citation, title, whose it is, and whether the
    answer's words come from it (``None``: cannot be told)."""

    citation: str
    title: str
    is_global: bool = False
    supported: bool | None = None


@dataclass(slots=True)
class _Draft:
    key: str
    kind: str
    title: str
    detail: str = ""
    refs: list[str] = field(default_factory=list)
    #: ``None`` until something says otherwise: a source nobody could judge counts as used.
    supported: bool | None = None
    pinned: bool = False
    page: WebSource | None = None


def _chunk_title(chunk: Any) -> tuple[str, str, str]:
    """``(document id, title, kind)`` for a retrieved chunk."""
    metadata = getattr(chunk, "metadata", None) or {}
    doc = getattr(getattr(chunk, "document_id", None), "value", None) or str(getattr(chunk, "document_id", ""))
    title = str(metadata.get("title") or "").strip()
    source_type = str(metadata.get("source_type") or "")
    if getattr(chunk, "owner_id", None) is None:
        kind = "library"
    elif source_type in ("web", "rss"):
        kind = "web"
    else:
        kind = "knowledge"
    return doc, title, kind


def _location(text: str | None) -> str:
    """A place a person can turn to (``page 4``, a heading), never ``chunk 7``."""
    value = (text or "").strip()
    return "" if not value or _CHUNK_ONLY.match(value) else value


def answer_sources(
    citations: Sequence[str],
    *,
    chunks: Iterable[Any] = (),
    chat_files: Sequence[Mapping[str, Any]] = (),
    answer: str = "",
    supported: Mapping[str, bool | None] | None = None,
    pinned: Sequence[PinnedSource] = (),
    web: Sequence[WebSource] = (),
) -> tuple[AnswerSource, ...]:
    """One source per file or document behind ``citations``, numbered in reading order: the ones
    the answer cites first (in the order it cites them), then the others it used, then the rest.

    ``chunks`` are the retrieved chunks (``Chunk`` or anything with ``citation()``,
    ``document_id``, ``owner_id`` and ``metadata``); ``chat_files`` the turn's chat file reports
    (``id``, ``name``). A citation neither explains keeps its own text as its title.
    ``supported`` maps a chunk's citation to whether the answer's words come from it, and
    ``pinned`` names the documents pinned to the turn, whose citations arrive joined in one label.
    A pinned document the answer did not use is left out: it was there before the question was.
    """
    pins = {p.citation: p for p in pinned}
    labels = [
        part for c in citations if c
        for part in (c.split("; ") if any(p in pins for p in c.split("; ")) else (c,))
    ]
    by_citation: dict[str, Any] = {}
    for item in chunks:
        chunk = getattr(item, "chunk", item)
        try:
            by_citation[chunk.citation()] = chunk
        except Exception:  # noqa: BLE001 -- a chunk that cannot cite is not a source card
            continue
    files = [(str(f.get("id") or ""), str(f.get("name") or "")) for f in chat_files]

    drafts: dict[str, _Draft] = {}
    for label in dict.fromkeys(labels):
        pin = pins.get(label)
        draft = _pinned_draft(pin) if pin is not None else _draft_for(label, by_citation, files)
        draft.supported = pin.supported if pin is not None else (supported or {}).get(label)
        if draft.key in drafts:
            existing = drafts[draft.key]
            existing.refs.append(label)
            existing.supported = _either(existing.supported, draft.supported)
            existing.pinned = existing.pinned and draft.pinned
            if not existing.detail and draft.detail:
                existing.detail = draft.detail
        else:
            draft.refs.append(label)
            drafts[draft.key] = draft

    for page in web:
        drafts[f"web:{page.ref}"] = _Draft(
            key=f"web:{page.ref}", kind="web", title=page.title, detail=page.detail, refs=[page.ref],
            supported=page.supported, page=page)

    cited_order = _cited_keys(answer, drafts)
    cited = set(cited_order)
    others = [
        d for k, d in drafts.items()
        if k not in cited and not (d.pinned and d.supported is False)
    ]
    ordered = [
        *(drafts[k] for k in cited_order),
        *(d for d in others if d.supported is not False),
        *(d for d in others if d.supported is False),
    ]
    return tuple(
        AnswerSource(n=i + 1, kind=d.kind, title=d.title, detail=d.detail, refs=tuple(d.refs),
                     cited=d.key in cited, used=d.key in cited or d.supported is not False,
                     **({"url": d.page.url, "site": d.page.site, "opened": d.page.opened} if d.page else {}))
        for i, d in enumerate(ordered)
    )


def _either(a: bool | None, b: bool | None) -> bool | None:
    """Two passages of one document: used if either was, unknown if neither says."""
    if a or b:
        return True
    return None if a is None or b is None else False


def _pinned_draft(pin: PinnedSource) -> _Draft:
    parsed = _DOCUMENT.match(pin.citation)
    kind = "library" if pin.is_global else "knowledge"
    return _Draft(key=f"doc:{parsed.group('doc') if parsed else pin.citation}", kind=kind,
                  title=pin.title.strip() or _fallback_title(kind), pinned=True)


def _draft_for(label: str, by_citation: Mapping[str, Any], files: Sequence[tuple[str, str]]) -> _Draft:
    match = _CHAT_FILE.match(label)
    if match:
        short = match.group("id")
        for file_id, name in files:
            if file_id.startswith(short) or file_id[:12] == short:
                return _Draft(key=f"file:{file_id}", kind="chat_file", title=name or "Attached file")
        return _Draft(key=f"file:{short}", kind="chat_file", title="Attached file")
    chunk = by_citation.get(label)
    parsed = _DOCUMENT.match(label)
    if chunk is not None:
        doc, title, kind = _chunk_title(chunk)
        location = _location(parsed.group("location") if parsed else None)
        return _Draft(key=f"doc:{doc}", kind=kind, title=title or _fallback_title(kind), detail=location)
    if parsed:
        return _Draft(key=f"doc:{parsed.group('doc')}", kind="knowledge", title=_fallback_title("knowledge"),
                      detail=_location(parsed.group("location")))
    return _Draft(key=f"ctx:{label}", kind="context", title=label)


def _fallback_title(kind: str) -> str:
    return {"library": "Public library", "web": "Web page"}.get(kind, "Document")


def _matches(ref: str, draft: _Draft) -> bool:
    if len(ref) < 6:
        return False
    if _WEB_REF.match(ref):
        return ref.lower() in draft.refs  # exact: web-10 is not web-100
    for raw in draft.refs:
        if ref == raw or raw.startswith(ref) or ref.startswith(raw.split("@", 1)[0]):
            return True
        short = _CHAT_FILE.match(raw)
        if short and ref.startswith(f"chat-file-{short.group('id')}"):
            return True
    return False


def _cited_keys(answer: str, drafts: Mapping[str, _Draft]) -> list[str]:
    seen: list[str] = []
    for tag in SOURCE_TAG.finditer(answer or ""):
        ref = tag.group("ref")
        for key, draft in drafts.items():
            if key not in seen and _matches(ref, draft):
                seen.append(key)
                break
    # A page the answer links to by its address is pointed at as much as one it names by its ref.
    seen.extend(k for k, d in drafts.items()
                if k not in seen and d.page is not None and f"]({link_target(d.page.url)}" in (answer or ""))
    return seen


#: An internal id that reads as nothing to a person: a chat file part, a document version, a
#: chunk number, or a long opaque id (uuid or hash).
_INTERNAL_REF = re.compile(
    r"^(?:chat-file-.+|web-\d+|.+@v\S+|chunk[-_ ]?\d+|[0-9a-f]{8}-[0-9a-f-]{20,}|[0-9a-f]{16,}|[a-z]+[-_][0-9a-f-]{8,})$", re.IGNORECASE,
)


def is_internal_ref(tag_text: str, ref: str) -> bool:
    """Whether a copied label that matched no source is AURA's own id (dropped) rather than a
    note the answer means, such as ``(source: WHO)`` (kept as written; review of #593,
    2026-12-21). The ``【...】`` brackets are only ever AURA's own."""
    return "【" in tag_text or bool(_INTERNAL_REF.match(ref))


def rewrite_source_tags(answer: str, sources: Sequence[AnswerSource], *, keep_web: bool = False) -> str:
    """``answer`` with each copied source label replaced by ``[n]``, or dropped when it is an
    internal id that names nothing that was read. A label that is neither, such as
    ``(source: WHO)``, is the answer's own words and stays. The same marker twice in a row is
    kept once. ``keep_web`` leaves the labels of web pages as they are: a helper's report is read by another
    agent of the same turn, which knows those pages by the same refs."""
    if not answer or not SOURCE_TAG.search(answer):
        return answer

    def number(tag: re.Match[str]) -> str:
        ref = tag.group("ref")
        if keep_web and _WEB_REF.match(ref):
            return tag.group(0)
        for source in sources:
            draft = _Draft(key="", kind=source.kind, title=source.title, refs=list(source.refs))
            if _matches(ref, draft):
                return f" [{source.n}]"
        return "" if is_internal_ref(tag.group(0), ref) else tag.group(0)

    return re.sub(r"( \[\d+\])\1+", r"\1", SOURCE_TAG.sub(number, answer))
