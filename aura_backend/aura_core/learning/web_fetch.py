"""One guarded HTTP reader for every knowledge-source fetcher that reads more than one page.

The site and open-API fetchers (``learning/site_fetcher.py``, ``learning/open_apis.py``) read many
URLs per source -- a feed, a sitemap, the pages they list, an API's result pages. Each of those
requests goes through :class:`GuardedHttp`, which keeps the nightly job's network policy
(``learning/sources.py``) for every one of them:

* https only, never ``localhost`` or a metadata host, and never a literal private address;
* the host must resolve to public addresses only, and the connection is pinned to those
  addresses (``security/pinned_http.py``), so a second DNS answer is never used;
* only hosts the caller allows are read -- a source's own site, or an API's fixed host;
* a redirect is followed only to an allowed host, re-checked like the first request, and at most
  :data:`MAX_REDIRECTS` times (a site moving ``/`` to ``/en/`` is ordinary; leaving it is not);
* every body is cut at a byte cap.

It also reads ``robots.txt`` once per host and refuses paths it disallows for this reader, since
the crawl runs unattended on someone else's site.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

from ..domain.errors import AuthorizationError, ValidationError
from ..security.pinned_http import pinned_transport
from .sources import HttpSourceFetcher

__all__ = ["GuardedHttp", "FetchedPage", "MAX_REDIRECTS", "USER_AGENT", "site_hosts"]

MAX_REDIRECTS = 3
#: Named, with a product and a version, so a site operator can tell what is reading their site.
USER_AGENT = "AURA-KnowledgeRefresh/3.1 (+knowledge source reader; respects robots.txt)"
_ROBOTS_AGENT = "AURA-KnowledgeRefresh"


@dataclass(frozen=True, slots=True)
class FetchedPage:
    url: str
    status: int
    content_type: str
    text: str
    headers: Mapping[str, str] = field(default_factory=dict)

    @property
    def is_html(self) -> bool:
        return "html" in self.content_type or (not self.content_type and "<html" in self.text[:2000].lower())


def site_hosts(uri: str) -> frozenset[str]:
    """The hosts a source on ``uri`` may be read from: its own host and its ``www`` twin."""
    host = (urlparse(uri).hostname or "").lower().rstrip(".")
    if not host:
        return frozenset()
    bare = host.removeprefix("www.")
    return frozenset({host, bare, f"www.{bare}"})


class GuardedHttp:
    """Reads URLs on a fixed set of hosts under the knowledge-source network policy.

    ``transport`` is for tests (an ``httpx.MockTransport``); it bypasses only the DNS and pinning
    step, never the https, host and redirect rules.
    """

    def __init__(
        self,
        *,
        allowed_hosts: Iterable[str],
        timeout_s: float = 30.0,
        max_bytes: int = 4 * 1024 * 1024,
        user_agent: str = USER_AGENT,
        respect_robots: bool = True,
        transport: Any | None = None,
    ) -> None:
        self._allowed = frozenset(h.lower().rstrip(".") for h in allowed_hosts)
        self._timeout = timeout_s
        self._max_bytes = max_bytes
        self._user_agent = user_agent
        self._respect_robots = respect_robots
        self._transport = transport
        self._clients: dict[str, Any] = {}
        self._robots: dict[str, RobotFileParser | None] = {}

    async def __aenter__(self) -> "GuardedHttp":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        clients, self._clients = self._clients, {}
        for client in clients.values():
            await client.aclose()

    def allows(self, url: str) -> bool:
        parsed = urlparse(url)
        return parsed.scheme == "https" and (parsed.hostname or "").lower().rstrip(".") in self._allowed

    async def _client(self, host: str) -> Any:
        import httpx

        client = self._clients.get(host)
        if client is None:
            if self._transport is not None:
                transport = self._transport
            else:
                addresses = await HttpSourceFetcher._assert_resolves_publicly(f"https://{host}/")
                transport = pinned_transport(host, addresses)
            client = httpx.AsyncClient(
                timeout=self._timeout,
                follow_redirects=False,  # followed by hand below, host by host
                headers={"User-Agent": self._user_agent},
                transport=transport,
            )
            self._clients[host] = client
        return client

    def _check(self, url: str) -> str:
        HttpSourceFetcher._assert_fetchable(url)
        host = (urlparse(url).hostname or "").lower().rstrip(".")
        if host not in self._allowed:
            raise AuthorizationError("host is not one this source may read", details={"host": host})
        return host

    async def robots_allows(self, url: str) -> bool:
        if not self._respect_robots:
            return True
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if host not in self._robots:
            parser: RobotFileParser | None = None
            try:
                page = await self._get(f"https://{host}/robots.txt", check_robots=False, accept="text/plain")
                if page.status == 200:
                    parser = RobotFileParser()
                    parser.parse(page.text.splitlines())
            except Exception:  # no robots.txt, or an unreadable one: nothing is disallowed
                parser = None
            self._robots[host] = parser
        parser = self._robots[host]
        return parser is None or parser.can_fetch(_ROBOTS_AGENT, url)

    async def robots_sitemaps(self, url: str) -> list[str]:
        """The ``Sitemap:`` lines of the host's robots.txt, on allowed hosts only."""
        await self.robots_allows(url)
        parser = self._robots.get((urlparse(url).hostname or "").lower())
        sitemaps = (parser.site_maps() if parser is not None else None) or []
        return [s for s in sitemaps if self.allows(s)]

    async def get(self, url: str, *, params: Mapping[str, str] | None = None, accept: str | None = None,
                  ok_statuses: tuple[int, ...] = (200,)) -> FetchedPage:
        """GET ``url``; raises on a refused URL and on any status not in ``ok_statuses``."""
        page = await self._get(url, params=params, accept=accept)
        if page.status not in ok_statuses:
            import httpx

            request = httpx.Request("GET", page.url)
            raise httpx.HTTPStatusError(
                f"{page.status} from {urlparse(page.url).hostname}", request=request,
                response=httpx.Response(page.status, request=request),
            )
        return page

    async def _get(self, url: str, *, params: Mapping[str, str] | None = None, accept: str | None = None,
                   check_robots: bool = True) -> FetchedPage:
        headers = {"Accept": accept} if accept else {}
        current = url
        for _hop in range(MAX_REDIRECTS + 1):
            host = self._check(current)
            if check_robots and not await self.robots_allows(current):
                raise AuthorizationError("robots.txt disallows this page", details={"url": current[:200]})
            client = await self._client(host)
            response = await client.get(current, params=params, headers=headers)
            if response.is_redirect:
                location = response.headers.get("location", "")
                target = urljoin(str(response.url), location)
                if not location or not self.allows(target):
                    raise ValidationError(
                        "source redirected off its own site; not followed",
                        details={"from": current[:200], "to": target[:200]},
                    )
                current, params = target, None
                continue
            raw = response.content[: self._max_bytes]
            encoding = response.encoding or "utf-8"
            return FetchedPage(
                url=str(response.url),
                status=response.status_code,
                content_type=response.headers.get("content-type", "").lower(),
                text=raw.decode(encoding, errors="replace"),
                headers=dict(response.headers),
            )
        raise ValidationError("too many redirects", details={"url": url[:200]})
