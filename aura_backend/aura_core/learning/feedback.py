"""Feedback persistence port (ADR-008 Loop B).

``/api/v3/feedback`` used to increment a metric and drop the row. This port is
the store those rows go into; the in-memory adapter is the test substrate, and
Postgres is selected when the document or memory backend is postgres.

A person's rated chat is theirs: they can list it, and account erasure strips it.
Across people the store answers counts only (:class:`RatingCounts`). It offers no
feed of prompts and answers, because those are people's content and AURA does not
train on it (``docs/plans/own-egyptian-model_plan.md``).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Protocol, Sequence, runtime_checkable

from ..domain.identifiers import UserId
from .curation import FeedbackRecord

__all__ = ["ERASED_OWNER", "FeedbackStore", "InMemoryFeedbackStore", "RatingCounts"]

#: Stars out of five: 4 and 5 are a good rating, 1 and 2 a bad one, 3 is neither.
GOOD_FROM = 4
BAD_UP_TO = 2


@dataclass(frozen=True, slots=True)
class RatingCounts:
    """How answers were rated, everyone together. Numbers only: no text, no owner."""

    good: int = 0
    bad: int = 0
    total: int = 0

    def as_dict(self) -> dict[str, int]:
        return {"good": self.good, "bad": self.bad, "total": self.total}


@runtime_checkable
class FeedbackStore(Protocol):
    async def put(self, record: FeedbackRecord, *, owner_id: UserId) -> None:
        """Persist one rated turn. ``owner_id`` is the tenant; never omitted."""
        ...

    async def list_for_owner(
        self, owner_id: UserId, *, limit: int = 200
    ) -> Sequence[FeedbackRecord]:
        """Return this owner's rows only. There is no unscoped list: across people, only counts."""
        ...

    async def rating_counts(self, *, since: datetime) -> RatingCounts:
        """How many answers were rated good and bad since ``since``. Reads no chat text."""
        ...

    async def deidentify_owner(self, owner_id: UserId) -> int:
        """Account erasure (owner decision D-3, finding ST-003): keep each of the owner's rows'
        rating and timestamp, and remove everything that is their text or links back to them --
        prompt, response, correction, comment, turn id and the owner itself (replaced by
        :data:`ERASED_OWNER`, the same for everyone, so erased ratings cannot be grouped by person).
        Returns how many rows were de-identified."""
        ...


#: The owner an erased person's feedback rows carry afterwards: one value for everyone (D-3).
ERASED_OWNER = "erased"


class InMemoryFeedbackStore:
    def __init__(self) -> None:
        self._records: dict[tuple[str, str], FeedbackRecord] = {}
        self._lock = asyncio.Lock()

    async def put(self, record: FeedbackRecord, *, owner_id: UserId) -> None:
        owner = owner_id.value
        stored = replace(record, user_ref=record.user_ref or owner)
        async with self._lock:
            self._records[(owner, stored.id)] = stored

    async def list_for_owner(
        self, owner_id: UserId, *, limit: int = 200
    ) -> list[FeedbackRecord]:
        owner = owner_id.value
        matches = [r for (o, _), r in self._records.items() if o == owner]
        matches.sort(key=lambda r: r.created_at, reverse=True)
        return matches[:limit]

    async def deidentify_owner(self, owner_id: UserId) -> int:
        owner = owner_id.value
        async with self._lock:
            keys = [key for key in self._records if key[0] == owner]
            for key in keys:
                record = self._records.pop(key)
                self._records[(ERASED_OWNER, record.id)] = replace(
                    record, prompt="", response="", correction=None, user_ref=ERASED_OWNER,
                    model="", agent="", metadata={},
                )
        return len(keys)

    async def rating_counts(self, *, since: datetime) -> RatingCounts:
        ratings = [
            r.rating for r in self._records.values()
            if r.rating is not None and r.created_at >= since
        ]
        return RatingCounts(
            good=sum(r >= GOOD_FROM for r in ratings),
            bad=sum(r <= BAD_UP_TO for r in ratings),
            total=len(ratings),
        )
