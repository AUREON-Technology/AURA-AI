"""Skills found online, from the GitHub sources the operator listed (``AURA_SKILL_SOURCES``, ADR-076).

Each source is ``owner/repo`` or ``owner/repo/path``: a public repository, read without a token.
Nothing else is searched, and nothing outside ``api.github.com`` is contacted.

* :meth:`index` lists the ``SKILL.md`` files under each source's path through the git trees API
  (one call per source) and keeps the list for an hour.
* :meth:`fetch` reads **one** ``SKILL.md`` that the index listed, as raw text, and refuses one over
  64 KiB before and after reading it. Scripts, other files and links a skill mentions are never
  fetched; nothing fetched here is run.

``httpx`` is imported lazily, so building the adapter never makes a network call.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any, Callable, Sequence
from urllib.parse import quote

from ..domain.skills import MAX_SKILL_BODY_BYTES
from ..ports.skills import SkillSourceEntry

__all__ = ["GitHubSkillSource", "parse_skill_sources"]

_PART = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")
#: Listed sources are capped: each costs one API call per hour, unauthenticated (60 an hour).
MAX_SOURCES = 10
MAX_ENTRIES_PER_SOURCE = 500


def parse_skill_sources(raw: Sequence[str]) -> tuple[tuple[str, str, str], ...]:
    """``owner/repo[/path]`` entries as ``(owner, repo, path)``. An entry that is not one is refused
    with ``ValueError`` (a typo should stop the deploy, not quietly search nothing)."""
    out: list[tuple[str, str, str]] = []
    for entry in raw:
        parts = [p for p in entry.strip().strip("/").split("/") if p]
        if len(parts) < 2 or not all(_PART.match(p) and p not in (".", "..") for p in parts):
            raise ValueError(f"AURA_SKILL_SOURCES entry {entry!r} is not owner/repo or owner/repo/path")
        out.append((parts[0], parts[1], "/".join(parts[2:])))
    if len(out) > MAX_SOURCES:
        raise ValueError(f"AURA_SKILL_SOURCES lists at most {MAX_SOURCES} sources")
    return tuple(out)


class GitHubSkillSource:
    def __init__(
        self,
        sources: Sequence[tuple[str, str, str]],
        *,
        base_url: str = "https://api.github.com",
        timeout_s: float = 8.0,
        cache_s: float = 3600.0,
        transport: Any = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._sources = tuple(sources)
        self._base_url = base_url.rstrip("/")
        self._timeout_s = timeout_s
        self._cache_s = cache_s
        #: An ``httpx`` transport for tests (``httpx.MockTransport``); ``None`` is the network.
        self._transport = transport
        self._clock = clock
        self._client: Any = None
        self._index: list[SkillSourceEntry] | None = None
        self._indexed_at = 0.0
        self._lock = asyncio.Lock()

    async def _get_client(self) -> Any:
        if self._client is None:
            import httpx

            self._client = httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout_s,
                follow_redirects=False,
                headers={
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": "2022-11-28",
                    "User-Agent": "AURA-skill-sources",
                },
                **({"transport": self._transport} if self._transport is not None else {}),
            )
        return self._client

    async def index(self) -> list[SkillSourceEntry]:
        async with self._lock:
            if self._index is not None and self._clock() - self._indexed_at < self._cache_s:
                return list(self._index)
            entries: list[SkillSourceEntry] = []
            for owner, repo, path in self._sources:
                try:
                    entries.extend(await self._list(owner, repo, path))
                except Exception:  # noqa: BLE001 - one unreachable source must not hide the others
                    continue
            self._index, self._indexed_at = entries, self._clock()
            return list(entries)

    async def _list(self, owner: str, repo: str, path: str) -> list[SkillSourceEntry]:
        client = await self._get_client()
        response = await client.get(f"/repos/{quote(owner)}/{quote(repo)}/git/trees/HEAD", params={"recursive": "1"})
        if response.status_code != 200:
            return []
        prefix = f"{path}/" if path else ""
        out: list[SkillSourceEntry] = []
        for item in (response.json() or {}).get("tree") or []:
            item_path = str(item.get("path") or "")
            if item.get("type") != "blob" or not item_path.startswith(prefix):
                continue
            if item_path.rsplit("/", 1)[-1] != "SKILL.md" or "/" not in item_path:
                continue
            folder = item_path.rsplit("/", 2)[-2]
            out.append(SkillSourceEntry(
                source=f"{owner}/{repo}/{item_path}",
                name=folder.replace("-", " ").replace("_", " ").strip(),
                size=int(item.get("size") or 0),
            ))
            if len(out) >= MAX_ENTRIES_PER_SOURCE:
                break
        return out

    async def fetch(self, source: str) -> str:
        entry = next((e for e in await self.index() if e.source == source), None)
        if entry is None:
            raise ValueError("that skill is not in the listed sources")
        if entry.size > MAX_SKILL_BODY_BYTES:
            raise ValueError("that skill is larger than 64 KiB")
        owner, repo, path = source.split("/", 2)
        client = await self._get_client()
        response = await client.get(
            f"/repos/{quote(owner)}/{quote(repo)}/contents/{quote(path)}",
            headers={"Accept": "application/vnd.github.raw"},
        )
        if response.status_code != 200:
            raise ValueError(f"the skill could not be read ({response.status_code})")
        data = response.content
        if len(data) > MAX_SKILL_BODY_BYTES:
            raise ValueError("that skill is larger than 64 KiB")
        return data.decode("utf-8", errors="replace")
