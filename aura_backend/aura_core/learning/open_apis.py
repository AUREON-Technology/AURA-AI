"""Official APIs for well-known open sources, used instead of reading their web pages.

Europe PMC showed the pattern on 2026-12-14 (``learning/europepmc.py``): a source registered as a
site's address is read through the site's own public API, so each record becomes a document with
its real text and metadata, and the site's bot defences never see a crawler. The owner then asked
for the same for every source by default. These readers take over a source by its host, whatever
type it was registered with:

* **arXiv** (``arxiv.org``) -- the arXiv API (Atom), newest first: a listing URI's category
  (``/list/cs.AI/...``) or a search URI's query, else ``metadata["query"]``;
* **PubMed** (``pubmed.ncbi.nlm.nih.gov``) -- NCBI E-utilities ``esearch`` + ``efetch``: titles,
  abstracts, journals and dates, newest first, for the URI's ``term`` or ``metadata["query"]``;
* **Wikipedia** (``*.wikipedia.org``) -- the MediaWiki API's plain-text extracts: the article a
  ``/wiki/Title`` URI names, a category's members for ``/wiki/Category:...``, a search for
  ``metadata["query"]``, else articles on the source's topics (``metadata["topics"]``, or
  :data:`DEFAULT_TOPICS`);
* **OpenAlex** (``openalex.org``) -- the works API, open access with an abstract, newest first,
  filtered by the URI's or metadata's ``filter`` / ``search``;
* **GitHub** (``github.com/<owner>/<repo>``) -- the repository's README and documentation files
  (Markdown, reStructuredText, text) from its default branch;
* **Stack Exchange** (``stackoverflow.com``, ``*.stackexchange.com``, ``api.stackexchange.com``) --
  the API's highest-voted questions with their top answers (CC BY-SA, each with its link);
* **Hugging Face** (``huggingface.co/datasets``, ``/collections/...``) -- the Hub API's dataset
  cards (README), most downloaded first, or the datasets a collection lists;
* **World Bank** (``worldbank.org``) -- the Documents & Reports API's newest reports with abstracts.

Each reader keeps to its API's own host through :class:`GuardedHttp` (https, public addresses,
pinned connections, no redirect off the allowed hosts) and stops at the smaller of the source's
``max_documents`` and its own cap.
"""

from __future__ import annotations

import asyncio
import html
import re
from typing import Any, Callable, Iterable
from urllib.parse import parse_qs, quote, unquote, urlparse

from ..domain.errors import ValidationError
from ..domain.identifiers import DocumentId
from ..domain.knowledge import KnowledgeSource
from ..observability.logging import get_logger
from .site_fetcher import safe_xml
from .sources import FetchedDocument
from .web_fetch import GuardedHttp

__all__ = [
    "ArxivFetcher",
    "PubMedFetcher",
    "WikipediaFetcher",
    "OpenAlexFetcher",
    "GitHubRepoFetcher",
    "StackExchangeFetcher",
    "HuggingFaceFetcher",
    "WorldBankFetcher",
    "arxiv_query",
    "pubmed_term",
    "openalex_params",
    "github_repo",
    "reads_topics",
    "wikipedia_target",
    "wikipedia_topics",
]

logger = get_logger("aura.learning.open_apis")
_TAG = re.compile(r"<[^>]+>")
HttpFactory = Callable[[Iterable[str]], GuardedHttp]


def _default_http(hosts: Iterable[str]) -> GuardedHttp:
    # An API host's robots.txt is about crawlers of its web pages, not about its documented API.
    return GuardedHttp(allowed_hosts=hosts, respect_robots=False)


def _text(value: Any) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", str(value or "")))).strip()


def _host(source: KnowledgeSource) -> str:
    return (urlparse(source.uri).hostname or "").lower().removeprefix("www.")


def _meta(source: KnowledgeSource, key: str) -> str:
    return str((source.metadata or {}).get(key) or "").strip()


def _query_param(source: KnowledgeSource, *names: str) -> str:
    params = parse_qs(urlparse(source.uri).query)
    for name in names:
        if params.get(name):
            return params[name][0].strip()
    return ""


