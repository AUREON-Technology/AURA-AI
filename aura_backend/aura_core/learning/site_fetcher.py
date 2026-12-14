"""The default reader for a web or feed knowledge source: the site's content, not one page.

Until 2026-12-14 a ``web``, ``rss`` or ``api`` source was fetched as exactly one URL -- usually a
home page of menus -- and stored as one document. The owner asked for a proper default for every
source ("Add fetcher for all sources by default"). :class:`SiteFetcher` reads a source the way a
person would find its content, first match wins:

1. **feed** -- the source URI is an RSS or Atom feed, or its page advertises one
   (``<link rel="alternate" type="application/rss+xml">``): one document per item, reading the
   item's page when the feed only carries a summary;
2. **sitemap** -- the site lists its pages in ``robots.txt`` ``Sitemap:`` lines,
   ``/sitemap.xml`` or ``/sitemap_index.xml``: the newest pages first, kept under the source's
   own path when the source URI has one;
3. **crawl** -- otherwise the links on the source page that stay on the same site and under the
   same path, two levels deep;

and the source page itself is kept as a document too when it has real text. A non-HTML answer
that is not a feed (an ``api`` source's JSON, a text file) stays one document, as before.

A source can choose for itself with ``metadata["fetcher"]`` (``feed``, ``sitemap``, ``crawl`` or
``page`` for the old single page), and point at ``metadata["feed_url"]`` or
``metadata["sitemap_url"]``. Every request goes through :class:`GuardedHttp`, so the same-site,
public-address, robots.txt and redirect rules hold for every page read.
"""

from __future__ import annotations

import asyncio
import hashlib
import html
import re
import time
import xml.etree.ElementTree as ET
from collections import deque
from functools import lru_cache
from html.parser import HTMLParser
from typing import Any, Callable, Iterable, Sequence
from urllib.parse import urldefrag, urljoin, urlparse

from ..domain.errors import ValidationError
from ..domain.identifiers import DocumentId
from ..domain.knowledge import KnowledgeSource
from ..observability.logging import get_logger
from .sources import FetchedDocument, HttpSourceFetcher
from .web_fetch import FetchedPage, GuardedHttp, site_hosts

__all__ = [
    "SiteFetcher",
    "extract_text",
    "extract_title",
    "parse_feed",
    "parse_sitemap",
    "page_links",
    "feed_links",
    "safe_xml",
    "SITE_MODES",
]

logger = get_logger("aura.learning.site")

SITE_MODES = ("feed", "sitemap", "crawl", "page")
#: Elements whose content is page furniture or code, never the page's text. A structural one left
#: open to the end of the page (a ``<form>`` with no ``</form>``) is kept, as before: dropping the
#: rest of the page for one missing closing tag would lose real content.
_SKIP_TAGS = frozenset({"script", "style", "noscript", "svg", "template", "iframe", "nav", "header",
                        "footer", "aside", "form"})
#: Raw-text elements: the HTML parser reads everything up to their closing tag as code.
_RAW_TAGS = frozenset({"script", "style"})
_MAIN_TAGS = frozenset({"main", "article"})
_BLOCK_TAGS = frozenset({"p", "div", "section", "br", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6",
                         "tr", "table", "blockquote", "pre", "dd", "dt"})
#: ``[^<>]`` rather than ``[^>]``: a ``<`` with no ``>`` after it then costs one step to the next
#: ``<``, not a scan to the end of the text, so stripping tags stays linear in the text's length.
_TAG = re.compile(r"<[^<>]*>")
#: Text inside ``<main>`` or ``<article>`` replaces the whole page's text when it is at least this
#: long: shorter, and the element is a teaser box rather than the page's content.
_MAIN_MIN_CHARS = 200
_FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+json", "application/xml",
               "text/xml")
#: File types a crawl never opens: they are not text a person reads.
_SKIP_EXTENSIONS = re.compile(
    r"\.(png|jpe?g|gif|webp|svg|ico|css|js|mjs|map|woff2?|ttf|eot|mp[34]|m4a|wav|avi|mov|webm|zip|gz|tgz|"
    r"rar|7z|exe|dmg|apk|iso|pdf|docx?|xlsx?|pptx?)$",
    re.I,
)
_MIN_WORDS = 40


