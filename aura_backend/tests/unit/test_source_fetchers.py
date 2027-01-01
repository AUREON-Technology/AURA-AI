"""Every knowledge source gets a proper reader by default (owner, 2026-12-14).

Pins the choices of :class:`DefaultSourceFetcher` (API reader by host, else the site reader), the
site reader's feed / sitemap / links / page modes, the network rules of :class:`GuardedHttp`
(no redirect off the site, robots.txt honoured), and each API reader's parsing, all over
``httpx.MockTransport`` so nothing leaves the machine.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from typing import Callable

import httpx
import pytest

from aura_core.domain.errors import AuthorizationError, ValidationError
from aura_core.domain.knowledge import KnowledgeSource, SourceType
from aura_core.learning.europepmc import is_europe_pmc, search_query
from aura_core.learning.open_apis import (
    ARXIV_DEFAULT_QUERY,
    DEFAULT_TOPICS,
    ArxivFetcher,
    GitHubRepoFetcher,
    HuggingFaceFetcher,
    OpenAlexFetcher,
    PubMedFetcher,
    StackExchangeFetcher,
    WikipediaFetcher,
    WorldBankFetcher,
    arxiv_query,
    huggingface_target,
    reads_topics,
    stackexchange_site,
    wikipedia_target,
    wikipedia_topics,
)
from aura_core.learning.knowledge_refresh import _fetch_error
from aura_core.learning.open_apis import SourceSetupError, contact_user_agent
from aura_core.learning.site_fetcher import (
    SiteFetcher,
    _clean,
    extract_text,
    extract_title,
    feed_links,
    page_links,
    parse_feed,
    parse_sitemap,
    safe_xml,
)
from aura_core.learning.source_router import DefaultSourceFetcher
from aura_core.learning.web_fetch import GuardedHttp

WORDS = " ".join(f"word{i}" for i in range(200))


def _source(uri: str, **changes) -> KnowledgeSource:
    base = dict(id="S-1", type=SourceType.WEB, uri=uri, max_documents=50)
    base.update(changes)
    return KnowledgeSource(**base)


Handler = Callable[[httpx.Request], httpx.Response]


def _factory(handler: Handler, *, robots: bool = True):
    def make(hosts):
        return GuardedHttp(allowed_hosts=hosts, respect_robots=robots, transport=httpx.MockTransport(handler))
    return make


def _html(body: str, head: str = "") -> str:
    return f"<html><head><title>T</title>{head}</head><body><main>{body}</main></body></html>"


# -- choosing a reader ---------------------------------------------------------------------------


class TestRouter:
    @pytest.mark.parametrize(("uri", "expected"), [
        ("https://europepmc.org/", "api:europepmc"),
        ("https://pmc.ncbi.nlm.nih.gov/", "api:europepmc"),
        ("https://arxiv.org/", "api:arxiv"),
        ("https://info.arxiv.org/help/bulk_data.html", "api:arxiv"),
        ("https://pubmed.ncbi.nlm.nih.gov/", "api:pubmed"),
        ("https://www.ncbi.nlm.nih.gov/home/develop/api/", "api:pubmed"),
        ("https://ar.wikipedia.org/", "api:wikipedia"),
        ("https://www.wikibooks.org/", "api:wikipedia"),
        ("https://openalex.org/", "api:openalex"),
        ("https://github.com/fastapi/fastapi", "api:github"),
        ("https://stackoverflow.com/help/licensing", "api:stackexchange"),
        ("https://api.stackexchange.com/docs", "api:stackexchange"),
        ("https://huggingface.co/datasets", "api:huggingface"),
        ("https://www.worldbank.org/en/research", "api:worldbank"),
        ("https://dumps.wikimedia.org/", "page"),
        ("https://github.com/", "site"),
        ("https://docs.python.org/3/", "site"),
    ])
    def test_default_reader_by_host(self, uri: str, expected: str) -> None:
        assert DefaultSourceFetcher.standard().describe(_source(uri)) == expected

    def test_metadata_names_the_reader(self) -> None:
        router = DefaultSourceFetcher.standard()
        assert router.describe(_source("https://arxiv.org/", metadata={"fetcher": "page"})) == "page"
        assert router.describe(_source("https://example.org/", metadata={"fetcher": "sitemap"})) == "site:sitemap"
        assert router.describe(_source("https://example.org/", metadata={"fetcher": "api:arxiv"})) == "api:arxiv"

    async def test_fetch_stamps_the_reader_name(self) -> None:
        class Page:
            async def fetch(self, source):
                from aura_core.domain.identifiers import DocumentId
                from aura_core.learning.sources import FetchedDocument
                return [FetchedDocument(title="t", content="c", document_id=DocumentId("d"), uri=source.uri)]

        router = DefaultSourceFetcher(readers=[], site=Page(), page=Page())
        [doc] = await router.fetch(_source("https://example.org/"))
        assert doc.metadata["fetcher"] == "site"


# -- the network rules ---------------------------------------------------------------------------


class TestGuardedHttp:
    async def test_refuses_a_redirect_off_the_site(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(302, headers={"location": "https://evil.example/"})

        async with GuardedHttp(allowed_hosts={"a.example"}, respect_robots=False,
                               transport=httpx.MockTransport(handler)) as http:
            with pytest.raises(ValidationError):
                await http.get("https://a.example/")

    async def test_refuses_another_host(self) -> None:
        async with GuardedHttp(allowed_hosts={"a.example"}, transport=httpx.MockTransport(
                lambda r: httpx.Response(200))) as http:
            with pytest.raises(AuthorizationError):
                await http.get("https://b.example/")

    async def test_honours_robots_txt(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /private\n")
            return httpx.Response(200, text="ok")

        async with GuardedHttp(allowed_hosts={"a.example"}, transport=httpx.MockTransport(handler)) as http:
            assert (await http.get("https://a.example/public")).text == "ok"
            with pytest.raises(Exception):
                await http.get("https://a.example/private/x")

    def test_safe_xml_refuses_entities(self) -> None:
        with pytest.raises(ValidationError):
            safe_xml('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY e "boom">]><x>&e;</x>')


# -- the site reader -----------------------------------------------------------------------------


class TestPageParsing:
    """The page reader reads a page in one pass (2026-12-14 refresh failure).

    Regular expressions that scanned from each ``<nav``/``<article`` to the end of the page held
    the interpreter for over a minute on one large page, and the server stopped the worker that
    ran the refresh because it missed its 5-second health check.
    """

    def test_drops_page_furniture_but_not_custom_elements(self) -> None:
        raw = ("<html><body><nav>Menu</nav><nav-item>Kept item</nav-item><header>Top</header>"
               "<p>Body text</p><form><input>Form words</form><footer>Bottom</footer></body></html>")
        text = extract_text(raw)
        assert "Kept item" in text and "Body text" in text
        assert not any(w in text for w in ("Menu", "Top", "Form words", "Bottom"))

    def test_an_element_left_open_keeps_the_rest_of_the_page(self) -> None:
        text = extract_text("<html><body><form>Search<p>The article text</p></body></html>")
        assert "The article text" in text

    def test_scripts_and_comments_are_never_text(self) -> None:
        text = extract_text("<body><!-- hidden --><p>Seen</p><script>var a = '<p>no</p>';</script>"
                            "<style>p{}</style></body>")
        assert text == "Seen"

    def test_prefers_main_content_when_it_is_long_enough(self) -> None:
        raw = f"<body><div>Sidebar</div><article><p>{WORDS}</p></article></body>"
        assert "Sidebar" not in extract_text(raw) and "word199" in extract_text(raw)
        short = "<body><div>Sidebar</div><article><p>Teaser</p></article></body>"
        assert "Sidebar" in extract_text(short) and "Teaser" in extract_text(short)

    def test_paragraphs_and_entities(self) -> None:
        assert extract_text("<body><p>One &amp; two</p><p>Three<b>bold</b>four</p></body>") == \
            "One & two\nThree bold four"

    def test_title_order(self) -> None:
        og = '<head><meta property="og:title" content="OG"><title>Tab</title></head><h1>Head</h1>'
        assert extract_title(og, "fb") == "OG"
        assert extract_title("<title> Tab  name </title><h1>Head</h1>", "fb") == "Tab name"
        assert extract_title("<body><h1>Head <em>line</em></h1><h1>Second</h1></body>", "fb") == "Head line"
        assert extract_title("<body><p>none</p></body>", "fallback") == "fallback"

    def test_links(self) -> None:
        raw = ('<a href="/a?x=1&amp;y=2">A</a><a href="#top">T</a><a href="b">B</a><a href="/a?x=1&y=2">A2</a>'
               '<link rel="alternate" type="application/rss+xml" href="/feed.xml">')
        assert page_links(raw, "https://s.example/dir/", lambda u: True) == [
            "https://s.example/a?x=1&y=2", "https://s.example/dir/b"]
        assert feed_links(raw, "https://s.example/") == ["https://s.example/feed.xml"]

    def test_large_hostile_page_is_linear_and_lets_other_threads_run(self) -> None:
        # 2,000 custom elements on a 1.7 MB page: about 20 seconds with the old expressions.
        raw = "<html><body>" + ("<nav-item>menu</nav-item>" + "<p>text " * 100) * 2000 + "</body></html>"
        gaps: list[float] = []
        stop = threading.Event()

        def tick() -> None:
            last = time.perf_counter()
            while not stop.is_set():
                time.sleep(0.01)
                now = time.perf_counter()
                gaps.append(now - last)
                last = now

        ticker = threading.Thread(target=tick, daemon=True)
        ticker.start()
        started = time.perf_counter()
        try:
            text = extract_text(raw)
        finally:
            stop.set()
            ticker.join()
        assert "menu" in text
        assert time.perf_counter() - started < 15
        # The server's health check waits 5 seconds; another thread must never wait close to that.
        assert max(gaps) < 2

    def test_clean_is_linear_on_unclosed_angle_brackets(self) -> None:
        started = time.perf_counter()
        assert _clean("a < b " * 100_000).startswith("a < b")
        assert time.perf_counter() - started < 5



class TestSiteReader:
    def test_parsers(self) -> None:
        feed = parse_feed(
            "<rss><channel><item><title>A</title><link>https://s.example/a</link>"
            "<description>Body of A</description></item></channel></rss>")
        assert feed[0]["title"] == "A" and feed[0]["link"] == "https://s.example/a"
        pages, children = parse_sitemap(
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
            "<url><loc>https://s.example/a</loc><lastmod>2026-01-01</lastmod></url></urlset>")
        assert pages and not children
        text = extract_text(_html("<p>Hello</p><script>x()</script>", ""))
        assert "Hello" in text and "x()" not in text

    async def test_reads_the_feed_a_page_advertises(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            if request.url.path == "/feed.xml":
                items = "".join(
                    f"<item><title>Post {i}</title><link>https://s.example/p{i}</link>"
                    f"<description>{WORDS}</description></item>" for i in range(3))
                return httpx.Response(200, text=f"<rss><channel>{items}</channel></rss>",
                                      headers={"content-type": "application/rss+xml"})
            return httpx.Response(200, text=_html("<p>short</p>",
                                  '<link rel="alternate" type="application/rss+xml" href="/feed.xml">'),
                                  headers={"content-type": "text/html"})

        docs = await SiteFetcher(http_factory=_factory(handler)).fetch(_source("https://s.example/"))
        assert len(docs) == 3
        assert {d.metadata["fetcher"] for d in docs} == {"site:feed"}

    async def test_reads_the_sitemap_under_the_source_path(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path == "/robots.txt":
                return httpx.Response(200, text="Sitemap: https://s.example/sitemap.xml\n")
            if path == "/sitemap.xml":
                urls = "".join(f"<url><loc>https://s.example/{p}</loc></url>"
                               for p in ("docs/a", "docs/b", "blog/c"))
                return httpx.Response(200, text=f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>',
                                      headers={"content-type": "application/xml"})
            return httpx.Response(200, text=_html(f"<h1>{path}</h1><p>{WORDS}</p>"),
                                  headers={"content-type": "text/html"})

        docs = await SiteFetcher(http_factory=_factory(handler)).fetch(_source("https://s.example/docs/"))
        uris = {d.uri for d in docs}
        assert "https://s.example/docs/a" in uris and "https://s.example/docs/b" in uris
        assert "https://s.example/blog/c" not in uris
        assert {d.metadata["fetcher"] for d in docs} == {"site:sitemap"}

    async def test_follows_same_site_links_when_there_is_no_feed_or_sitemap(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            path = request.url.path
            if path in {"/robots.txt", "/sitemap.xml", "/sitemap_index.xml"}:
                return httpx.Response(404)
            if path == "/":
                return httpx.Response(200, text=_html(
                    '<a href="/one">1</a><a href="https://other.example/x">x</a><a href="/two?q=1">2</a>'),
                    headers={"content-type": "text/html"})
            return httpx.Response(200, text=_html(f"<p>{WORDS}</p>"), headers={"content-type": "text/html"})

        docs = await SiteFetcher(http_factory=_factory(handler)).fetch(_source("https://s.example/"))
        assert [d.uri for d in docs] == ["https://s.example/one"]
        assert docs[0].metadata["fetcher"] == "site:crawl"

    async def test_refuses_a_plain_http_source(self) -> None:
        with pytest.raises(AuthorizationError):
            await SiteFetcher(http_factory=_factory(lambda r: httpx.Response(200))).fetch(
                _source("http://s.example/"))


# -- the API readers -----------------------------------------------------------------------------


def _json(payload) -> httpx.Response:
    return httpx.Response(200, text=json.dumps(payload), headers={"content-type": "application/json"})


class TestApiReaders:
    def test_targets(self) -> None:
        assert arxiv_query(_source("https://arxiv.org/")) == ARXIV_DEFAULT_QUERY
        assert arxiv_query(_source("https://arxiv.org/list/cs.CL/recent")) == "cat:cs.CL"
        assert wikipedia_target(_source("https://en.wikipedia.org/wiki/Cairo")) == ("page", "Cairo")
        assert wikipedia_target(_source("https://ar.wikipedia.org/")) == ("topics", "")
        assert WikipediaFetcher.api_host(_source("https://www.wikibooks.org/")) == "en.wikibooks.org"
        assert stackexchange_site(_source("https://stackoverflow.com/help/licensing")) == "stackoverflow"
        assert stackexchange_site(_source("https://math.stackexchange.com/")) == "math"
        assert huggingface_target(_source("https://huggingface.co/collections/o/arabic-1")) == ("collection", "o/arabic-1")
        assert huggingface_target(_source("https://huggingface.co/datasets")) == ("datasets", "")
        assert is_europe_pmc(_source("https://pmc.ncbi.nlm.nih.gov/"))
        assert "IN_PMC:y" in search_query(_source("https://pmc.ncbi.nlm.nih.gov/"))
        assert "IN_PMC" not in search_query(_source("https://europepmc.org/"))

    async def test_arxiv(self) -> None:
        entry = ("<entry><id>http://arxiv.org/abs/2601.00001v1</id><title>Paper</title>"
                 f"<summary>{WORDS}</summary><published>2026-01-01T00:00:00Z</published>"
                 "<author><name>A. Person</name></author></entry>")

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "export.arxiv.org"
            return httpx.Response(200, text=f'<feed xmlns="http://www.w3.org/2005/Atom">{entry}</feed>')

        reader = ArxivFetcher(http_factory=_factory(handler, robots=False))
        reader.pause_s = 0
        docs = await reader.fetch(_source("https://arxiv.org/", max_documents=1))
        assert len(docs) == 1 and docs[0].metadata["fetcher"] == "api:arxiv"

    async def test_pubmed(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("esearch.fcgi"):
                return _json({"esearchresult": {"idlist": ["123"]}})
            return httpx.Response(200, text=(
                "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article>"
                "<Journal><Title>J</Title></Journal><ArticleTitle>Title</ArticleTitle>"
                f"<Abstract><AbstractText>{WORDS}</AbstractText></Abstract></Article></MedlineCitation>"
                "</PubmedArticle></PubmedArticleSet>"))

        reader = PubMedFetcher(http_factory=_factory(handler, robots=False))
        reader.pause_s = 0
        [doc] = await reader.fetch(_source("https://pubmed.ncbi.nlm.nih.gov/"))
        assert doc.uri == "https://pubmed.ncbi.nlm.nih.gov/123/" and "word5" in doc.content

    async def test_wikipedia_reads_topics_never_the_most_read_pages(self) -> None:
        searched: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "ar.wikipedia.org"
            params = request.url.params
            assert params.get("list") != "mostviewed"
            if params.get("list") == "search":
                searched.append(params["srsearch"])
                return _json({"query": {"search": [{"title": "Cairo"}]}})
            return _json({"query": {"pages": [{"pageid": 7, "title": "Cairo", "extract": WORDS,
                                               "fullurl": "https://ar.wikipedia.org/wiki/Cairo"}]}})

        reader = WikipediaFetcher(http_factory=_factory(handler, robots=False))
        reader.pause_s = 0
        [doc] = await reader.fetch(_source("https://ar.wikipedia.org/"))
        assert doc.title == "Cairo"
        assert searched == list(DEFAULT_TOPICS["ar"])

    async def test_wikipedia_topics_share_the_limit(self) -> None:
        asked: list[tuple[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            params = request.url.params
            if params.get("list") == "search":
                asked.append((params["srsearch"], params["srlimit"]))
                return _json({"query": {"search": [
                    {"title": f"{params['srsearch']} {i}"} for i in range(int(params["srlimit"]))]}})
            title = params["titles"]
            return _json({"query": {"pages": [{"pageid": len(title), "title": title, "extract": WORDS}]}})

        reader = WikipediaFetcher(http_factory=_factory(handler, robots=False))
        reader.pause_s = 0
        docs = await reader.fetch(_source(
            "https://en.wikipedia.org/", max_documents=4, metadata={"topics": ["algebra", " algebra ", "cell biology"]}))
        assert asked == [("algebra", "2"), ("cell biology", "2")]
        assert [d.title for d in docs] == ["algebra 0", "algebra 1", "cell biology 0", "cell biology 1"]

    def test_wikipedia_topics_fall_back_to_the_defaults(self) -> None:
        assert wikipedia_topics(_source("https://ar.wikipedia.org/")) == DEFAULT_TOPICS["ar"]
        assert wikipedia_topics(_source("https://en.wikipedia.org/", metadata={"topics": [" ", ""]})) == DEFAULT_TOPICS["en"]
        assert reads_topics(_source("https://en.wikibooks.org/"))
        assert not reads_topics(_source("https://en.wikipedia.org/wiki/Cairo"))
        assert not reads_topics(_source("https://arxiv.org/"))

    async def test_openalex(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return _json({"meta": {"next_cursor": None}, "results": [{
                "id": "https://openalex.org/W1", "title": "Work", "publication_date": "2026-01-01",
                "abstract_inverted_index": {"hello": [0], "world": [1]},
            }]})

        docs = await OpenAlexFetcher(http_factory=_factory(handler, robots=False)).fetch(_source("https://openalex.org/"))
        assert docs and "hello world" in docs[0].content

    async def test_github(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/repos/o/r":
                return _json({"default_branch": "main"})
            if request.url.path.startswith("/repos/o/r/git/trees"):
                return _json({"tree": [{"type": "blob", "path": "README.md", "size": 10},
                                       {"type": "blob", "path": "src/app.py", "size": 10}]})
            return httpx.Response(200, text=WORDS)

        [doc] = await GitHubRepoFetcher(http_factory=_factory(handler, robots=False)).fetch(
            _source("https://github.com/o/r"))
        assert doc.metadata["path"] == "README.md"

    async def test_stackexchange(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/answers"):
                return _json({"items": [{"question_id": 1, "body": "<p>Use X.</p>", "score": 9, "is_accepted": True}]})
            return _json({"items": [{"question_id": 1, "title": "How?", "body": "<p>Question</p>",
                                     "answer_count": 1, "tags": ["python"], "link": "https://stackoverflow.com/q/1"}]})

        [doc] = await StackExchangeFetcher(http_factory=_factory(handler, robots=False)).fetch(
            _source("https://stackoverflow.com/help/licensing"))
        assert "Accepted answer" in doc.content and "Use X." in doc.content
        assert doc.metadata["article_license"] == "cc-by-sa-4.0"

    async def test_huggingface_collection(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path == "/api/collections/o/arabic-1":
                return _json({"items": [{"type": "dataset", "id": "o/ds"}, {"type": "model", "id": "o/m"}]})
            return httpx.Response(200, text=f"---\nlicense: mit\n---\n# Card\n{WORDS}")

        [doc] = await HuggingFaceFetcher(http_factory=_factory(handler, robots=False)).fetch(
            _source("https://huggingface.co/collections/o/arabic-1"))
        assert doc.uri == "https://huggingface.co/datasets/o/ds" and "license: mit" not in doc.content

    async def test_worldbank(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "search.worldbank.org"
            return _json({"total": 1, "documents": {
                "D1": {"id": "1", "display_title": "Report", "abstracts": {"cdata!": WORDS},
                       "docdt": "2026-01-01T00:00:00Z", "docty": "Working Paper", "url": "https://documents.worldbank.org/x"},
                "facets": {},
            }})

        [doc] = await WorldBankFetcher(http_factory=_factory(handler, robots=False)).fetch(
            _source("https://www.worldbank.org/en/research"))
        assert doc.title == "Report" and "Working Paper 2026-01-01" in doc.content


# -- the three sources that failed in the 2026-12-14 refresh -------------------------------------

#: What E-utilities' efetch really starts with: the test above had no DOCTYPE, so it passed while
#: every production PubMed read failed with ValidationError.
PUBMED_HEAD = ('<?xml version="1.0" ?>\n<!DOCTYPE PubmedArticleSet PUBLIC "-//NLM//DTD PubMedArticle, '
               '1st January 2025//EN" "https://dtd.nlm.nih.gov/ncbi/pubmed/out/pubmed_250101.dtd">\n')


class TestRefreshFailures:
    def test_xml_naming_an_outside_dtd_is_read(self) -> None:
        assert safe_xml(PUBMED_HEAD + "<PubmedArticleSet/>").tag == "PubmedArticleSet"

    @pytest.mark.parametrize("text", [
        '<!DOCTYPE x [<!ENTITY a "aaaa">]><x>&a;</x>',
        '<!DOCTYPE x SYSTEM "x.dtd" [<!ELEMENT x ANY>]><x/>',
        '<?xml version="1.0"?><!DOCTYPE x [ ]><x/>',
    ])
    def test_internal_subsets_and_entities_stay_refused(self, text: str) -> None:
        with pytest.raises(ValidationError):
            safe_xml(text)

    async def test_pubmed_reads_real_efetch_answers(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("esearch.fcgi"):
                return _json({"esearchresult": {"idlist": ["123"]}})
            return httpx.Response(200, text=PUBMED_HEAD + (
                "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>123</PMID><Article>"
                "<Journal><Title>J</Title></Journal><ArticleTitle>Title</ArticleTitle>"
                f"<Abstract><AbstractText>{WORDS}</AbstractText></Abstract></Article></MedlineCitation>"
                "</PubmedArticle></PubmedArticleSet>"))

        reader = PubMedFetcher(http_factory=_factory(handler, robots=False))
        reader.pause_s = 0
        [doc] = await reader.fetch(_source("https://pubmed.ncbi.nlm.nih.gov/"))
        assert doc.metadata["pmid"] == "123"

    async def test_openalex_sends_its_key(self) -> None:
        seen: list[str | None] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request.url.params.get("api_key"))
            return _json({"meta": {"next_cursor": None}, "results": [{
                "id": "https://openalex.org/W1", "title": "Work",
                "abstract_inverted_index": {"hello": [0], "world": [1]},
            }]})

        docs = await OpenAlexFetcher(http_factory=_factory(handler, robots=False), api_key=" k-1 ").fetch(
            _source("https://openalex.org/"))
        assert docs and seen == ["k-1"]

    @pytest.mark.parametrize(("key", "status", "words"), [
        ("", 401, "needs an API key: set AURA_LEARNING_OPENALEX_API_KEY"),
        ("bad", 401, "refused the API key"),
        ("", 409, "allowance without a key is used up"),
        ("k", 429, "allowance for this key is used up"),
    ])
    async def test_openalex_says_what_to_set(self, key: str, status: int, words: str) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(status, text="{}")

        with pytest.raises(SourceSetupError) as raised:
            await OpenAlexFetcher(http_factory=_factory(handler, robots=False), api_key=key).fetch(
                _source("https://openalex.org/"))
        report = _fetch_error(raised.value)
        assert words in report and report.startswith("SourceSetupError")
        assert "bad" not in report  # the key itself never reaches the report

    def test_report_keeps_other_errors_bare(self) -> None:
        assert _fetch_error(ValidationError("https://x.example/?api_key=secret")) == "ValidationError"

    def test_wikipedia_names_a_contact(self) -> None:
        assert "(https://aura.aureon-ai.tech)" in contact_user_agent("")
        assert "(ops@example.org)" in contact_user_agent("  ops@example.org ")
        assert WikipediaFetcher(contact="ops@example.org").user_agent == contact_user_agent("ops@example.org")

    async def test_wikipedia_waits_on_429_and_reads_one_page_at_a_time(self, monkeypatch) -> None:
        waits: list[float] = []
        real_sleep = asyncio.sleep

        async def sleep(seconds: float) -> None:
            waits.append(seconds)
            await real_sleep(0)

        monkeypatch.setattr("aura_core.learning.open_apis.asyncio.sleep", sleep)
        calls = {"extract": 0, "open": 0, "most_open": 0, "limited": 0}

        async def handler(request: httpx.Request) -> httpx.Response:
            params = request.url.params
            assert params.get("maxlag") == "5"
            if params.get("list") == "search":
                return _json({"query": {"search": [{"title": "A"}, {"title": "B"}, {"title": "C"}]}})
            calls["extract"] += 1
            if calls["extract"] == 2 and not calls["limited"]:
                calls["limited"] = 1
                return httpx.Response(429, headers={"retry-after": "7"}, text="")
            calls["open"] += 1
            calls["most_open"] = max(calls["most_open"], calls["open"])
            await real_sleep(0)
            calls["open"] -= 1
            title = params["titles"]
            return _json({"query": {"pages": [{"pageid": ord(title), "title": title, "extract": WORDS}]}})

        docs = await WikipediaFetcher(http_factory=_factory(handler, robots=False)).fetch(
            _source("https://ar.wikipedia.org/"))
        assert [d.title for d in docs] == ["A", "B", "C"]
        assert 7.0 in waits and calls["most_open"] == 1

    async def test_wikipedia_gives_up_after_its_retries(self, monkeypatch) -> None:
        async def sleep(_seconds: float) -> None:
            return None

        monkeypatch.setattr("aura_core.learning.open_apis.asyncio.sleep", sleep)

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, headers={"retry-after": "999"}, text="")

        reader = WikipediaFetcher(http_factory=_factory(handler, robots=False))
        assert reader._wait({"retry-after": "999"}, 0) == reader.max_wait_s
        with pytest.raises(httpx.HTTPStatusError) as raised:
            await reader.fetch(_source("https://ar.wikipedia.org/"))
        assert _fetch_error(raised.value) == "HTTPStatusError 429"

    def test_standard_router_passes_settings(self, monkeypatch) -> None:
        from aura_core.config.settings import LearningSettings

        monkeypatch.setenv("AURA_LEARNING_OPENALEX_API_KEY", " k-2 ")
        monkeypatch.setenv("AURA_LEARNING_SOURCE_CONTACT", "ops@example.org")
        settings = LearningSettings.from_env()
        assert settings.openalex_api_key == "k-2" and settings.source_contact == "ops@example.org"
        assert "k-2" not in repr(settings)
        router = DefaultSourceFetcher.standard(openalex_api_key=settings.openalex_api_key,
                                               contact=settings.source_contact)
        readers = {r.name: r for r in router._readers}
        assert readers["api:openalex"]._api_key == "k-2"
        assert "ops@example.org" in readers["api:wikipedia"].user_agent
