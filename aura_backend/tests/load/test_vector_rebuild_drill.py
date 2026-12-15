"""KAN-233: with every vector gone, both collections rebuild from Postgres and retrieval/recall work again.

Opt-in (``-m load``); skips unless ``AURA_TEST_DATABASE_URL`` names a superuser DSN. The drill itself is
``scripts/vector_rebuild_drill.py``; this runs it with the hash embedder (fast, deterministic) at a small
size and requires every check to pass. The committed report uses the production embedder.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.load

_URL = os.environ.get("AURA_TEST_DATABASE_URL", "")
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))


async def test_both_collections_rebuild_from_postgres_after_a_total_qdrant_loss(tmp_path) -> None:
    if not _URL:
        pytest.skip("AURA_TEST_DATABASE_URL is not set")
    import vector_rebuild_drill

    report = tmp_path / "report.md"
    args = argparse.Namespace(admin_url=_URL, documents=12, memories=30, price_per_million_tokens=0.0,
                              report=str(report))
    status = await vector_rebuild_drill.drill(args)

    text = report.read_text(encoding="utf-8")
    assert status == 0, text
    assert "FAIL" not in text
    for line in ("retrieval and recall find nothing", "knowledge rebuilt from Postgres and promoted",
                 "memory re-embedded from Postgres and published", "reconciler finds no drift"):
        assert line in text