class _ApiFetcher:
    name = "api"
    hosts: frozenset[str] = frozenset()
    api_hosts: tuple[str, ...] = ()
    cap = 200

    def __init__(self, *, max_documents: int | None = None, http_factory: HttpFactory | None = None) -> None:
        if max_documents is not None:
            self.cap = max_documents
        self._http_factory = http_factory or _default_http

    def matches(self, source: KnowledgeSource) -> bool:
        return _host(source) in self.hosts

    def _limit(self, source: KnowledgeSource) -> int:
        return max(0, min(source.max_documents, self.cap))

    async def fetch(self, source: KnowledgeSource) -> list[FetchedDocument]:
        async with self._http_factory(self.api_hosts) as http:
            documents = await self._fetch(source, http, self._limit(source))
        logger.info("api source fetched",
                    extra={"source": source.id, "fetcher": self.name, "documents": len(documents)})
        return documents

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        raise NotImplementedError

    def _doc(self, source: KnowledgeSource, key: str, *, title: str, content: str, uri: str,
             **metadata: Any) -> FetchedDocument:
        return FetchedDocument(
            title=(title or key)[:200], content=content.strip(), document_id=DocumentId(f"{source.id}:{key}"),
            uri=uri, metadata={"fetcher": self.name, **{k: v for k, v in metadata.items() if v not in (None, "")}},
        )


# -- arXiv ---------------------------------------------------------------------------------------

#: When an arXiv source names no category or query: the areas AURA itself works in.
ARXIV_DEFAULT_QUERY = "cat:cs.AI OR cat:cs.CL OR cat:cs.LG OR cat:cs.SE"


def arxiv_query(source: KnowledgeSource) -> str:
    query = _meta(source, "query") or _query_param(source, "search_query", "query")
    if query:
        return query
    parts = [p for p in urlparse(source.uri).path.split("/") if p]
    if len(parts) >= 2 and parts[0] in {"list", "archive", "year"}:
        category = parts[1]
        return f"cat:{category}" if "." in category else f"cat:{category}.*"
    return ARXIV_DEFAULT_QUERY


class ArxivFetcher(_ApiFetcher):
    name = "api:arxiv"
    #: ``info.arxiv.org`` is arXiv's help site (its bulk-data page is a registered source): the
    #: papers themselves come from the same API.
    hosts = frozenset({"arxiv.org", "export.arxiv.org", "info.arxiv.org"})
    api_hosts = ("export.arxiv.org",)
    _page = 100
    #: arXiv asks API clients to wait about three seconds between calls.
    pause_s = 3.0

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        query = arxiv_query(source)
        documents: list[FetchedDocument] = []
        start = 0
        while len(documents) < limit:
            if start:
                await asyncio.sleep(self.pause_s)
            page = await http.get("https://export.arxiv.org/api/query", params={
                "search_query": query, "start": str(start), "max_results": str(min(self._page, limit - len(documents))),
                "sortBy": "submittedDate", "sortOrder": "descending",
            }, accept="application/atom+xml")
            entries = [e for e in safe_xml(page.text) if e.tag.rsplit("}", 1)[-1] == "entry"]
            for entry in entries:
                fields: dict[str, Any] = {"authors": [], "categories": []}
                for child in entry:
                    name = child.tag.rsplit("}", 1)[-1]
                    if name == "author":
                        fields["authors"] += [_text(n.text) for n in child if n.tag.endswith("name")]
                    elif name == "category" and child.get("term"):
                        fields["categories"].append(child.get("term"))
                    elif name == "link" and child.get("rel") == "alternate":
                        fields["link"] = child.get("href")
                    elif name in {"id", "title", "summary", "published", "doi"}:
                        fields[name] = _text("".join(child.itertext()))
                arxiv_id = str(fields.get("id", "")).rsplit("/abs/", 1)[-1]
                if not arxiv_id or not fields.get("summary"):
                    continue
                content = "\n".join(filter(None, [
                    fields.get("title", ""), f"Authors: {', '.join(fields['authors'])}" if fields["authors"] else "",
                    f"Published: {fields.get('published', '')[:10]}", "", fields["summary"],
                ]))
                documents.append(self._doc(
                    source, f"arxiv:{arxiv_id}", title=fields.get("title", arxiv_id), content=content,
                    uri=fields.get("link") or f"https://arxiv.org/abs/{arxiv_id}", arxiv_id=arxiv_id,
                    published=fields.get("published"), categories=",".join(fields["categories"]),
                    content_type="application/atom+xml",
                ))
                if len(documents) >= limit:
                    break
            if not entries:
                break
            start += len(entries)
        return documents


