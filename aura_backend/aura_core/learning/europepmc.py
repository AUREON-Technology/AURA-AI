"""Europe PMC: fetch articles through its REST API instead of its web pages.

A source registered as ``https://europepmc.org/`` was fetched as one web page: the site's home
page, about 300 words of menus, and on 2026-12-14 the site refused the fetch outright (S-004-2,
``HTTPStatusError``). Europe PMC publishes its articles through a public REST API at
``https://www.ebi.ac.uk/europepmc/webservices/rest/``; this fetcher reads it, so each article
becomes its own document with its title, abstract, authors, journal, date and licence.

What it searches, first match wins:

1. ``metadata["query"]`` on the source (Europe PMC query syntax);
2. the ``query`` parameter of the source's URI, as in ``https://europepmc.org/search?query=...``;
3. otherwise the newest open-access articles that have an abstract.

Only open-access articles are fetched (``OPEN_ACCESS:y`` is added unless the query already says
something about ``OPEN_ACCESS``), so every document carries the licence the article states. The
fetch is capped at the smaller of the source's ``max_documents`` and the fetcher's own cap, so a
nightly refresh stays bounded. Owner decision 2026-12-14 ("Add the fetcher"); the defaults above
were chosen without asking and are listed in ``docs/plans/europepmc-fetcher_plan.md``.

The same network policy as :class:`HttpSourceFetcher` applies: https only, the API host must
resolve to public addresses, and the connection is pinned to them; redirects are not followed.
"""

from __future__ import annotations

import re
from typing import Any, Sequence
from urllib.parse import parse_qs, urlparse

from ..domain.errors import ValidationError
from ..domain.identifiers import DocumentId
from ..domain.knowledge import KnowledgeSource
from ..observability.logging import get_logger
from ..security.pinned_http import pinned_transport
from .sources import FetchedDocument, HttpSourceFetcher, SourceFetcher

logger = get_logger("aura.learning.europepmc")

API_SEARCH_URL = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
_API_HOST = "www.ebi.ac.uk"
#: Hosts whose sources this fetcher takes over from the plain web fetcher.
EUROPE_PMC_HOSTS: frozenset[str] = frozenset({"europepmc.org", "www.europepmc.org"})
DEFAULT_QUERY = "HAS_ABSTRACT:y sort_date:y"
PMC_DEFAULT_QUERY = "IN_PMC:y AND HAS_ABSTRACT:y sort_date:y"
_PAGE_SIZE = 100
_TAG = re.compile(r"<[^>]+>")


def _is_pmc(source: KnowledgeSource) -> bool:
    """PubMed Central's site: Europe PMC mirrors its open-access articles, so a PMC source is read
    through the same API, limited to articles in PMC."""
    parsed = urlparse(source.uri)
    host = (parsed.hostname or "").lower()
    return host == "pmc.ncbi.nlm.nih.gov" or (
        host in {"ncbi.nlm.nih.gov", "www.ncbi.nlm.nih.gov"} and parsed.path.startswith("/pmc")
    )


def is_europe_pmc(source: KnowledgeSource) -> bool:
    """True for a source this fetcher reads: one on europepmc.org, or the REST API itself."""
    parsed = urlparse(source.uri)
    host = (parsed.hostname or "").lower()
    if host in EUROPE_PMC_HOSTS or _is_pmc(source):
        return True
    return host == _API_HOST and parsed.path.startswith("/europepmc/")


def search_query(source: KnowledgeSource) -> str:
    """The Europe PMC query for ``source``, always limited to open-access articles."""
    query = str((source.metadata or {}).get("query") or "").strip()
    if not query:
        values = parse_qs(urlparse(source.uri).query).get("query") or []
        query = values[0].strip() if values else ""
    if not query:
        query = PMC_DEFAULT_QUERY if _is_pmc(source) else DEFAULT_QUERY
    if "OPEN_ACCESS" not in query.upper():
        query = (f"OPEN_ACCESS:y AND {query}" if query in {DEFAULT_QUERY, PMC_DEFAULT_QUERY}
             else f"({query}) AND OPEN_ACCESS:y")
    return query


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", _TAG.sub(" ", str(value or ""))).strip()


