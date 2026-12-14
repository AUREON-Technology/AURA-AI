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
_DROP = re.compile(
    r"<(script|style|noscript|svg|template|iframe|nav|header|footer|aside|form)\b.*?</\1\s*>", re.S | re.I
)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MAIN = re.compile(r"<(main|article)\b[^>]*>(.*?)</\1\s*>", re.S | re.I)
_BLOCK = re.compile(r"</?(p|div|section|br|li|ul|ol|h[1-6]|tr|table|blockquote|pre|dd|dt)\b[^>]*>", re.I)
_TAG = re.compile(r"<[^>]+>")
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
_OG_TITLE = re.compile(r"<meta[^>]+property=[\"']og:title[\"'][^>]*content=[\"']([^\"']+)[\"']", re.I)
_H1 = re.compile(r"<h1\b[^>]*>(.*?)</h1\s*>", re.S | re.I)
_LINK_TAG = re.compile(r"<link\b[^>]*>", re.I)
_ANCHOR = re.compile(r"<a\b[^>]*\bhref\s*=\s*[\"']([^\"'#][^\"']*)[\"']", re.I)
_ATTR = re.compile(r"([a-zA-Z_:-]+)\s*=\s*[\"']([^\"']*)[\"']")
_FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+json", "application/xml",
               "text/xml")
#: File types a crawl never opens: they are not text a person reads.
_SKIP_EXTENSIONS = re.compile(
    r"\.(png|jpe?g|gif|webp|svg|ico|css|js|mjs|map|woff2?|ttf|eot|mp[34]|m4a|wav|avi|mov|webm|zip|gz|tgz|"
    r"rar|7z|exe|dmg|apk|iso|pdf|docx?|xlsx?|pptx?)$",
    re.I,
)
_MIN_WORDS = 40


def safe_xml(text: str) -> ET.Element:
    """Parse XML from a site, refusing any document type declaration (entity expansion)."""
    head = text.lstrip()[:4096].lower()
    if "<!doctype" in head or "<!entity" in text.lower():
        raise ValidationError("XML with a document type declaration is refused")
    return ET.fromstring(text.lstrip().encode("utf-8"))


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _clean(value: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG.sub(" ", value or ""))).strip()


def extract_title(raw: str, fallback: str) -> str:
    for pattern in (_OG_TITLE, _TITLE, _H1):
        match = pattern.search(raw)
        if match and _clean(match.group(1)):
            return _clean(match.group(1))[:200]
    return fallback[:200]


def extract_text(raw: str) -> str:
    """Readable text of an HTML page: menus, headers, footers and scripts removed, the ``<main>`` or
    ``<article>`` part preferred when the page has one, paragraphs kept on their own lines."""
    body = _COMMENT.sub(" ", raw)
    body = _DROP.sub(" ", body)
    mains = [m.group(2) for m in _MAIN.finditer(body)]
    if mains and sum(len(m) for m in mains) > 500:
        body = "\n".join(mains)
    body = _BLOCK.sub("\n", body)
    body = html.unescape(_TAG.sub(" ", body))
    lines = (re.sub(r"[ \t\r\f\v]+", " ", line).strip() for line in body.split("\n"))
    return "\n".join(line for line in lines if line)


def _canonical(url: str) -> str:
    return urldefrag(url)[0]


def page_links(raw: str, base: str, keep: Callable[[str], bool]) -> list[str]:
    seen: dict[str, None] = {}
    for href in _ANCHOR.findall(raw):
        url = _canonical(urljoin(base, html.unescape(href.strip())))
        if url not in seen and keep(url):
            seen[url] = None
    return list(seen)


def feed_links(raw: str, base: str) -> list[str]:
    """Feeds a page advertises with ``<link rel="alternate" type="application/rss+xml" ...>``."""
    found: list[str] = []
    for tag in _LINK_TAG.findall(raw):
        attrs = {k.lower(): v for k, v in _ATTR.findall(tag)}
        if "alternate" in attrs.get("rel", "").lower() and attrs.get("type", "").lower() in _FEED_TYPES[:2]:
            if attrs.get("href"):
                found.append(urljoin(base, html.unescape(attrs["href"])))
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
                return self._html_document(source, page, mode, lastmod=(lastmods or {}).get(url, ""))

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
                    links = page_links(page.text, page.url, keep) if page.is_html and depth + 1 < self._crawl_depth else []
                    return self._html_document(source, page, "crawl"), links

            for index in range(0, len(level), self._concurrency * 4):
                if len(documents) >= limit or time.monotonic() > deadline:
                    break
                for document, links in await asyncio.gather(*(one(u) for u in level[index:index + self._concurrency * 4])):
                    if document is not None and len(documents) < limit:
                        documents.append(document)
                    next_level += [u for u in links if u not in seen]
            level = list(dict.fromkeys(next_level))
        return documents
