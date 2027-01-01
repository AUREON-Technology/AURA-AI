"""The knowledge graph versus the active documents: read again what the graph is missing.

A document's facts are written after its text, and a failure there is only a warning: the ingestion
the person asked for must not fail with it (``KnowledgeEngine._extract_graph``). Nothing tried again
until the document changed, so its facts stayed lost. This compares, per owner, the active document
versions with the ones the graph's current facts rest on, reads the missing ones again from their
stored chunks, and retires what an older version still says.

It uses the pipeline that ingestion uses, so a document read twice changes nothing. A document the
extractor finds nothing in looks the same as a lost one: it is read again on other nights, which is
why a run is bounded and picks another sample each day.
"""

from __future__ import annotations

import hashlib
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from ..domain.graph import source_id
from ..domain.identifiers import UserId
from ..observability.logging import get_logger
from ..ports.storage import GLOBAL_OWNER, DocumentStore, GraphStore

__all__ = ["GraphCatchUp", "GraphCatchUpReport"]

logger = get_logger("knowledge.graph_catch_up")

#: Documents read again in one run.
MAX_DOCUMENTS = 500


@dataclass(slots=True)
class GraphCatchUpReport:
    store: str = "knowledge_graph"
    repair: bool = True
    owners: int = 0
    documents: int = 0      # active documents
    missing: int = 0        # of those, without one current fact (some simply have none)
    outdated: int = 0       # of those, where an older version's facts are still current
    read_again: int = 0
    repaired: int = 0       # read again, and facts were found
    failures: int = 0
    duration_ms: float = 0.0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _document_of(chunk_id: str) -> tuple[str, int] | None:
    """``Chunk.build_id`` the other way round."""
    document, _, rest = chunk_id.rpartition(":v")
    version = rest.partition(":")[0]
    return (document, int(version)) if document and version.isdigit() else None


class GraphCatchUp:
    def __init__(
        self, *, documents: DocumentStore, graph: GraphStore, pipeline: Any, max_documents: int = MAX_DOCUMENTS,
    ) -> None:
        self._documents = documents
        self._graph = graph
        self._pipeline = pipeline
        self._max = max_documents

    async def run(self, *, repair: bool = True, today: str | None = None) -> GraphCatchUpReport:
        started = time.perf_counter()
        report = GraphCatchUpReport(repair=repair)
        today = today or datetime.now(timezone.utc).date().isoformat()
        missing: list[tuple[str, str, int, list[str]]] = []
        outdated: list[tuple[str, str, int]] = []
        for owner in await self._documents.active_owner_keys():
            report.owners += 1
            live = await self._graph.live_documents(owner_id=_owner_id(owner))
            chunks: dict[tuple[str, int], list[str]] = {}
            for chunk_id in await self._documents.active_chunk_ids(owner):
                named = _document_of(chunk_id)
                if named is not None:
                    chunks.setdefault(named, []).append(chunk_id)
            report.documents += len(chunks)
            for (document, version), ids in chunks.items():
                versions = live.get(document, frozenset())
                if version not in versions:
                    missing.append((owner, document, version, ids))
                if versions - {version}:
                    outdated.append((owner, document, version))
        report.missing, report.outdated = len(missing), len(outdated)
        if repair:
            missing.sort(key=lambda m: hashlib.sha256(f"{today}:{m[1]}".encode()).digest())
            for owner, document, version, ids in missing[:self._max]:
                await self._attempt(report, document, self._read_again(owner, document, version, ids, report))
            for owner, document, version in outdated:
                await self._attempt(report, document, self._pipeline.retire_superseded(
                    document_id=document, current_version=version, owner_id=_owner_id(owner)))
        report.duration_ms = (time.perf_counter() - started) * 1000.0
        logger.info("knowledge graph catch-up", extra=report.as_dict())
        return report

    async def _attempt(self, report: GraphCatchUpReport, document: str, work: Any) -> None:
        try:
            await work
        except Exception as exc:  # noqa: BLE001 - counted; the next run tries again
            report.failures += 1
            logger.warning("knowledge graph catch-up failed for a document",
                           extra={"document": document, "error": type(exc).__name__})

    async def _read_again(
        self, owner: str, document: str, version: int, ids: list[str], report: GraphCatchUpReport,
    ) -> None:
        chunks = sorted(await self._documents.active_chunks(ids), key=lambda c: c.index)
        if not chunks:
            return  # deleted or superseded since it was listed
        report.read_again += 1
        owner_id = _owner_id(owner)
        # The stored chunks are what survived the context guard, as at ingestion.
        found = await self._pipeline.ingest(
            document_id=document, version=version, text="\n\n".join(c.content for c in chunks), owner_id=owner_id)
        if not found.entities_accepted:
            return
        if not await self._documents.active_chunks(ids[:1]):
            # Deleted while it was being read: a deleted document must leave no facts behind.
            await self._graph.revert(source_id(document, version), owner_id=owner_id)
            return
        report.repaired += 1


def _owner_id(key: str) -> UserId | None:
    return None if key == GLOBAL_OWNER else UserId(key)
