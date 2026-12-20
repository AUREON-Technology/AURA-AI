"""Celery pool processes do not copy the whole corpus into a BM25 index at startup (2026-12-20).

Every prefork child builds its own container. With an eager ``rebuild_lexical_index`` each held a
full copy of every chunk, and four of them filled aura-worker's 2 GB. Shards load on first search
(``KnowledgeEngine._converge_lexical``), so the worker skips the eager copy; the gateway keeps it.
"""

from __future__ import annotations

import inspect

import tasks
from aura_core.container import Container


def test_startup_rebuilds_the_lexical_index_only_when_asked() -> None:
    source = inspect.getsource(Container.startup)
    assert "eager_lexical_index: bool = True" in source
    assert "hybrid_enabled and eager_lexical_index" in source


def test_celery_workers_start_without_the_eager_copy() -> None:
    source = inspect.getsource(tasks._ensure_worker_container)
    assert "startup(eager_lexical_index=False)" in source
