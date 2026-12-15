"""KAN-233: the disaster-recovery docs and ``restore.sh`` say the same, complete thing about Qdrant loss."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
DR = (REPO / "docs/production/DISASTER_RECOVERY.md").read_text(encoding="utf-8")
RESTORE = (REPO / "deploy/scripts/restore.sh").read_text(encoding="utf-8")
REPORT = REPO / "docs/reports/vector-rebuild-drill-2026-12-15.md"


def test_restore_sh_no_longer_points_only_at_the_knowledge_rebuild() -> None:
    assert "rebuild_index.py --all" in RESTORE and "memory/reindex" in RESTORE
    assert "reconcile_vectors.py" in RESTORE and "DISASTER_RECOVERY.md section 7" in RESTORE


def test_the_runbook_has_the_procedure_the_drill_and_the_measured_figures() -> None:
    section = DR.split("## 7. Qdrant loss", 1)[1]
    for needle in ("rebuild_index.py --all", "vector_rebuild_drill.py", "RPO for the vector tier", "RTO for the vector tier",
                   "chunks/s", "memories/s", "Estimated embedding cost", "not on the production host"):
        assert needle in section, needle


def test_the_committed_report_is_a_pass_and_the_runbook_quotes_it_faithfully() -> None:
    report = REPORT.read_text(encoding="utf-8")
    assert "Result: **PASS**" in report and "| FAIL" not in report
    figures = {line.split("|")[1].strip(): line.split("|")[2].strip()
               for line in report.splitlines() if line.startswith("| ") and line.count("|") == 3}
    assert float(figures["knowledge_chunks_per_s"]) == 23.1 and float(figures["memories_per_s"]) == 211.8
    assert "23.1 chunks/s" in DR and "212 memories/s" in DR
    assert figures["chunks"] == "360" and figures["memories"] == "400"


def test_the_summary_table_no_longer_calls_the_rebuild_unmeasured() -> None:
    assert "Measured on a dev machine, not on the production host" in DR
    assert "was drilled and timed on 2026-12-15" in DR
