"""Qdrant implementation of :class:`~aura_core.ports.storage.GlobalCorpusIndex` (ADR-081).

The global corpus -- public, licensed sources that every user may read -- lives in its own
collection here, and Qdrant Cloud Inference embeds it. Three rules make that safe, and each is
enforced in this file rather than trusted to the caller:

**Only global points, ever.** ``upsert_global`` refuses a point whose ``owner_id`` is not the
global sentinel before anything is sent. Users' documents never reach a store that ships text to
hosted inference; nothing that writes users' content holds this adapter, and this guard is the
second wall.

**No readable text in the payload.** The text goes to Qdrant only inside a ``Document`` for
embedding, which Qdrant does not store; the payload carries ids and scope (FSA-018), and
retrieval resolves the text from the document store as it already does off-host.

**Never recreated.** As in :class:`~aura_core.adapters.qdrant_store.QdrantVectorStore`, an
existing collection with a different shape is a ``ConflictError``, not something to fix by
deleting it.

Queries are not embedded here: the engine passes the local query vector (the same model, checked
at startup), so a user's question never leaves the host.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any

from ..domain.errors import (
    ConfigurationError,
    ConflictError,
    DependencyUnavailableError,
    InferenceUnavailableError,
    ValidationError,
)
from ..domain.knowledge import IndexIdentity
from ..ports.storage import GLOBAL_OWNER, GlobalPoint
from .qdrant_store import _filter_conditions, _point_id

logger = logging.getLogger(__name__)

__all__ = ["DENSE", "LEXICAL", "QdrantGlobalCorpus"]

#: Named vectors of the global collection.
DENSE = "dense"
LEXICAL = "lexical"


def _unavailable(message: str, **details: Any) -> DependencyUnavailableError:
    return DependencyUnavailableError(
        message, dependency="qdrant", details=details or None
    )


def require_global(point: GlobalPoint) -> None:
    """Refuse anything but the global sentinel as the owner -- the guard this module exists for."""
    owner = point.payload.get("owner_id")
    if owner != GLOBAL_OWNER:
        raise ValidationError(
            "only global-corpus points may be written to the hosted-inference collection",
            details={"point": point.id, "owner_present": bool(owner)},
        )


class QdrantGlobalCorpus:
    """The global collection on Qdrant Cloud, embedded by Cloud Inference."""

    def __init__(
        self,
        url: str,
        *,
        model: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        if not url:
            raise ConfigurationError(
                "AURA_GLOBAL_CORPUS_INFERENCE=cloud requires AURA_QDRANT_URL",
                details={"setting": "AURA_QDRANT_URL"},
            )
        self._url = url
        self._model = model
        self._api_key = api_key or None
        self._timeout = timeout_s
        self._client: Any = None

    @property
    def model(self) -> str:
        return self._model

    def _get_client(self) -> Any:
        """Built on first use, with ``cloud_inference=True`` so a ``Document`` is embedded by the
        cluster rather than by a local fastembed install."""
        if self._client is None:
            from qdrant_client import AsyncQdrantClient

            self._client = AsyncQdrantClient(
                url=self._url,
                api_key=self._api_key,
                timeout=int(self._timeout),
                port=6333,
                prefer_grpc=False,
                check_compatibility=False,
                cloud_inference=True,
            )
        return self._client

    # -- lifecycle ----------------------------------------------------------------------

    async def ensure_global_index(self, identity: IndexIdentity) -> None:
        from qdrant_client import models as qmodels

        client = self._get_client()
        name = identity.physical_name
        try:
            exists = bool(await client.collection_exists(name))
        except Exception as exc:
            raise _unavailable(
                f"could not check index {name!r}: {exc}", index=name
            ) from exc

        if exists:
            info = await client.get_collection(name)
            dense, sparse = self._describe(info)
            if dense is None or dense != identity.dimension or not sparse:
                raise ConflictError(
                    f"index {name!r} exists with another shape (dense={dense}, "
                    f"lexical={'yes' if sparse else 'no'}); expected {DENSE!r} of "
                    f"{identity.dimension} and a {LEXICAL!r} sparse vector. Refusing to alter it.",
                    details={"index": name, "dense": dense, "lexical": sparse},
                )
        else:
            try:
                await client.create_collection(
                    collection_name=name,
                    vectors_config={
                        DENSE: qmodels.VectorParams(
                            size=identity.dimension, distance=qmodels.Distance.COSINE
                        )
                    },
                    sparse_vectors_config={
                        LEXICAL: qmodels.SparseVectorParams(
                            modifier=qmodels.Modifier.IDF
                        )
                    },
                )
            except Exception as exc:
                if await client.collection_exists(name):
                    logger.info("global index %s was created concurrently", name)
                else:
                    raise _unavailable(
                        f"could not create index {name!r}: {exc}", index=name
                    ) from exc

        for field in ("owner_id", "document_id", "kind"):
            try:
                await client.create_payload_index(
                    collection_name=name,
                    field_name=field,
                    field_schema=qmodels.PayloadSchemaType.KEYWORD,
                )
            except (
                Exception  # noqa: BLE001
            ) as exc:  # pragma: no cover - already-exists is the common case
                logger.debug("payload index %s on %s: %s", field, name, exc)

    @staticmethod
    def _describe(info: Any) -> tuple[int | None, bool]:
        """(size of the ``dense`` vector, whether ``lexical`` exists) from a collection info."""
        try:
            params = info.config.params
        except AttributeError:
            return None, False
        vectors = getattr(params, "vectors", None)
        dense = None
        if isinstance(vectors, Mapping) and DENSE in vectors:
            dense = getattr(vectors[DENSE], "size", None)
        sparse_config = getattr(params, "sparse_vectors", None) or {}
        return dense, isinstance(sparse_config, Mapping) and LEXICAL in sparse_config

    # -- writes -------------------------------------------------------------------------

    async def upsert_global(
        self, identity: IndexIdentity, points: Sequence[GlobalPoint]
    ) -> int:
        if not points:
            return 0
        from qdrant_client import models as qmodels

        hosted = False
        structs = []
        for point in points:
            require_global(point)
            if point.vector is not None and len(point.vector) != identity.dimension:
                raise ConflictError(
                    f"point {point.id!r} has {len(point.vector)} dimensions but index "
                    f"{identity.physical_name!r} expects {identity.dimension}",
                    details={"point": point.id, "expected": identity.dimension},
                )
            payload = {
                k: v
                for k, v in point.payload.items()
                if k not in ("content", "heading_path")
            }
            payload["_point_key"] = point.id
            if point.vector is None:
                hosted = True
                dense: Any = qmodels.Document(text=point.text, model=self._model)
            else:
                dense = list(point.vector)
            vector: dict[str, Any] = {DENSE: dense}
            indices, values = point.sparse
            if indices:
                vector[LEXICAL] = qmodels.SparseVector(
                    indices=list(indices), values=list(values)
                )
            structs.append(
                qmodels.PointStruct(
                    id=_point_id(point.id), vector=vector, payload=payload
                )
            )

        try:
            await self._get_client().upsert(
                collection_name=identity.physical_name, points=structs, wait=True
            )
        except Exception as exc:
            # A batch that asked the cluster to embed fails as "inference unavailable" whatever
            # the cause: the caller retries it with local vectors, and if Qdrant itself is down
            # that retry raises the plain dependency error.
            if hosted:
                raise InferenceUnavailableError(
                    f"hosted inference could not embed a batch for {identity.physical_name!r}: "
                    f"{type(exc).__name__}",
                    dependency="qdrant-inference",
                    details={"index": identity.physical_name, "points": len(points)},
                ) from exc
            raise _unavailable(
                f"could not upsert into {identity.physical_name!r}: {exc}",
                index=identity.physical_name,
                points=len(points),
            ) from exc
        return len(points)

    async def delete_global(
        self, identity: IndexIdentity, *, point_ids: Sequence[str]
    ) -> int:
        if not point_ids:
            return 0
        from qdrant_client import models as qmodels

        try:
            await self._get_client().delete(
                collection_name=identity.physical_name,
                points_selector=qmodels.PointIdsList(
                    points=[_point_id(pid) for pid in point_ids]
                ),
                wait=True,
            )
        except Exception as exc:
            if "not found" in str(exc).lower() or "doesn't exist" in str(exc).lower():
                return 0
            raise _unavailable(
                f"could not delete from {identity.physical_name!r}: {exc}"
            ) from exc
        return len(point_ids)

    # -- reads --------------------------------------------------------------------------

    async def search_global(
        self,
        identity: IndexIdentity,
        *,
        vector: Sequence[float] | None,
        sparse: tuple[Sequence[int], Sequence[float]] | None,
        limit: int,
        filters: Mapping[str, Any] | None = None,
    ) -> tuple[list[tuple[str, float, Mapping[str, Any]]], list[tuple[str, float]]]:
        from qdrant_client import models as qmodels

        if vector is not None and len(vector) != identity.dimension:
            raise ConflictError(
                f"query vector has {len(vector)} dimensions but index "
                f"{identity.physical_name!r} expects {identity.dimension}",
                details={"expected": identity.dimension, "got": len(vector)},
            )
        # The global sentinel is in the filter even here, where nothing else should exist: a
        # point that somehow lacks it stays invisible rather than public (CB-11).
        conditions = _filter_conditions(filters) + [
            qmodels.FieldCondition(
                key="owner_id", match=qmodels.MatchValue(value=GLOBAL_OWNER)
            )
        ]
        query_filter = qmodels.Filter(must=conditions)

        requests: list[Any] = []
        kinds: list[str] = []
        if vector is not None:
            requests.append(
                qmodels.QueryRequest(
                    query=list(vector),
                    using=DENSE,
                    limit=limit,
                    filter=query_filter,
                    with_payload=True,
                )
            )
            kinds.append(DENSE)
        if sparse is not None and sparse[0]:
            requests.append(
                qmodels.QueryRequest(
                    query=qmodels.SparseVector(
                        indices=list(sparse[0]), values=list(sparse[1])
                    ),
                    using=LEXICAL,
                    limit=limit,
                    filter=query_filter,
                    with_payload=["_point_key"],
                )
            )
            kinds.append(LEXICAL)
        if not requests:
            return [], []

        last_exc: Exception | None = None
        for attempt in range(2):
            if attempt:
                await asyncio.sleep(0.5)
            try:
                responses = await self._get_client().query_batch_points(
                    collection_name=identity.physical_name, requests=requests
                )
                break
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
        else:
            raise _unavailable(
                f"could not search {identity.physical_name!r}: {last_exc}",
                index=identity.physical_name,
            ) from last_exc

        dense_hits: list[tuple[str, float, Mapping[str, Any]]] = []
        sparse_hits: list[tuple[str, float]] = []
        for kind, response in zip(kinds, responses):
            for scored in getattr(response, "points", response) or []:
                payload = dict(scored.payload or {})
                key = payload.pop("_point_key", None) or str(scored.id)
                if kind == DENSE:
                    dense_hits.append((key, float(scored.score), payload))
                else:
                    sparse_hits.append((key, float(scored.score)))
        return dense_hits, sparse_hits

    async def count_global(self, identity: IndexIdentity) -> int:
        try:
            if not await self._get_client().collection_exists(identity.physical_name):
                return 0
            response = await self._get_client().count(
                collection_name=identity.physical_name, exact=True
            )
        except Exception as exc:
            raise _unavailable(
                f"could not count {identity.physical_name!r}: {exc}"
            ) from exc
        return int(getattr(response, "count", 0))

    async def scan_global(
        self, identity: IndexIdentity, *, batch_size: int = 1000
    ) -> AsyncIterator[list[str]]:
        offset = None
        while True:
            try:
                points, offset = await self._get_client().scroll(
                    collection_name=identity.physical_name,
                    limit=batch_size,
                    offset=offset,
                    with_payload=["_point_key"],
                    with_vectors=False,
                )
            except Exception as exc:
                if (
                    "not found" in str(exc).lower()
                    or "doesn't exist" in str(exc).lower()
                ):
                    return
                raise _unavailable(
                    f"could not scan {identity.physical_name!r}: {exc}"
                ) from exc
            batch = [str((p.payload or {}).get("_point_key") or p.id) for p in points]
            if batch:
                yield batch
            if offset is None:
                return

    async def ping(self) -> bool:
        try:
            await self._get_client().get_collections()
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("qdrant (global corpus) ping failed: %s", type(exc).__name__)
            return False

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.close()
            except Exception as exc:  # pragma: no cover - shutdown path  # noqa: BLE001
                logger.debug("qdrant global close: %s", exc)
            finally:
                self._client = None
