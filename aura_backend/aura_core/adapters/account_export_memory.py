"""In-memory ``SyncedAccountReader``: the synced tables only exist in Postgres, so a deployment on
the in-memory substrate has none to read. Tests seed ``rows`` / ``accounts`` directly."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

__all__ = ["InMemorySyncedAccountReader"]


class InMemorySyncedAccountReader:
    def __init__(self) -> None:
        self.rows: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.accounts: dict[str, dict[str, Any]] = {}

    async def read_page(
        self, owner_subject: str, table: str, *, after: str | None, limit: int,
    ) -> tuple[Sequence[Mapping[str, Any]], str | None]:
        ordered = sorted(self.rows.get((owner_subject, table), []), key=lambda r: str(r["id"]))
        remaining = [r for r in ordered if after is None or str(r["id"]) > after]
        page = remaining[:limit]
        return page, (str(page[-1]["id"]) if len(remaining) > limit else None)

    async def account(self, owner_subject: str) -> Mapping[str, Any] | None:
        return self.accounts.get(owner_subject)