# -- PubMed --------------------------------------------------------------------------------------

PUBMED_DEFAULT_TERM = "hasabstract"
_EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"


def pubmed_term(source: KnowledgeSource) -> str:
    return _meta(source, "query") or _query_param(source, "term") or PUBMED_DEFAULT_TERM


class PubMedFetcher(_ApiFetcher):
    name = "api:pubmed"
    hosts = frozenset({"pubmed.ncbi.nlm.nih.gov"})
    api_hosts = ("eutils.ncbi.nlm.nih.gov",)
    _batch = 100
    #: NCBI allows three requests a second without an API key.
    pause_s = 0.4

    def matches(self, source: KnowledgeSource) -> bool:
        parsed = urlparse(source.uri)
        host = (parsed.hostname or "").lower().removeprefix("www.")
        # NCBI's own pages about PubMed or its developer APIs (E-utilities) are read as PubMed.
        return host in self.hosts or (
            host == "ncbi.nlm.nih.gov" and parsed.path.startswith(("/pubmed", "/home/develop"))
        )

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        search = await http.get(f"{_EUTILS}/esearch.fcgi", params={
            "db": "pubmed", "term": pubmed_term(source), "retmax": str(limit), "sort": "pub_date",
            "retmode": "json",
        }, accept="application/json")
        ids = [str(i) for i in ((search_json(search.text).get("esearchresult") or {}).get("idlist") or [])][:limit]
        documents: list[FetchedDocument] = []
        for index in range(0, len(ids), self._batch):
            await asyncio.sleep(self.pause_s)
            page = await http.get(f"{_EUTILS}/efetch.fcgi", params={
                "db": "pubmed", "id": ",".join(ids[index:index + self._batch]), "retmode": "xml",
            }, accept="application/xml")
            for article in safe_xml(page.text).iter("PubmedArticle"):
                pmid = _text(article.findtext(".//PMID"))
                title = _text("".join(article.find(".//ArticleTitle").itertext())) if article.find(".//ArticleTitle") is not None else ""
                abstract = "\n".join(
                    (f"{node.get('Label')}: " if node.get("Label") else "") + _text("".join(node.itertext()))
                    for node in article.iter("AbstractText")
                )
                if not pmid or not abstract:
                    continue
                journal = _text(article.findtext(".//Journal/Title"))
                year = _text(article.findtext(".//PubDate/Year") or article.findtext(".//PubDate/MedlineDate"))
                content = "\n".join(filter(None, [title, f"Published: {journal} {year}".strip(), "", abstract]))
                documents.append(self._doc(
                    source, f"pubmed:{pmid}", title=title or pmid, content=content,
                    uri=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/", pmid=pmid, journal=journal, year=year,
                    content_type="application/xml",
                ))
        return documents[:limit]


class SourceSetupError(ValidationError):
    """A source cannot be read until an operator changes a setting. ``report_reason`` is shown in
    the refresh report, so it says what to do in the reader's own words."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.report_reason = reason


def search_json(text: str) -> dict[str, Any]:
    import json

    try:
        value = json.loads(text)
    except ValueError as exc:
        raise ValidationError("the API answered with something that is not JSON") from exc
    return value if isinstance(value, dict) else {}


# -- Wikipedia -----------------------------------------------------------------------------------


#: What a Wikimedia source reads when nobody chose. It used to be the most-read articles, which are
#: whatever people looked up that day: celebrities, television and adult content (2026-12-24).
DEFAULT_TOPICS: dict[str, tuple[str, ...]] = {
    "en": ("Science", "Technology", "Health", "History", "Geography", "Economy"),
    "ar": ("علوم", "تقنية", "صحة", "تاريخ", "جغرافيا", "اقتصاد"),
}
MAX_TOPICS = 12
MAX_TOPIC_CHARS = 60


def wikipedia_topics(source: KnowledgeSource) -> tuple[str, ...]:
    """The topics a source reads: its own, else the defaults in the wiki's language."""
    chosen = (source.metadata or {}).get("topics")
    if isinstance(chosen, (list, tuple)):
        cleaned = tuple(dict.fromkeys(" ".join(str(t).split())[:MAX_TOPIC_CHARS] for t in chosen if str(t).strip()))
        if cleaned:
            return cleaned[:MAX_TOPICS]
    return DEFAULT_TOPICS["ar" if _host(source).startswith("ar.") else "en"]


