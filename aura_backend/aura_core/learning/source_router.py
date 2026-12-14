"""Which reader fetches a knowledge source, chosen by default for every source (owner, 2026-12-14).

:class:`DefaultSourceFetcher` replaces "fetch one page" as what a ``web``, ``rss`` or ``api``
source gets. It picks, first match wins:

1. ``metadata["fetcher"]`` when the source names one (an API reader's name such as
   ``api:arxiv``, a site mode ``feed`` / ``sitemap`` / ``crawl``, or ``page`` for the old
   single-page fetch);
2. the official-API reader for the source's host (Europe PMC and PubMed Central, arXiv, PubMed,
   Wikipedia and Wikibooks, OpenAlex, GitHub, Stack Exchange, Hugging Face, World Bank --
   ``learning/europepmc.py``, ``learning/open_apis.py``);
3. the single page for hosts that serve only bulk downloads (``PAGE_ONLY_HOSTS``), where
   following links would pull multi-gigabyte dump files;
4. :class:`SiteFetcher`, which reads the site's feed, sitemap or same-site links.

:meth:`DefaultSourceFetcher.describe` answers which reader a source gets without fetching it, so
the console can show it beside each source. Every document carries the reader's name in
``metadata["fetcher"]``, which the refresh report repeats per source.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, Protocol, Sequence
from urllib.parse import urlparse

from ..domain.knowledge import KnowledgeSource
from .sources import FetchedDocument, SourceFetcher

__all__ = ["DefaultSourceFetcher", "NamedReader", "PAGE_ONLY_HOSTS"]

#: Sites made of bulk download files: only their index page is read.
PAGE_ONLY_HOSTS: frozenset[str] = frozenset({"dumps.wikimedia.org"})


class NamedReader(Protocol):
    name: str

    def matches(self, source: KnowledgeSource) -> bool: ...

    async def fetch(self, source: KnowledgeSource) -> Sequence[FetchedDocument]: ...


class _Named:
    """Gives a reader without ``name`` / ``matches`` (Europe PMC, the single-page fetch) both."""

    def __init__(self, name: str, fetcher: SourceFetcher, matches: Any = None) -> None:
        self.name = name
        self._fetcher = fetcher
        self._matches = matches

    def matches(self, source: KnowledgeSource) -> bool:
        return bool(self._matches and self._matches(source))

    async def fetch(self, source: KnowledgeSource) -> Sequence[FetchedDocument]:
        return await self._fetcher.fetch(source)


class DefaultSourceFetcher:
    """Routes each source to its API reader, else to the site reader."""

    def __init__(self, *, readers: Sequence[Any], site: Any, page: SourceFetcher) -> None:
        self._readers = list(readers)
        self._site = site
        self._page = _Named("page", page)
        self._by_name = {r.name: r for r in self._readers}

    @classmethod
    def standard(cls, *, openalex_api_key: str = "", contact: str = "") -> "DefaultSourceFetcher":
        """The production set: every API reader, the site reader, and the single-page fetch.
        ``openalex_api_key`` and ``contact`` come from ``LearningSettings``."""
        from .europepmc import EuropePmcFetcher, is_europe_pmc
        from .open_apis import (
            ArxivFetcher, GitHubRepoFetcher, HuggingFaceFetcher, OpenAlexFetcher, PubMedFetcher,
            StackExchangeFetcher, WikipediaFetcher, WorldBankFetcher,
        )
        from .site_fetcher import SiteFetcher
        from .sources import HttpSourceFetcher

        return cls(
            readers=[
                _Named("api:europepmc", EuropePmcFetcher(), is_europe_pmc),
                ArxivFetcher(), PubMedFetcher(), WikipediaFetcher(contact=contact),
                OpenAlexFetcher(api_key=openalex_api_key), GitHubRepoFetcher(),
                StackExchangeFetcher(), HuggingFaceFetcher(), WorldBankFetcher(),
            ],
            site=SiteFetcher(),
            page=HttpSourceFetcher(),
        )

    def _choose(self, source: KnowledgeSource) -> tuple[str, Any]:
        wanted = str((source.metadata or {}).get("fetcher") or "").strip().lower()
        if wanted == "page":
            return "page", self._page
        if wanted in self._by_name:
            return wanted, self._by_name[wanted]
        if wanted in {"feed", "sitemap", "crawl"}:
            return f"site:{wanted}", self._site
        for reader in self._readers:
            if reader.matches(source):
                return reader.name, reader
        if (urlparse(source.uri).hostname or "").lower() in PAGE_ONLY_HOSTS:
            return "page", self._page
        return "site", self._site

    def describe(self, source: KnowledgeSource) -> str:
        """The reader this source gets: ``api:<name>``, ``site`` (feed, sitemap or links, decided
        when it runs), ``site:<mode>`` when the source fixed one, or ``page``."""
        return self._choose(source)[0]

    async def fetch(self, source: KnowledgeSource) -> Sequence[FetchedDocument]:
        name, reader = self._choose(source)
        documents = await reader.fetch(source)
        return [
            d if d.metadata.get("fetcher") else replace(d, metadata={**d.metadata, "fetcher": name})
            for d in documents
        ]
