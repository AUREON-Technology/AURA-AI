"""Europe PMC sources are read through its REST API, one document per article (2026-12-14).

S-004-2 (``https://europepmc.org/``) was fetched as one web page and refused by the site. These
tests pin the fetcher that replaces that for Europe PMC sources: what it searches, that only
open-access articles are fetched, the documents it builds, the page and document caps, and that
other web sources still go to the plain web fetcher.
"""

from __future__ import annotations

import json

import httpx
import pytest

from aura_core.domain.knowledge import KnowledgeSource, LicenseStatus, SourceType
from aura_core.learning.europepmc import (
    DEFAULT_QUERY,
    EuropePmcFetcher,
    HostRoutedFetcher,
    is_europe_pmc,
    search_query,
)
from aura_core.learning.sources import FetchedDocument


def _source(uri: str = "https://europepmc.org/", **changes) -> KnowledgeSource:
    base = dict(id="S-004-2", type=SourceType.WEB, uri=uri, license_status=LicenseStatus.APPROVED,
                license_spdx="CC-BY-4.0")
    base.update(changes)
    return KnowledgeSource(**base)


def _article(n: int, **changes) -> dict:
    article = {
        "id": f"PMC{n}", "source": "PMC", "pmcid": f"PMC{n}", "doi": f"10.1/{n}",
        "title": f"Study <i>{n}</i> of leave policy", "authorString": "Doe J, Roe R.",
        "journalInfo": {"journal": {"title": "Journal of Work"}}, "pubYear": "2026",
        "abstractText": f"<h4>Background</h4>Abstract number {n}.", "license": "cc by",
    }
    article.update(changes)
    return article


class _Api:
    """A Europe PMC search API answering from pages of articles, recording each request."""

    def __init__(self, pages: list[list[dict]], *, status: int = 200) -> None:
        self.pages = pages
        self.status = status
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, request=request)
        cursor = request.url.params["cursorMark"]
        index = 0 if cursor == "*" else int(cursor)
        page = self.pages[index] if index < len(self.pages) else []
        body = {"hitCount": sum(len(p) for p in self.pages), "resultList": {"result": page},
                "nextCursorMark": str(index + 1)}
        return httpx.Response(200, request=request, content=json.dumps(body))

    def fetcher(self, **kwargs) -> EuropePmcFetcher:
        return EuropePmcFetcher(transport=httpx.MockTransport(self), **kwargs)


class TestWhichSources:
    @pytest.mark.parametrize("uri", [
        "https://europepmc.org/", "https://www.europepmc.org/search?query=malaria",
        "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
    ])
    def test_europe_pmc_sources(self, uri) -> None:
        assert is_europe_pmc(_source(uri))

    @pytest.mark.parametrize("uri", [
        "https://example.com/", "https://europepmc.org.evil.example/", "https://www.ebi.ac.uk/other/",
    ])
    def test_other_sources(self, uri) -> None:
        assert not is_europe_pmc(_source(uri))

    async def test_other_sources_still_go_to_the_web_fetcher(self) -> None:
        seen: list[str] = []

        class Recorder:
            def __init__(self, name):
                self.name = name

            async def fetch(self, source):
                seen.append(self.name)
                return []

        router = HostRoutedFetcher(europe_pmc=Recorder("epmc"), fallback=Recorder("web"))
        await router.fetch(_source())
        await router.fetch(_source("https://example.com/"))
        assert seen == ["epmc", "web"]


class TestQuery:
    def test_the_default_is_the_newest_open_access_articles(self) -> None:
        assert search_query(_source()) == f"OPEN_ACCESS:y AND {DEFAULT_QUERY}"

    def test_a_query_in_the_uri_is_used_and_limited_to_open_access(self) -> None:
        source = _source("https://europepmc.org/search?query=diabetes%20type%202")
        assert search_query(source) == "(diabetes type 2) AND OPEN_ACCESS:y"

    def test_a_query_in_the_metadata_wins(self) -> None:
        source = _source("https://europepmc.org/search?query=x", metadata={"query": "TITLE:asthma"})
        assert search_query(source) == "(TITLE:asthma) AND OPEN_ACCESS:y"

    def test_a_query_that_sets_open_access_itself_is_kept(self) -> None:
        source = _source(metadata={"query": "malaria AND OPEN_ACCESS:y"})
        assert search_query(source) == "malaria AND OPEN_ACCESS:y"


class TestFetch:
    async def test_each_article_becomes_a_document(self) -> None:
        api = _Api([[_article(1), _article(2)]])
        documents = await api.fetcher().fetch(_source())
        assert [str(d.document_id) for d in documents] == ["S-004-2:PMC:PMC1", "S-004-2:PMC:PMC2"]
        first = documents[0]
        assert isinstance(first, FetchedDocument)
        assert first.title == "Study 1 of leave policy"
        assert first.uri == "https://europepmc.org/article/PMC/PMC1"
        assert "Authors: Doe J, Roe R." in first.content
        assert "Published: Journal of Work 2026" in first.content
        assert "Background Abstract number 1." in first.content
        assert "<" not in first.content
        assert first.metadata["article_license"] == "cc by"
        assert first.metadata["doi"] == "10.1/1"
        request = api.requests[0]
        assert request.url.host == "www.ebi.ac.uk"
        assert request.url.params["format"] == "json"
        assert request.url.params["resultType"] == "core"
        assert "OPEN_ACCESS:y" in request.url.params["query"]

    async def test_it_pages_with_the_cursor_until_the_results_end(self) -> None:
        api = _Api([[_article(n) for n in range(3)], [_article(n) for n in range(3, 5)]])
        documents = await api.fetcher().fetch(_source())
        assert len(documents) == 5
        assert [r.url.params["cursorMark"] for r in api.requests] == ["*", "1", "2"]

    async def test_it_stops_at_the_smaller_cap(self) -> None:
        api = _Api([[_article(n) for n in range(10)]])
        assert len(await api.fetcher(max_documents=4).fetch(_source())) == 4
        api = _Api([[_article(n) for n in range(10)]])
        assert len(await api.fetcher().fetch(_source(max_documents=3))) == 3
        assert api.requests[0].url.params["pageSize"] == "3"

    async def test_articles_with_no_id_or_text_are_skipped(self) -> None:
        api = _Api([[_article(1, id=""), _article(2, title="", abstractText=""), _article(3)]])
        documents = await api.fetcher().fetch(_source())
        assert [str(d.document_id) for d in documents] == ["S-004-2:PMC:PMC3"]

    async def test_an_api_error_keeps_its_status(self) -> None:
        api = _Api([], status=429)
        with pytest.raises(httpx.HTTPStatusError) as raised:
            await api.fetcher().fetch(_source())
        assert raised.value.response.status_code == 429