def reads_topics(source: KnowledgeSource) -> bool:
    """Whether :func:`wikipedia_topics` decides what this source reads: a Wikimedia site that names
    no article, category or search."""
    return WikipediaFetcher.is_wikimedia(source) and wikipedia_target(source)[0] == "topics"


def wikipedia_target(source: KnowledgeSource) -> tuple[str, str]:
    """``(kind, value)``: ``("page", title)``, ``("category", title)``, ``("search", query)`` or
    ``("topics", "")`` for articles on :func:`wikipedia_topics`."""
    query = _meta(source, "query")
    if query:
        return "search", query
    path = urlparse(source.uri).path
    if path.startswith("/wiki/"):
        title = unquote(path.removeprefix("/wiki/")).replace("_", " ").strip()
        if title and title.lower() not in {"main page", "main_page"}:
            return ("category", title) if title.lower().startswith("category:") else ("page", title)
    return "topics", ""


#: Who to reach about AURA's reads, put in the User-Agent where an API asks for one (Wikimedia's
#: User-Agent policy: a client without a way to contact its operator is throttled or blocked).
DEFAULT_SOURCE_CONTACT = "https://aura.aureon-ai.tech"


def contact_user_agent(contact: str) -> str:
    contact = " ".join((contact or "").split())[:200] or DEFAULT_SOURCE_CONTACT
    return f"AURA-KnowledgeRefresh/3.1 ({contact}) knowledge source reader"