def _document(source: KnowledgeSource, article: dict[str, Any]) -> FetchedDocument | None:
    article_source = str(article.get("source") or "").strip()
    article_id = str(article.get("id") or "").strip()
    title = _text(article.get("title"))
    abstract = _text(article.get("abstractText"))
    if not article_id or not article_source or not (title or abstract):
        return None
    journal = (((article.get("journalInfo") or {}).get("journal") or {}).get("title")) or ""
    authors = _text(article.get("authorString"))
    header = [title]
    if authors:
        header.append(f"Authors: {authors}")
    if journal or article.get("pubYear"):
        header.append(f"Published: {_text(journal)} {article.get('pubYear') or ''}".strip())
    content = "\n".join(header + ["", abstract]).strip()
    metadata: dict[str, Any] = {
        "content_type": "application/json",
        "europepmc_source": article_source,
        "europepmc_id": article_id,
        "article_license": str(article.get("license") or "").strip().lower(),
    }
    for key in ("pmid", "pmcid", "doi", "pubYear", "firstPublicationDate"):
        if article.get(key):
            metadata[key] = str(article[key])
    return FetchedDocument(
        title=(title or article_id)[:200],
        content=content,
        document_id=DocumentId(f"{source.id}:{article_source}:{article_id}"),
        uri=f"https://europepmc.org/article/{article_source}/{article_id}",
        metadata=metadata,
    )


class EuropePmcFetcher:
    """Reads a Europe PMC source through the REST API, one document per article."""

    def __init__(
        self,
        *,
        max_documents: int = 500,
        timeout_s: float = 30.0,
        user_agent: str = "AURA-KnowledgeRefresh/3.0",
        transport: Any | None = None,
    ) -> None:
        self._max_documents = max_documents
        self._timeout = timeout_s
        self._user_agent = user_agent
        # Tests pass an httpx.MockTransport; in service the connection is pinned per fetch.
        self._transport = transport

    async def fetch(self, source: KnowledgeSource) -> list[FetchedDocument]:
        import httpx

        if self._transport is None:
            HttpSourceFetcher._assert_fetchable(API_SEARCH_URL)
            addresses = await HttpSourceFetcher._assert_resolves_publicly(API_SEARCH_URL)
            transport = pinned_transport(_API_HOST, addresses)
        else:
            transport = self._transport
        limit = max(0, min(source.max_documents, self._max_documents))
        query = search_query(source)
        documents: list[FetchedDocument] = []
        cursor = "*"
        hit_count: Any = None
        async with httpx.AsyncClient(
            timeout=self._timeout,
            follow_redirects=False,
            headers={"User-Agent": self._user_agent, "Accept": "application/json"},
            transport=transport,
        ) as client:
            while len(documents) < limit:
                response = await client.get(API_SEARCH_URL, params={
                    "query": query, "format": "json", "resultType": "core",
                    "pageSize": str(min(_PAGE_SIZE, limit - len(documents))), "cursorMark": cursor,
                })
                if response.is_redirect:
                    raise ValidationError(
                        "Europe PMC redirected; redirects are not followed", details={"source": source.id}
                    )
                response.raise_for_status()
                body = response.json()
                hit_count = body.get("hitCount", hit_count)
                results = ((body.get("resultList") or {}).get("result")) or []
                for article in results:
                    document = _document(source, article)
                    if document is not None:
                        documents.append(document)
                    if len(documents) >= limit:
                        break
                next_cursor = body.get("nextCursorMark")
                if not results or not next_cursor or next_cursor == cursor:
                    break
                cursor = str(next_cursor)
        logger.info(
            "europe pmc fetched",
            extra={"source": source.id, "documents": len(documents), "hit_count": hit_count},
        )
        return documents


class HostRoutedFetcher:
    """Sends Europe PMC sources to :class:`EuropePmcFetcher` and the rest to the web fetcher, so a
    source already registered as ``https://europepmc.org/`` is read through the API without
    being registered again."""

    def __init__(self, *, europe_pmc: SourceFetcher, fallback: SourceFetcher) -> None:
        self._europe_pmc = europe_pmc
        self._fallback = fallback

    async def fetch(self, source: KnowledgeSource) -> Sequence[FetchedDocument]:
        if is_europe_pmc(source):
            return await self._europe_pmc.fetch(source)
        return await self._fallback.fetch(source)
