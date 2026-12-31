"""Digest-addressed curated dataset storage (ADR-008 Loop B).

An approval binds to a content digest; the dataset must still be there when a
human later launches training. In-memory for tests; filesystem + metadata for
production (volume-mounted path).

**Only the team's own examples are stored** (``docs/plans/own-egyptian-model_plan.md``): every
example names its author and licence, and the metadata file says ``"source": "team"``. Until
2026-12-31 the console's Learning page wrote rated chats here. Those files carry no ``source``, are
never read again, and :meth:`FileDatasetStore.remove_rated_chat_files` deletes them.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from ..domain.errors import NotFoundError, ValidationError
from .curation import CuratedExample, DatasetCurator, DatasetStatistics

__all__ = [
    "StoredDataset",
    "DatasetStore",
    "InMemoryDatasetStore",
    "FileDatasetStore",
    "TEAM_SOURCE",
]

#: Where a stored dataset came from. The only source there is.
TEAM_SOURCE = "team"

#: The two files this store writes per dataset, named by :func:`..curation.dataset_digest`.
_DATASET_FILE = re.compile(r"(?P<digest>[0-9a-f]{32})\.(?:jsonl|meta\.json)")


def _require_provenance(dataset: "StoredDataset") -> None:
    unnamed = [e.source_id for e in dataset.examples if not (e.author and e.licence)]
    if unnamed or not dataset.examples:
        raise ValidationError(
            "a training dataset needs examples that each name an author and a licence",
            details={"examples": len(dataset.examples), "unnamed": len(unnamed)},
        )


@dataclass(frozen=True, slots=True)
class StoredDataset:
    digest: str
    examples: tuple[CuratedExample, ...]
    statistics: DatasetStatistics
    format: str = "chatml"
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    base_model: str = ""
    jsonl: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "digest": self.digest,
            "source": TEAM_SOURCE,
            "example_count": len(self.examples),
            "statistics": self.statistics.as_dict(),
            "format": self.format,
            "created_at": self.created_at.isoformat(),
            "base_model": self.base_model,
        }


@runtime_checkable
class DatasetStore(Protocol):
    async def put(self, dataset: StoredDataset) -> None:
        ...

    async def get(self, digest: str) -> StoredDataset | None:
        ...

    async def export(self, digest: str, *, fmt: str | None = None) -> str:
        ...


class InMemoryDatasetStore:
    def __init__(self) -> None:
        self._datasets: dict[str, StoredDataset] = {}

    async def put(self, dataset: StoredDataset) -> None:
        _require_provenance(dataset)
        self._datasets[dataset.digest] = dataset

    async def get(self, digest: str) -> StoredDataset | None:
        return self._datasets.get(digest)

    async def export(self, digest: str, *, fmt: str | None = None) -> str:
        dataset = self._datasets.get(digest)
        if dataset is None:
            raise NotFoundError(f"unknown dataset digest {digest!r}")
        if fmt is None or fmt == dataset.format:
            return dataset.jsonl
        return DatasetCurator.export(list(dataset.examples), fmt=fmt)


class FileDatasetStore:
    """Persist JSONL under ``root/{digest}.jsonl`` plus a sidecar metadata file.

    Construction is side-effect free: the root directory is created on first write, matching
    the lazy-adapter contract (``Container.__init__`` must not require a writable production
    path such as ``/var/lib/aura/datasets``).
    """

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)

    def _ensure_root(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)

    def _jsonl_path(self, digest: str) -> Path:
        return self._root / f"{digest}.jsonl"

    def _meta_path(self, digest: str) -> Path:
        return self._root / f"{digest}.meta.json"

    @staticmethod
    def _write(path: Path, text: str) -> None:
        """Whole or not at all, so no reader takes a half-written file for one without a source."""
        partial = path.with_name(f"{path.name}.{os.getpid()}.part")
        partial.write_text(text, encoding="utf-8")
        partial.replace(path)

    def _is_team_dataset(self, digest: str) -> bool:
        try:
            meta = json.loads(self._meta_path(digest).read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            return False
        return isinstance(meta, dict) and meta.get("source") == TEAM_SOURCE

    def remove_rated_chat_files(self) -> int:
        """Delete the training files made from people's rated chats, and return how many went.

        A file is deleted only when it carries this store's own name (a 32-character digest, then
        ``.jsonl`` or ``.meta.json``), is a regular file directly in this directory, and its
        metadata does not say ``"source": "team"``. Nothing else in the directory is touched, and
        the ratings themselves live in the database, which this never reaches.
        """
        if not self._root.is_dir():
            return 0
        removed = 0
        for path in sorted(self._root.iterdir()):
            match = _DATASET_FILE.fullmatch(path.name)
            if match is None or path.is_symlink() or not path.is_file():
                continue
            if self._is_team_dataset(match["digest"]):
                continue
            path.unlink(missing_ok=True)
            removed += 1
        return removed

    async def put(self, dataset: StoredDataset) -> None:
        _require_provenance(dataset)
        self._ensure_root()
        meta = {
            "digest": dataset.digest,
            "source": TEAM_SOURCE,
            "format": dataset.format,
            "created_at": dataset.created_at.isoformat(),
            "base_model": dataset.base_model,
            "statistics": dataset.statistics.as_dict(),
            "examples": [
                {
                    "prompt": e.prompt,
                    "completion": e.completion,
                    "source_id": e.source_id,
                    "author": e.author,
                    "licence": e.licence,
                    "weight": e.weight,
                    "agent": e.agent,
                }
                for e in dataset.examples
            ],
        }
        # The metadata first: it is what says the rows are the team's.
        self._write(self._meta_path(dataset.digest), json.dumps(meta, ensure_ascii=False))
        self._write(self._jsonl_path(dataset.digest), dataset.jsonl)

    async def get(self, digest: str) -> StoredDataset | None:
        meta_path = self._meta_path(digest)
        jsonl_path = self._jsonl_path(digest)
        if not jsonl_path.exists() or not self._is_team_dataset(digest):
            return None
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        examples = tuple(
            CuratedExample(
                prompt=row["prompt"],
                completion=row["completion"],
                source_id=row["source_id"],
                author=row.get("author", ""),
                licence=row.get("licence", ""),
                weight=float(row.get("weight", 1.0)),
                agent=row.get("agent", ""),
            )
            for row in meta.get("examples", [])
        )
        stats_raw = meta.get("statistics") or {}
        rejected = stats_raw.get("rejected") or {}
        statistics = DatasetStatistics(
            total_candidates=int(stats_raw.get("total_candidates", 0)),
            accepted=int(stats_raw.get("accepted", 0)),
            rejected_no_provenance=int(rejected.get("no_author_or_licence", 0)),
            rejected_duplicate=int(rejected.get("duplicate", 0)),
            rejected_pii=int(rejected.get("pii_or_secret", 0)),
            rejected_degenerate=int(rejected.get("degenerate", 0)),
            rejected_short=int(rejected.get("too_short", 0)),
            distinct_authors=int(stats_raw.get("distinct_authors", 0)),
            mean_prompt_chars=float(stats_raw.get("mean_prompt_chars", 0.0)),
            mean_completion_chars=float(stats_raw.get("mean_completion_chars", 0.0)),
            agent_distribution=dict(stats_raw.get("agent_distribution") or {}),
        )
        created = meta.get("created_at")
        return StoredDataset(
            digest=digest,
            examples=examples,
            statistics=statistics,
            format=meta.get("format", "chatml"),
            created_at=(
                datetime.fromisoformat(created)
                if isinstance(created, str)
                else datetime.now(timezone.utc)
            ),
            base_model=meta.get("base_model", ""),
            jsonl=jsonl_path.read_text(encoding="utf-8"),
        )

    async def export(self, digest: str, *, fmt: str | None = None) -> str:
        dataset = await self.get(digest)
        if dataset is None:
            raise NotFoundError(f"unknown dataset digest {digest!r}")
        if fmt is None or fmt == dataset.format:
            return dataset.jsonl
        return DatasetCurator.export(list(dataset.examples), fmt=fmt)