#: A document type declaration that only names an outside DTD, with no internal subset (``[...]``),
#: as PubMed's E-utilities put at the top of every answer. It declares no entities, and the parser
#: never fetches the DTD it names, so it is removed and the document read.
_EXTERNAL_DOCTYPE = re.compile(r"<!DOCTYPE[^\[\]<>]*>", re.I)


def safe_xml(text: str) -> ET.Element:
    """Parse XML from a site, refusing entity declarations and internal DTD subsets (entity
    expansion). A bare reference to an outside DTD is allowed: it is removed before parsing."""
    body = text.lstrip()
    if "<!entity" in body.lower():
        raise ValidationError("XML with an entity declaration is refused")
    head = body[:4096]
    match = _EXTERNAL_DOCTYPE.search(head)
    if match is not None:
        body = body[:match.start()] + body[match.end():]
        head = body[:4096]
    if "<!doctype" in head.lower():
        raise ValidationError("XML with a document type declaration is refused")
    return ET.fromstring(body.encode("utf-8"))


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", value or ""))).strip()


class _PageParser(HTMLParser):
    """One pass over an HTML page: its readable text, title and links.

    Replaces regular expressions that scanned from every ``<nav``/``<article``/``<h1`` to the end of
    the page looking for the closing tag: on a page with many such tags left open (custom elements
    such as ``<nav-item>`` count, since ``\\b`` matches before the hyphen) that was quadratic, and a
    2.5 MB page held the interpreter for over a minute. The 2026-12-14 refresh lost its worker that
    way: the server stops a worker that does not answer its health check within 5 seconds. This
    parser reads the page once, and it is Python code, so other threads keep running meanwhile.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        #: (text, open skip regions, inside main/article)
        self.pieces: list[tuple[str, tuple[int, ...], bool]] = []
        self.closed: set[int] = set()
        self.title = ""
        self.og_title = ""
        self.h1 = ""
        self.hrefs: list[str] = []
        self.link_tags: list[dict[str, str]] = []
        self._skip: list[tuple[str, int]] = []
        self._regions: tuple[int, ...] = ()
        self._main = 0
        self._raw = ""
        self._in_title = False
        self._h1_depth = 0
        self._h1_done = False
        self._next_region = 0

    def _add(self, text: str) -> None:
        self.pieces.append((text, self._regions, self._main > 0))

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {k.lower(): (v or "") for k, v in attrs}
        if tag == "a":
            href = values.get("href", "").strip()
            if href and not href.startswith("#"):
                self.hrefs.append(href)
        elif tag == "link":
            self.link_tags.append(values)
        elif tag == "meta" and values.get("property", "").lower() == "og:title" and not self.og_title:
            self.og_title = values.get("content", "")
        elif tag == "title":
            self._in_title = True
        elif tag == "h1" and not self._h1_done:
            self._h1_depth += 1
        if tag in _RAW_TAGS:
            self._raw = tag
        if tag in _SKIP_TAGS:
            self._next_region += 1
            self._skip.append((tag, self._next_region))
            self._regions = tuple(region for _t, region in self._skip)
        if tag in _MAIN_TAGS:
            self._main += 1
        self._add("\n" if tag in _BLOCK_TAGS else " ")

    def handle_endtag(self, tag: str) -> None:
        self._add("\n" if tag in _BLOCK_TAGS else " ")
        if tag == self._raw:
            self._raw = ""
        if tag == "title":
            self._in_title = False
        elif tag == "h1" and self._h1_depth:
            self._h1_depth -= 1
            self._h1_done = self._h1_done or (self._h1_depth == 0 and bool(self.h1.strip()))
        if tag in _MAIN_TAGS and self._main:
            self._main -= 1
        if tag in _SKIP_TAGS:
            for index in range(len(self._skip) - 1, -1, -1):
                if self._skip[index][0] == tag:
                    self.closed.update(region for _t, region in self._skip[index:])
                    del self._skip[index:]
                    self._regions = tuple(region for _t, region in self._skip)
                    break

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title += data
        if self._h1_depth and not self._h1_done:
            self.h1 += data
        if self._raw:
            return
        self._add(data)

    def text(self) -> str:
        kept = [(text, main) for text, regions, main in self.pieces
                if not any(region in self.closed for region in regions)]
        main_text = "".join(text for text, main in kept if main)
        body = main_text if len(main_text.strip()) >= _MAIN_MIN_CHARS else "".join(text for text, _m in kept)
        lines = (re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in body.split("\n"))
        return "\n".join(line for line in lines if line)


@lru_cache(maxsize=4)
def _parse(raw: str) -> _PageParser:
    """The parsed page, cached: one page is asked for its text, title and links in turn."""
    parser = _PageParser()
    try:
        parser.feed(raw)
        parser.close()
    except Exception:  # pragma: no cover - HTMLParser is lenient; keep what was read so far
        pass
    return parser


def extract_title(raw: str, fallback: str) -> str:
    page = _parse(raw)
    for candidate in (page.og_title, page.title, page.h1):
        cleaned = _clean(candidate)
        if cleaned:
            return cleaned[:200]
    return fallback[:200]


def extract_text(raw: str) -> str:
    """Readable text of an HTML page: menus, headers, footers and scripts removed, the ``<main>`` or
    ``<article>`` part preferred when the page has one, paragraphs kept on their own lines."""
    return _parse(raw).text()


def _canonical(url: str) -> str:
    return urldefrag(url)[0]


def page_links(raw: str, base: str, keep: Callable[[str], bool]) -> list[str]:
    seen: dict[str, None] = {}
    for href in _parse(raw).hrefs:
        url = _canonical(urljoin(base, href))
        if url not in seen and keep(url):
            seen[url] = None
    return list(seen)


def feed_links(raw: str, base: str) -> list[str]:
    """Feeds a page advertises with ``<link rel="alternate" type="application/rss+xml" ...>``."""
    found: list[str] = []
    for attrs in _parse(raw).link_tags:
        if "alternate" in attrs.get("rel", "").lower() and attrs.get("type", "").lower() in _FEED_TYPES[:2]:
            if attrs.get("href"):
                found.append(urljoin(base, attrs["href"]))
    return found


def _is_feed(page: FetchedPage) -> bool:
    head = page.text.lstrip()[:600].lower()
    return ("rss" in page.content_type or "atom" in page.content_type
            or head.startswith("<rss") or "<feed" in head[:300]
            or (head.startswith("<?xml") and ("<rss" in head or "<feed" in head)))


def parse_feed(text: str) -> list[dict[str, str]]:
    """Items of an RSS 2.0, RSS 1.0 or Atom feed: ``title``, ``link``, ``content`` and ``published``."""
    root = safe_xml(text)
    items: list[dict[str, str]] = []
    for node in root.iter():
        if _local(node.tag) not in {"item", "entry"}:
            continue
        item = {"title": "", "link": "", "content": "", "published": ""}
        summary = ""
        for child in node:
            name = _local(child.tag)
            value = "".join(child.itertext())
            if name == "title":
                item["title"] = _clean(value)
            elif name == "link":
                href = child.get("href")
                rel = (child.get("rel") or "alternate").lower()
                if href and rel == "alternate":
                    item["link"] = href.strip()
                elif not href and value.strip():
                    item["link"] = value.strip()
            elif name in {"encoded", "content"}:
                item["content"] = value
            elif name in {"description", "summary"}:
                summary = value
            elif name in {"pubdate", "published", "updated", "date"} and not item["published"]:
                item["published"] = value.strip()
        if not item["content"]:
            item["content"] = summary
        items.append(item)
    return items


def parse_sitemap(text: str) -> tuple[list[tuple[str, str]], list[str]]:
    """``([(page url, lastmod)], [child sitemap urls])`` of a sitemap or sitemap index."""
    root = safe_xml(text)
    pages: list[tuple[str, str]] = []
    children: list[str] = []
    for node in root:
        name = _local(node.tag)
        loc = lastmod = ""
        for child in node:
            if _local(child.tag) == "loc":
                loc = (child.text or "").strip()
            elif _local(child.tag) == "lastmod":
                lastmod = (child.text or "").strip()
        if not loc:
            continue
        if name == "sitemap":
            children.append(loc)
        elif name == "url":
            pages.append((loc, lastmod))
    return pages, children


def _words(text: str) -> int:
    return len(text.split())


class SiteFetcher:
    """Reads a web, feed or plain-URL source as many documents (see the module docstring)."""

    name = "site"

    def __init__(
        self,
        *,
        max_pages: int = 100,
        concurrency: int = 4,
        time_budget_s: float = 300.0,
        max_child_sitemaps: int = 5,
        crawl_depth: int = 2,
        http_factory: Callable[[Iterable[str]], GuardedHttp] | None = None,
    ) -> None:
        self._max_pages = max_pages
        self._concurrency = concurrency
        self._time_budget = time_budget_s
        self._max_child_sitemaps = max_child_sitemaps
        self._crawl_depth = crawl_depth
        self._http_factory = http_factory or (lambda hosts: GuardedHttp(allowed_hosts=hosts))

    def _limit(self, source: KnowledgeSource) -> int:
        return max(0, min(source.max_documents, int((source.metadata or {}).get("max_pages") or self._max_pages)))

    async def fetch(self, source: KnowledgeSource) -> list[FetchedDocument]:
        meta = source.metadata or {}
        HttpSourceFetcher._assert_fetchable(source.uri)  # https, no private or metadata host
        mode = str(meta.get("fetcher") or "").strip().lower()
        if mode and mode not in SITE_MODES:
            mode = ""
        hosts = site_hosts(source.uri)
        limit = self._limit(source)
        deadline = time.monotonic() + self._time_budget
        async with self._http_factory(hosts) as http:
            documents, used = await self._read(source, http, mode, limit, deadline)
        logger.info("site source fetched",
                    extra={"source": source.id, "fetcher": f"site:{used}", "documents": len(documents)})
        return documents

    async def _read(self, source: KnowledgeSource, http: GuardedHttp, mode: str, limit: int,
                    deadline: float) -> tuple[list[FetchedDocument], str]:
        meta = source.metadata or {}
        start: FetchedPage | None = None
        start_error: Exception | None = None
        try:
            start = await http.get(source.uri, accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
        except Exception as exc:  # the sitemap may still be readable when the page is refused
            start_error = exc

        if mode == "page":
            if start is None:
                raise start_error  # type: ignore[misc]
            return [self._single(source, start)], "page"

        # 1. feed
        feed_urls: list[str] = []
        if meta.get("feed_url"):
            feed_urls.append(str(meta["feed_url"]))
        if start is not None and _is_feed(start):
            documents = await self._from_feed(source, http, start, limit, deadline)
            return documents, "feed"
        if start is not None and start.is_html and mode in {"", "feed"}:
            feed_urls += [u for u in feed_links(start.text, start.url) if http.allows(u)]
        if mode in {"", "feed"}:
            for url in feed_urls[:2]:
                try:
                    feed = await http.get(url, accept="application/rss+xml,application/atom+xml,application/xml")
                    documents = await self._from_feed(source, http, feed, limit - 1, deadline)
                except Exception as exc:
                    logger.info("feed unreadable", extra={"source": source.id, "error": type(exc).__name__})
                    continue
                if documents:
                    return self._with_root(source, start, documents, limit), "feed"

        # A non-HTML answer that is not a feed (JSON from an api source, a text file): one document.
        if start is not None and not start.is_html and mode == "":
            return [self._single(source, start)], "page"

        # 2. sitemap
        if mode in {"", "sitemap"}:
            documents = await self._from_sitemap(source, http, limit - (1 if start else 0), deadline)
            if documents:
                return self._with_root(source, start, documents, limit), "sitemap"

        # 3. crawl
        if start is None:
            raise start_error  # type: ignore[misc]
        if mode in {"", "crawl"}:
            documents = await self._crawl(source, http, start, limit - 1, deadline)
            if documents:
                return self._with_root(source, start, documents, limit), "crawl"
        return [self._single(source, start)], "page"

    # -- documents --------------------------------------------------------------------------

    def _doc_id(self, source: KnowledgeSource, url: str) -> DocumentId:
        return DocumentId(f"{source.id}:{hashlib.sha256(_canonical(url).encode()).hexdigest()[:16]}")

    def _single(self, source: KnowledgeSource, page: FetchedPage) -> FetchedDocument:
        if page.is_html:
            title, content = extract_title(page.text, source.name or source.id), extract_text(page.text)
        else:
            title, content = source.name or source.id, page.text.strip()
        return FetchedDocument(
            title=title, content=content, document_id=DocumentId(f"{source.id}:root"), uri=source.uri,
            metadata={"content_type": page.content_type, "fetcher": "site:page"},
        )

    def _html_document(self, source: KnowledgeSource, page: FetchedPage, mode: str,
                       **extra: str) -> FetchedDocument | None:
        if not page.is_html:
            return None
        content = extract_text(page.text)
        if _words(content) < _MIN_WORDS:
            return None
        metadata: dict[str, Any] = {"content_type": page.content_type, "fetcher": f"site:{mode}", "page_url": page.url}
        metadata.update({k: v for k, v in extra.items() if v})
        return FetchedDocument(
            title=extract_title(page.text, page.url), content=content,
            document_id=self._doc_id(source, page.url), uri=page.url, metadata=metadata,
        )

    def _with_root(self, source: KnowledgeSource, start: FetchedPage | None,
                   documents: list[FetchedDocument], limit: int) -> list[FetchedDocument]:
        """The source page itself first, when it has real text and is not already among them."""
        if start is None or not start.is_html or _words(extract_text(start.text)) < 150:
            return documents[:limit]
        single = self._single(source, start)
        mode = documents[0].metadata.get("fetcher", "site:page") if documents else "site:page"
        root = FetchedDocument(title=single.title, content=single.content, document_id=single.document_id,
                               uri=single.uri, metadata={**single.metadata, "fetcher": mode})
        urls = {d.uri for d in documents}
        if _canonical(start.url) in urls or source.uri in urls:
            return documents[:limit]
        return [root, *documents][:limit]

    async def _pages(self, source: KnowledgeSource, http: GuardedHttp, urls: Sequence[str], mode: str,
                     limit: int, deadline: float, lastmods: dict[str, str] | None = None) -> list[FetchedDocument]:
        """Read ``urls`` a few at a time until ``limit`` documents or the time budget."""
        documents: list[FetchedDocument] = []
        semaphore = asyncio.Semaphore(self._concurrency)

        async def one(url: str) -> FetchedDocument | None:
            async with semaphore:
                if time.monotonic() > deadline or len(documents) >= limit:
                    return None
                try:
                    page = await http.get(url)
                except Exception as exc:
                    logger.debug("page unreadable", extra={"source": source.id, "error": type(exc).__name__})
                    return None
                # Parsed in a worker thread: a large page then never stalls the event loop, so the
                # server keeps answering other requests while a refresh reads a site.
                return await asyncio.to_thread(self._html_document, source, page, mode,
                                               lastmod=(lastmods or {}).get(url, ""))

        batch = self._concurrency * 4
        for index in range(0, len(urls), batch):
            if time.monotonic() > deadline or len(documents) >= limit:
                break
            for document in await asyncio.gather(*(one(u) for u in urls[index:index + batch])):
                if document is not None and len(documents) < limit:
                    documents.append(document)
        return documents

    async def _from_feed(self, source: KnowledgeSource, http: GuardedHttp, feed: FetchedPage, limit: int,
                         deadline: float) -> list[FetchedDocument]:
        documents: list[FetchedDocument] = []
        to_read: list[str] = []
        for item in parse_feed(feed.text)[: max(limit * 2, limit)]:
            content = extract_text(item["content"]) if "<" in item["content"] else _clean(item["content"])
            link = urljoin(feed.url, item["link"]) if item["link"] else ""
            if _words(content) >= 120 or not (link and http.allows(link)):
                if not (item["title"] or content):
                    continue
                documents.append(FetchedDocument(
                    title=(item["title"] or link or source.id)[:200],
                    content="\n".join(part for part in (item["title"], content) if part),
                    document_id=self._doc_id(source, link or f"{feed.url}#{item['title']}"),
                    uri=link or feed.url,
                    metadata={"content_type": "application/rss+xml", "fetcher": "site:feed",
                              "published": item["published"], "feed_url": feed.url},
                ))
            else:
                to_read.append(link)
            if len(documents) + len(to_read) >= limit:
                break
        if to_read:
            documents += await self._pages(source, http, to_read, "feed", limit - len(documents), deadline)
        return documents[:limit]

    async def _from_sitemap(self, source: KnowledgeSource, http: GuardedHttp, limit: int,
                            deadline: float) -> list[FetchedDocument]:
        meta = source.metadata or {}
        base = f"https://{urlparse(source.uri).hostname}"
        candidates: list[str] = []
        if meta.get("sitemap_url"):
            candidates.append(str(meta["sitemap_url"]))
        try:
            candidates += await http.robots_sitemaps(source.uri)
        except Exception:
            pass
        candidates += [f"{base}/sitemap.xml", f"{base}/sitemap_index.xml"]

        pages: list[tuple[str, str]] = []
        queue = deque(dict.fromkeys(u for u in candidates if http.allows(u)))
        opened = 0
        while queue and opened < self._max_child_sitemaps + 3 and time.monotonic() < deadline:
            url = queue.popleft()
            if url.endswith(".gz"):
                continue  # compressed sitemap files are not read
            opened += 1
            try:
                page = await http.get(url, accept="application/xml,text/xml")
                found, children = parse_sitemap(page.text)
            except Exception:
                continue
            pages += [(u, m) for u, m in found if http.allows(u)]
            queue.extend(c for c in children[: self._max_child_sitemaps] if http.allows(c))
            if pages and not children and len(pages) >= limit * 3:
                break
        if not pages:
            return []
        prefix = self._path_prefix(source)
        scoped = [(u, m) for u, m in pages if urlparse(u).path.startswith(prefix)] if prefix != "/" else pages
        chosen = sorted(dict(scoped or pages).items(), key=lambda pair: pair[1], reverse=True)
        urls = [u for u, _m in chosen if not _SKIP_EXTENSIONS.search(urlparse(u).path)]
        return await self._pages(source, http, urls, "sitemap", limit, deadline, lastmods=dict(chosen))

    @staticmethod
    def _path_prefix(source: KnowledgeSource) -> str:
        path = urlparse(source.uri).path or "/"
        if not path.endswith("/"):
            path = path.rsplit("/", 1)[0] + "/"
        return path

    async def _crawl(self, source: KnowledgeSource, http: GuardedHttp, start: FetchedPage, limit: int,
                     deadline: float) -> list[FetchedDocument]:
        prefix = self._path_prefix(source)
        start_url = _canonical(start.url)

        def keep(url: str) -> bool:
            path = urlparse(url).path or "/"
            return (http.allows(url) and path.startswith(prefix) and url != start_url
                    and not _SKIP_EXTENSIONS.search(path) and "?" not in url)

        documents: list[FetchedDocument] = []
        seen = {start_url}
        level = [u for u in page_links(start.text, start.url, keep) if u not in seen]
        for depth in range(self._crawl_depth):
            if not level or len(documents) >= limit or time.monotonic() > deadline:
                break
            seen.update(level)
            next_level: list[str] = []
            semaphore = asyncio.Semaphore(self._concurrency)

            async def one(url: str) -> tuple[FetchedDocument | None, list[str]]:
                async with semaphore:
                    if time.monotonic() > deadline:
                        return None, []
                    try:
                        page = await http.get(url)
                    except Exception:
                        return None, []
                    follow = page.is_html and depth + 1 < self._crawl_depth

                    def read() -> tuple[FetchedDocument | None, list[str]]:
                        links = page_links(page.text, page.url, keep) if follow else []
                        return self._html_document(source, page, "crawl"), links

                    return await asyncio.to_thread(read)

            for index in range(0, len(level), self._concurrency * 4):
                if len(documents) >= limit or time.monotonic() > deadline:
                    break
                for document, links in await asyncio.gather(*(one(u) for u in level[index:index + self._concurrency * 4])):
                    if document is not None and len(documents) < limit:
                        documents.append(document)
                    next_level += [u for u in links if u not in seen]
            level = list(dict.fromkeys(next_level))
        return documents
