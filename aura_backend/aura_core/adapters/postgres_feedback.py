"""Postgres adapter for the feedback store (ADR-008 Loop B).

A separate module from ``postgres_store.py`` so that file does not keep growing.
Shares ``PostgresPool`` with the document and memory stores when the container
wires one.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from ..domain.errors import DependencyUnavailableError
from ..domain.identifiers import UserId
from ..learning.curation import FeedbackRecord
from ..learning.feedback import BAD_UP_TO, ERASED_OWNER, GOOD_FROM, RatingCounts
from .postgres_store import PostgresPool

logger = logging.getLogger(__name__)

__all__ = ["PostgresFeedbackStore"]


def _unavailable(message: str, **details: Any) -> DependencyUnavailableError:
    return DependencyUnavailableError(message, dependency="postgres", details=details or None)


def _utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


class PostgresFeedbackStore:
    def __init__(self, url: str, *, pool: PostgresPool | None = None) -> None:
        self._pool = pool or PostgresPool(url)

    async def put(self, record: FeedbackRecord, *, owner_id: UserId) -> None:
        pool = await self._pool._get_pool()
        turn_id = str(record.metadata.get("turn_id") or "")
        comment = str(record.metadata.get("comment") or "") or None
        try:
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    INSERT INTO aura_feedback (
                        id, owner_id, turn_id, rating, correction, comment,
                        prompt, response, created_at
                    ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9)
                    ON CONFLICT (id) DO UPDATE SET
                        rating = EXCLUDED.rating,
                        correction = EXCLUDED.correction,
                        comment = EXCLUDED.comment,
                        prompt = EXCLUDED.prompt,
                        response = EXCLUDED.response
                    """,
                    record.id,
                    owner_id.value,
                    turn_id,
                    record.rating,
                    record.correction,
                    comment,
                    record.prompt,
                    record.response,
                    record.created_at,
                )
        except Exception as exc:
            raise _unavailable(
                f"could not write feedback {record.id!r}: {exc}", feedback=record.id
            ) from exc

    async def list_for_owner(
        self, owner_id: UserId, *, limit: int = 200
    ) -> Sequence[FeedbackRecord]:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                rows = await conn.fetch(
                    """
                    SELECT id, owner_id, turn_id, rating, correction, comment,
                           prompt, response, created_at
                    FROM aura_feedback
                    WHERE owner_id = $1
                    ORDER BY created_at DESC
                    LIMIT $2
                    """,
                    owner_id.value,
                    limit,
                )
        except Exception as exc:
            raise _unavailable(f"could not list feedback: {exc}") from exc
        return [self._record(row) for row in rows]

    async def deidentify_owner(self, owner_id: UserId) -> int:
        """Erasure (D-3, ST-003): keep rating and created_at; blank the text, the turn link and the
        owner (``ERASED_OWNER`` for everyone). One statement, so a row is never half-cleared."""
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                status = await conn.execute(
                    """
                    UPDATE aura_feedback
                    SET owner_id = $2, turn_id = '', prompt = '', response = '',
                        correction = NULL, comment = NULL
                    WHERE owner_id = $1
                    """,
                    owner_id.value,
                    ERASED_OWNER,
                )
        except Exception as exc:
            raise _unavailable(f"could not de-identify feedback: {exc}") from exc
        try:
            return int(str(status).rsplit(" ", 1)[-1])
        except ValueError:
            return 0

    async def rating_counts(self, *, since: datetime) -> RatingCounts:
        pool = await self._pool._get_pool()
        try:
            async with pool.acquire() as conn:
                row = await conn.fetchrow(
                    """
                    SELECT COUNT(*) FILTER (WHERE rating >= $2) AS good,
                           COUNT(*) FILTER (WHERE rating <= $3) AS bad,
                           COUNT(rating) AS total
                    FROM aura_feedback
                    WHERE created_at >= $1
                    """,
                    since,
                    GOOD_FROM,
                    BAD_UP_TO,
                )
        except Exception as exc:
            raise _unavailable(f"could not count ratings: {exc}") from exc
        return RatingCounts(good=int(row["good"]), bad=int(row["bad"]), total=int(row["total"]))

    @staticmethod
    def _record(row: Mapping[str, Any]) -> FeedbackRecord:
        return FeedbackRecord(
            id=row["id"],
            prompt=row["prompt"] or "",
            response=row["response"] or "",
            rating=row["rating"],
            correction=row["correction"],
            user_ref=row["owner_id"] or "",
            created_at=_utc(row["created_at"]) or datetime.now(timezone.utc),
            metadata={
                "turn_id": row["turn_id"] or "",
                "comment": row["comment"] or "",
            },
        )
