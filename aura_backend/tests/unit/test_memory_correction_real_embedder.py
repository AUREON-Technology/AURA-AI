"""Audit B4, against a real embedder: "manager is Sara" then "manager is Omar" recalls "Omar".

Opt-in, because it loads a sentence-transformers model (the default suite needs no model):

    AURA_TEST_REAL_EMBEDDER=1 pytest tests/unit/test_memory_correction_real_embedder.py

``1`` uses the production model, ``intfloat/multilingual-e5-small`` (downloaded from the Hub on first
use, about 470 MB). Any other value is taken as a model name, e.g.
``AURA_TEST_REAL_EMBEDDER=sentence-transformers/all-MiniLM-L6-v2``.

What the real model showed (e5-small, 2026-11-30), and why a correction must be explicit:

    corrections  manager Sara/Omar 0.899, Cairo/Alexandria 0.907, salary 0.934, phone 0.940
    additions    tea/coffee 0.908, sister/brother 0.866, Arabic/English 0.897, peanuts/shellfish 0.922

The two ranges overlap, and neither reaches the 0.94 duplicate threshold reliably, so only an
explicit ``corrects_subject`` can supersede. The additive pairs are the negative control.
"""

from __future__ import annotations

import os

import pytest

from aura_core.adapters import InMemoryMemoryStore, InMemoryVectorStore
from aura_core.domain.identifiers import UserId
from aura_core.domain.memory import MemoryQuery
from aura_core.llm.embeddings import SentenceTransformerProvider
from aura_core.memory import MemoryEngine

_OPT_IN = os.environ.get("AURA_TEST_REAL_EMBEDDER", "")
pytestmark = pytest.mark.skipif(
    not _OPT_IN, reason="AURA_TEST_REAL_EMBEDDER not set (opt-in: loads a real embedding model)"
)

TOOL = "tool:remember_fact:c1"
USER = UserId("real-embedder-user")


def _model() -> str:
    return "intfloat/multilingual-e5-small" if _OPT_IN == "1" else _OPT_IN


@pytest.fixture(scope="module")
def embedder() -> SentenceTransformerProvider:
    model = _model()
    e5 = "e5" in model.lower()
    return SentenceTransformerProvider(
        model=model, dimension=384,
        query_prefix="query: " if e5 else "", document_prefix="passage: " if e5 else "",
    )


@pytest.fixture
def engine(embedder, clock) -> MemoryEngine:
    return MemoryEngine(
        store=InMemoryMemoryStore(), vectors=InMemoryVectorStore(), embedder=embedder,
        index_alias="real_embedder_test", clock=clock,
    )


async def _recall(engine, text: str) -> list[str]:
    hits = await engine.recall(MemoryQuery(owner_id=USER, text=text, limit=10))
    return [h.record.content for h in hits]


async def test_manager_is_sara_then_omar_recalls_omar(engine) -> None:
    sara = await engine.remember(owner_id=USER, content="The user's manager is Sara",
                                 subject="manager", source=TOOL)
    omar = await engine.remember(owner_id=USER, content="The user's manager is Omar",
                                 subject="manager", source=TOOL, corrects_subject=True)

    assert (await engine._store.get(sara.id)).superseded_by == omar.id, "the stale fact stayed active"
    assert await _recall(engine, "who is my manager?") == ["The user's manager is Omar"]


async def test_an_additional_fact_is_not_mistaken_for_a_correction(engine) -> None:
    await engine.remember(owner_id=USER, content="The user likes tea", subject="drinks", source=TOOL)
    await engine.remember(owner_id=USER, content="The user likes coffee", subject="drinks",
                          source=TOOL)
    recalled = await _recall(engine, "what does the user like to drink?")
    assert {"The user likes tea", "The user likes coffee"} <= set(recalled)


async def test_arabic_correction(engine) -> None:
    await engine.remember(owner_id=USER, content="مدير المستخدم هو سارة", subject="المدير", source=TOOL)
    await engine.remember(owner_id=USER, content="مدير المستخدم هو عمر", subject="المدير",
                          source=TOOL, corrects_subject=True)
    assert await _recall(engine, "من هو مديري؟") == ["مدير المستخدم هو عمر"]


async def test_without_saying_so_a_correction_is_not_guessed(engine) -> None:
    """The reason the flag exists: with no signal, both records stay (nothing is silently deleted)."""
    await engine.remember(owner_id=USER, content="The user's manager is Sara", subject="manager", source=TOOL)
    await engine.remember(owner_id=USER, content="The user's manager is Omar", subject="manager", source=TOOL)
    active = await engine._store.list_for_owner(USER)
    assert len([r for r in active if r.is_active]) == 2
