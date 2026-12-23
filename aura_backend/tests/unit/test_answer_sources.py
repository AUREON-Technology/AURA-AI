"""Readable source cards and [n] markers for an answer (2026-12-20)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from aura_core.domain.answer_sources import AnswerSource, answer_sources, rewrite_source_tags


@dataclass
class _Doc:
    value: str


@dataclass
class _Chunk:
    doc: str
    index: int
    owner_id: str | None
    metadata: dict[str, Any] = field(default_factory=dict)
    location: str | None = None

    @property
    def document_id(self) -> _Doc:
        return _Doc(self.doc)

    def citation(self) -> str:
        return f"{self.doc}@v1 ({self.location or f'chunk {self.index}'})"


FILE_ID = "dbd4dd91-4d3e-4a11-9a2b-000000000000"
FILES = [{"id": FILE_ID, "name": "Netflix screenshot.jpg", "mode": "whole"}]
CHUNKS = [
    _Chunk("doc-8634af49324d0e1d46b9", 0, "user-1", {"title": "Weekend watchlist"}, location="page 2"),
    _Chunk("GD-001:117f2cc2d45f4d9d", 41, None, {"title": "Film ratings explained"}),
    _Chunk("GD-001:6dfe724dcbaf8ea0", 31, None, {}),
]
CITATIONS = [
    "doc-8634af49324d0e1d46b9@v1 (page 2)",
    "chat-file-dbd4dd91-4d3-h",
    "chat-file-dbd4dd91-4d3-0",
    "GD-001:117f2cc2d45f4d9d@v1 (chunk 41)",
    "GD-001:6dfe724dcbaf8ea0@v1 (chunk 31)",
]
ANSWER = "These details come from the screenshot you attached 【source=chat-file-dbd4dd91-4d3-0】. Nothing else."


def _sources(answer: str = ANSWER) -> tuple[AnswerSource, ...]:
    return answer_sources(CITATIONS, chunks=CHUNKS, chat_files=FILES, answer=answer)


def test_one_card_per_file_with_its_name() -> None:
    files = [s for s in _sources() if s.kind == "chat_file"]
    assert len(files) == 1
    assert files[0].title == "Netflix screenshot.jpg"
    assert files[0].refs == ("chat-file-dbd4dd91-4d3-h", "chat-file-dbd4dd91-4d3-0")


def test_documents_show_their_title_and_a_real_place_never_an_id() -> None:
    by_kind = {(s.kind, s.title): s for s in _sources()}
    assert by_kind[("knowledge", "Weekend watchlist")].detail == "page 2"
    assert by_kind[("library", "Film ratings explained")].detail == ""  # "chunk 41" is not a place
    assert ("library", "Public library") in by_kind  # no title: a plain word, not GD-001:...
    assert not any(s.title.startswith(("doc-", "GD-", "chat-file-")) for s in _sources())


def test_cited_sources_come_first_and_are_marked() -> None:
    sources = _sources()
    assert sources[0].kind == "chat_file" and sources[0].cited and sources[0].n == 1
    assert [s.n for s in sources] == list(range(1, len(sources) + 1))
    assert not any(s.cited for s in sources[1:])


def test_nothing_is_cited_when_the_answer_names_no_source() -> None:
    sources = _sources("Plain answer.")
    assert not any(s.cited for s in sources)
    assert sources[0].kind == "knowledge"  # packed order is kept


def test_a_copied_label_becomes_its_number() -> None:
    text = rewrite_source_tags(ANSWER, _sources())
    assert text == "These details come from the screenshot you attached [1]. Nothing else."


def test_every_label_shape_is_rewritten_and_unknown_ones_dropped() -> None:
    sources = _sources()
    for tag in ("[source=chat-file-dbd4dd91-4d3-h]", "(source: chat-file-dbd4dd91-4d3-0)",
                '[source="doc-8634af49324d0e1d46b9"]'):
        assert "source" not in rewrite_source_tags(f"Fact {tag}.", sources)
    assert rewrite_source_tags("Fact 【source=nothing-we-read】.", sources) == "Fact."


def test_the_same_marker_twice_in_a_row_is_kept_once() -> None:
    text = "Fact 【source=chat-file-dbd4dd91-4d3-h】【source=chat-file-dbd4dd91-4d3-0】."
    assert rewrite_source_tags(text, _sources(text)) == "Fact [1]."


def test_text_without_labels_is_untouched() -> None:
    plain = "A [1] that the model wrote itself, and code: x = a[source]."
    assert rewrite_source_tags(plain, _sources()) == plain


def test_a_caller_context_id_keeps_its_own_label() -> None:
    sources = answer_sources(["ticket-42"], answer="")
    assert sources[0].kind == "context" and sources[0].title == "ticket-42"


def test_a_plain_source_note_the_answer_means_is_kept() -> None:
    """Review of #593 (2026-12-21): a short note such as ``(source: WHO)`` is the answer's own
    attribution, not an internal label; only AURA's ids are dropped."""
    sources = _sources()
    for text in ("Rates rose 5% (source: WHO).", "Prices fell (Source: reuters.com).", "See [source: Eurostat]."):
        assert rewrite_source_tags(text, sources) == text
    assert rewrite_source_tags("Fact [source=chunk-12].", sources) == "Fact."
    assert rewrite_source_tags("Fact (source: 3f2a9c1e-7b4d-4c2a-9e1f-0a1b2c3d4e5f).", sources) == "Fact."
