"""In-memory store of the console's minimum app builds (local runs and tests)."""

from __future__ import annotations

from ..domain.client_updates import ClientMinBuild

__all__ = ["InMemoryClientMinBuildStore"]


class InMemoryClientMinBuildStore:
    def __init__(self) -> None:
        self._rows: dict[str, ClientMinBuild] = {}

    async def list_all(self) -> list[ClientMinBuild]:
        return sorted(self._rows.values(), key=lambda r: r.platform)

    async def put(self, row: ClientMinBuild) -> None:
        self._rows[row.platform] = row

    async def delete(self, platform: str) -> bool:
        return self._rows.pop(platform, None) is not None