class WikipediaFetcher(_ApiFetcher):
    name = "api:wikipedia"
    cap = 100

    #: Wikimedia projects whose articles carry plain-text extracts.
    projects = ("wikipedia.org", "wikibooks.org")
    #: Wikimedia asks API clients to send one request at a time and to wait when told to.
    pause_s = 0.2
    #: Waits after a 429 before giving up on the source; each honours ``Retry-After``, capped.
    retries = 3
    max_wait_s = 30.0

    def __init__(self, *, max_documents: int | None = None, http_factory: HttpFactory | None = None,
                 contact: str = "") -> None:
        user_agent = contact_user_agent(contact)
        super().__init__(max_documents=max_documents, http_factory=http_factory or (
            lambda hosts: GuardedHttp(allowed_hosts=hosts, respect_robots=False, user_agent=user_agent)
        ))
        self.user_agent = user_agent

    async def _get(self, http: GuardedHttp, api: str, params: dict[str, str]) -> dict[str, Any]:
        """One API call, waiting and trying again when the wiki answers 429 (too many requests)."""
        for attempt in range(self.retries + 1):
            page = await http.get(api, params={"maxlag": "5", **params}, accept="application/json",
                                  ok_statuses=(200, 429) if attempt < self.retries else (200,))
            if page.status == 200:
                body = search_json(page.text)
                # ``maxlag``: the wiki is behind and asks clients to slow down; it answers 200.
                if (body.get("error") or {}).get("code") != "maxlag" or attempt == self.retries:
                    return body
            await asyncio.sleep(self._wait(page.headers, attempt))
        return {}  # not reached: the last attempt raises or returns

    def _wait(self, headers: Any, attempt: int) -> float:
        raw = str((headers or {}).get("retry-after") or (headers or {}).get("Retry-After") or "")
        try:
            wait = float(raw)
        except ValueError:
            wait = 2.0 * (2 ** attempt)
        return max(0.0, min(wait, self.max_wait_s))

    @classmethod
    def is_wikimedia(cls, source: KnowledgeSource) -> bool:
        host = _host(source)
        return any(host == p or host.endswith(f".{p}") for p in cls.projects) and host != "wikipedia.org"

    def matches(self, source: KnowledgeSource) -> bool:
        return self.is_wikimedia(source)

    @staticmethod
    def api_host(source: KnowledgeSource) -> str:
        """The wiki's own host: ``en.m.wikipedia.org`` and ``www.``-prefixed forms become
        ``en.wikipedia.org``; the bare ``wikibooks.org`` portal becomes ``en.wikibooks.org``."""
        host = (urlparse(source.uri).hostname or "").lower().removeprefix("www.")
        host = host.replace(".m.wikipedia.org", ".wikipedia.org").replace(".m.wikibooks.org", ".wikibooks.org")
        return "en.wikibooks.org" if host == "wikibooks.org" else host

    async def fetch(self, source: KnowledgeSource) -> list[FetchedDocument]:
        host = self.api_host(source)
        async with self._http_factory((host,)) as http:
            documents = await self._fetch(source, http, self._limit(source), api=f"https://{host}/w/api.php")
        logger.info("api source fetched",
                    extra={"source": source.id, "fetcher": self.name, "documents": len(documents)})
        return documents

    async def _search(self, http: GuardedHttp, api: str, query: str, limit: int) -> list[str]:
        body = await self._get(http, api, {
            "action": "query", "format": "json", "formatversion": "2", "list": "search",
            "srsearch": query, "srnamespace": "0", "srlimit": str(min(limit, 500)),
        })
        return [str(row["title"]) for row in (body.get("query") or {}).get("search", []) if row.get("title")]

    async def _titles(self, source: KnowledgeSource, http: GuardedHttp, limit: int, api: str) -> list[str]:
        kind, value = wikipedia_target(source)
        if kind == "page":
            return [value]
        if kind == "search":
            return (await self._search(http, api, value, limit))[:limit]
        if kind == "topics":
            topics = wikipedia_topics(source)
            share = max(1, -(-limit // len(topics)))  # an equal share each, rounded up
            found: list[str] = []
            for topic in topics:
                await asyncio.sleep(self.pause_s)
                found.extend(await self._search(http, api, topic, share))
            return list(dict.fromkeys(found))[:limit]
        body = await self._get(http, api, {
            "action": "query", "format": "json", "formatversion": "2", "list": "categorymembers",
            "cmtitle": value, "cmnamespace": "0", "cmlimit": str(min(limit, 500)),
        })
        members = (body.get("query") or {}).get("categorymembers", [])
        return [str(row["title"]) for row in members if row.get("title")][:limit]

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int,  # type: ignore[override]
                     api: str = "") -> list[FetchedDocument]:
        titles = await self._titles(source, http, limit, api)

        async def one(title: str) -> FetchedDocument | None:
            await asyncio.sleep(self.pause_s)
            body = await self._get(http, api, {
                "action": "query", "format": "json", "formatversion": "2", "prop": "extracts|info",
                "explaintext": "1", "inprop": "url", "redirects": "1", "titles": title,
            })
            pages = (body.get("query") or {}).get("pages") or []
            page = pages[0] if pages else {}
            extract = str(page.get("extract") or "").strip()
            if not extract or page.get("missing"):
                return None
            page_title = str(page.get("title") or title)
            return self._doc(
                source, f"wiki:{page.get('pageid') or quote(page_title)}", title=page_title,
                content=f"{page_title}\n\n{extract}", uri=str(page.get("fullurl") or source.uri),
                content_type="text/plain", lastrevid=page.get("lastrevid"),
            )

        # One at a time, as Wikimedia asks: the 2026-12-14 refresh read two at a time and Arabic
        # Wikipedia answered 429.
        documents = [d for d in [await one(t) for t in titles] if d is not None]
        return documents[:limit]


# -- OpenAlex ------------------------------------------------------------------------------------

OPENALEX_DEFAULT_FILTER = "is_oa:true,has_abstract:true"


def openalex_params(source: KnowledgeSource) -> dict[str, str]:
    filter_ = _meta(source, "filter") or _query_param(source, "filter")
    search = _meta(source, "query") or _query_param(source, "search")
    params = {"filter": filter_ or OPENALEX_DEFAULT_FILTER, "sort": "publication_date:desc"}
    if "has_abstract" not in params["filter"]:
        params["filter"] += ",has_abstract:true"
    if search:
        params["search"] = search
        params.pop("sort")
    return params


def _abstract(inverted: Any) -> str:
    if not isinstance(inverted, dict):
        return ""
    positions = [(pos, word) for word, places in inverted.items() for pos in (places or [])]
    return " ".join(word for _pos, word in sorted(positions))


#: OpenAlex asks for an API key on every call since February 2026 (free at openalex.org; a call
#: without one gets a small daily allowance, then 401 or 409).
OPENALEX_KEY_SETTING = "AURA_LEARNING_OPENALEX_API_KEY"


class OpenAlexFetcher(_ApiFetcher):
    name = "api:openalex"
    hosts = frozenset({"openalex.org", "api.openalex.org"})
    api_hosts = ("api.openalex.org",)

    def __init__(self, *, max_documents: int | None = None, http_factory: HttpFactory | None = None,
                 api_key: str = "") -> None:
        super().__init__(max_documents=max_documents, http_factory=http_factory)
        self._api_key = (api_key or "").strip()

    async def _page(self, http: GuardedHttp, params: dict[str, str]) -> dict[str, Any]:
        if self._api_key:
            params = {**params, "api_key": self._api_key}
        page = await http.get("https://api.openalex.org/works", params=params, accept="application/json",
                              ok_statuses=(200, 401, 403, 409, 429))
        if page.status in (401, 403):
            raise SourceSetupError(
                f"OpenAlex refused the API key; check {OPENALEX_KEY_SETTING}" if self._api_key
                else f"OpenAlex needs an API key: set {OPENALEX_KEY_SETTING}"
            )
        if page.status in (409, 429):
            raise SourceSetupError(
                "OpenAlex's daily allowance for this key is used up" if self._api_key
                else f"OpenAlex's allowance without a key is used up: set {OPENALEX_KEY_SETTING}"
            )
        return search_json(page.text)

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        documents: list[FetchedDocument] = []
        cursor = "*"
        while len(documents) < limit and cursor:
            body = await self._page(http, {
                **openalex_params(source), "per-page": str(min(100, limit - len(documents))), "cursor": cursor,
            })
            results = body.get("results") or []
            for work in results:
                work_id = str(work.get("id") or "").rsplit("/", 1)[-1]
                abstract = _abstract(work.get("abstract_inverted_index"))
                title = _text(work.get("display_name") or work.get("title"))
                if not work_id or not abstract:
                    continue
                venue = (((work.get("primary_location") or {}).get("source") or {}).get("display_name")) or ""
                authors = ", ".join(
                    str((a.get("author") or {}).get("display_name") or "") for a in (work.get("authorships") or [])[:10]
                )
                content = "\n".join(filter(None, [
                    title, f"Authors: {authors}" if authors else "",
                    f"Published: {venue} {work.get('publication_date') or ''}".strip(), "", abstract,
                ]))
                licence = ((work.get("best_oa_location") or {}).get("license")) or ""
                documents.append(self._doc(
                    source, f"openalex:{work_id}", title=title or work_id, content=content,
                    uri=str(work.get("doi") or work.get("id")), openalex_id=work_id, doi=work.get("doi"),
                    article_license=licence, published=work.get("publication_date"), content_type="application/json",
                ))
                if len(documents) >= limit:
                    break
            cursor = (body.get("meta") or {}).get("next_cursor") if results else None
        return documents


# -- GitHub --------------------------------------------------------------------------------------

_DOC_FILE = re.compile(r"\.(md|mdx|markdown|rst|txt|adoc)$", re.I)
_SKIP_DIRS = ("node_modules/", "vendor/", "third_party/", ".github/", "test/", "tests/", "fixtures/")


def github_repo(source: KnowledgeSource) -> tuple[str, str] | None:
    parts = [p for p in urlparse(source.uri).path.split("/") if p]
    if len(parts) < 2:
        return None
    return parts[0], parts[1].removesuffix(".git")


class GitHubRepoFetcher(_ApiFetcher):
    name = "api:github"
    hosts = frozenset({"github.com"})
    api_hosts = ("api.github.com", "raw.githubusercontent.com")
    cap = 150

    def matches(self, source: KnowledgeSource) -> bool:
        return _host(source) == "github.com" and github_repo(source) is not None

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        repo = github_repo(source)
        if repo is None:
            raise ValidationError("a GitHub source must name a repository: github.com/<owner>/<repo>")
        owner, name = repo
        info = search_json((await http.get(f"https://api.github.com/repos/{owner}/{name}",
                                           accept="application/vnd.github+json")).text)
        branch = str(info.get("default_branch") or "main")
        tree = search_json((await http.get(
            f"https://api.github.com/repos/{owner}/{name}/git/trees/{quote(branch)}", params={"recursive": "1"},
            accept="application/vnd.github+json",
        )).text)
        paths = [
            str(item["path"]) for item in tree.get("tree") or []
            if item.get("type") == "blob" and _DOC_FILE.search(str(item.get("path")))
            and not any(f"/{d}" in f"/{item['path']}" for d in _SKIP_DIRS)
            and int(item.get("size") or 0) <= source.max_bytes_per_document
        ]
        # README first, then the docs folder, then the rest, shallow paths before deep ones.
        paths.sort(key=lambda p: (not p.lower().startswith("readme"), not p.lower().startswith("docs/"),
                                  p.count("/"), p.lower()))
        semaphore = asyncio.Semaphore(4)

        async def one(path: str) -> FetchedDocument | None:
            async with semaphore:
                try:
                    page = await http.get(f"https://raw.githubusercontent.com/{owner}/{name}/{quote(branch)}/{quote(path)}")
                except Exception:
                    return None
            if len(page.text.split()) < 20:
                return None
            return self._doc(
                source, f"github:{path}", title=f"{owner}/{name}: {path}", content=page.text,
                uri=f"https://github.com/{owner}/{name}/blob/{branch}/{path}", path=path, branch=branch,
                content_type="text/markdown",
            )

        documents = [d for d in await asyncio.gather(*(one(p) for p in paths[:limit])) if d is not None]
        return documents[:limit]


# -- Stack Exchange ------------------------------------------------------------------------------


def stackexchange_site(source: KnowledgeSource) -> str:
    """The Stack Exchange site key: ``metadata["site"]``, the URI's ``site=``, a
    ``<name>.stackexchange.com`` host, else ``stackoverflow``."""
    site = _meta(source, "site") or _query_param(source, "site")
    if site:
        return site
    host = _host(source)
    if host.endswith(".stackexchange.com") and host != "api.stackexchange.com":
        return host.removesuffix(".stackexchange.com")
    if host in {"serverfault.com", "superuser.com", "askubuntu.com", "mathoverflow.net"}:
        return host.split(".")[0]
    return "stackoverflow"


class StackExchangeFetcher(_ApiFetcher):
    name = "api:stackexchange"
    hosts = frozenset({"stackoverflow.com", "api.stackexchange.com", "serverfault.com", "superuser.com",
                       "askubuntu.com"})
    api_hosts = ("api.stackexchange.com",)
    cap = 100
    #: Without an app key the API allows 300 calls a day per address; one refresh uses two.
    _page = 100

    def matches(self, source: KnowledgeSource) -> bool:
        host = _host(source)
        return host in self.hosts or host.endswith(".stackexchange.com")

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        site = stackexchange_site(source)
        params = {"order": "desc", "sort": "votes", "site": site, "pagesize": str(min(limit, self._page)),
                  "filter": "withbody"}
        tagged = _meta(source, "tags") or _meta(source, "query")
        if tagged:
            params["tagged"] = tagged
        body = search_json((await http.get("https://api.stackexchange.com/2.3/questions", params=params,
                                           accept="application/json")).text)
        questions = [q for q in body.get("items") or [] if q.get("question_id") and q.get("body")][:limit]
        answers: dict[int, list[dict[str, Any]]] = {}
        answered = [str(q["question_id"]) for q in questions if q.get("answer_count")]
        if answered:
            reply = search_json((await http.get(
                f"https://api.stackexchange.com/2.3/questions/{';'.join(answered)}/answers",
                params={"order": "desc", "sort": "votes", "site": site, "pagesize": "100", "filter": "withbody"},
                accept="application/json",
            )).text)
            for answer in reply.get("items") or []:
                answers.setdefault(int(answer.get("question_id") or 0), []).append(answer)
        documents: list[FetchedDocument] = []
        for question in questions:
            qid = int(question["question_id"])
            best = sorted(answers.get(qid, []), key=lambda a: (not a.get("is_accepted"), -int(a.get("score") or 0)))[:2]
            title = _text(question.get("title"))
            parts = [title, f"Tags: {', '.join(question.get('tags') or [])}", "", _text(question.get("body"))]
            for answer in best:
                label = "Accepted answer" if answer.get("is_accepted") else "Answer"
                parts += ["", f"{label} (score {answer.get('score', 0)}):", _text(answer.get("body"))]
            documents.append(self._doc(
                source, f"se:{site}:{qid}", title=title or str(qid), content="\n".join(parts),
                uri=str(question.get("link") or f"https://{site}.com/q/{qid}"), site=site,
                score=question.get("score"), content_type="text/html", article_license="cc-by-sa-4.0",
            ))
        return documents


# -- Hugging Face --------------------------------------------------------------------------------


def huggingface_target(source: KnowledgeSource) -> tuple[str, str]:
    """``("collection", "<owner>/<slug>")``, ``("dataset", "<owner>/<name>")`` or ``("datasets", search)``."""
    parts = [p for p in urlparse(source.uri).path.split("/") if p]
    if len(parts) >= 3 and parts[0] == "collections":
        return "collection", f"{parts[1]}/{parts[2]}"
    if len(parts) >= 3 and parts[0] == "datasets":
        return "dataset", f"{parts[1]}/{parts[2]}"
    return "datasets", _meta(source, "query") or _query_param(source, "search")


class HuggingFaceFetcher(_ApiFetcher):
    name = "api:huggingface"
    hosts = frozenset({"huggingface.co"})
    api_hosts = ("huggingface.co",)
    cap = 100

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        kind, value = huggingface_target(source)
        if kind == "dataset":
            ids = [value]
        elif kind == "collection":
            body = search_json((await http.get(f"https://huggingface.co/api/collections/{value}",
                                               accept="application/json")).text)
            ids = [str(i.get("id")) for i in body.get("items") or [] if i.get("type") == "dataset" and i.get("id")]
        else:
            params = {"sort": "downloads", "direction": "-1", "limit": str(limit)}
            if value:
                params["search"] = value
            if _meta(source, "filter"):
                params["filter"] = _meta(source, "filter")
            listed = (await http.get("https://huggingface.co/api/datasets", params=params,
                                     accept="application/json")).text
            import json

            try:
                rows = json.loads(listed)
            except ValueError as exc:
                raise ValidationError("the API answered with something that is not JSON") from exc
            ids = [str(r.get("id")) for r in rows if isinstance(r, dict) and r.get("id")]
        semaphore = asyncio.Semaphore(4)

        async def one(dataset: str) -> FetchedDocument | None:
            async with semaphore:
                try:
                    card = await http.get(f"https://huggingface.co/datasets/{dataset}/raw/main/README.md")
                except Exception:
                    return None
            text = re.sub(r"\A---\n.*?\n---\n", "", card.text, flags=re.S).strip()
            if len(text.split()) < 20:
                return None
            return self._doc(
                source, f"hf:{dataset}", title=f"Dataset card: {dataset}", content=f"{dataset}\n\n{text}",
                uri=f"https://huggingface.co/datasets/{dataset}", dataset=dataset, content_type="text/markdown",
            )

        documents = [d for d in await asyncio.gather(*(one(i) for i in ids[:limit])) if d is not None]
        return documents[:limit]


# -- World Bank ----------------------------------------------------------------------------------


def _cdata(value: Any) -> str:
    if isinstance(value, dict):
        value = value.get("cdata!") or next(iter(value.values()), "")
    return _text(value)


class WorldBankFetcher(_ApiFetcher):
    name = "api:worldbank"
    hosts = frozenset({"worldbank.org", "documents.worldbank.org"})
    api_hosts = ("search.worldbank.org",)
    _page = 100

    async def _fetch(self, source: KnowledgeSource, http: GuardedHttp, limit: int) -> list[FetchedDocument]:
        documents: list[FetchedDocument] = []
        offset = 0
        while len(documents) < limit:
            params = {"format": "json", "rows": str(min(self._page, limit - len(documents))), "os": str(offset),
                      "fl": "display_title,abstracts,docdt,docty,url,lang", "sort": "docdt", "order": "desc",
                      "lang_exact": "English"}
            if _meta(source, "query"):
                params["qterm"] = _meta(source, "query")
            body = search_json((await http.get("https://search.worldbank.org/api/v3/wds", params=params,
                                               accept="application/json")).text)
            rows = [r for key, r in (body.get("documents") or {}).items() if key != "facets" and isinstance(r, dict)]
            if not rows:
                break
            offset += len(rows)
            for row in rows:
                title, abstract = _text(row.get("display_title")), _cdata(row.get("abstracts"))
                if not row.get("id") or not abstract:
                    continue
                kind, date = _text(row.get("docty")), _text(row.get("docdt"))[:10]
                content = "\n".join(filter(None, [title, f"{kind} {date}".strip(), "", abstract]))
                documents.append(self._doc(
                    source, f"wb:{row['id']}", title=title, content=content,
                    uri=str(row.get("url") or f"https://documents.worldbank.org/en/publication/documents-reports/documentdetail/{row['id']}"),
                    doc_type=kind, date=date, content_type="application/json",
                ))
            if offset >= int(body.get("total") or 0):
                break
        return documents[:limit]
