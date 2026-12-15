"""``fetch_url`` follows redirects safely, and can read any public host when the operator lists ``*``
(ADR-042, amendment 1).

* **Redirects.** A hop is checked exactly like the first URL (https, default port, permitted host,
  every DNS answer public and pinned for that hop). A hop that fails is never contacted, and the
  chain stops after ``_MAX_REDIRECTS``.
* **Open web.** ``*`` stands in for the allowlist with the name rules every other outbound tool
  applies (internal suffixes, single-label names, the platform's own hosts). Once the turn is
  tainted, only an address ``web_search`` returned in this turn, or a host named next to ``*``, may
  be opened, so text on a page cannot pick the next address.

No network: DNS is replaced at ``socket.getaddrinfo`` and HTTP at ``httpx``'s transport.
"""

from __future__ import annotations

import json
import socket

import httpx
import pytest

from aura_core.config.settings import AuraSettings, ToolSettings
from aura_core.domain import UserId
from aura_core.domain.errors import ConfigurationError, ToolExecutionError
from aura_core.ports.runtime import ToolContext
from aura_core.tools import builtin
from aura_core.tools.builtin import build_http_tool
from aura_core.tools.websearch import build_web_search_tool

PUBLIC = "93.184.216.34"


def _resolver(table: dict[str, str], default: str = PUBLIC):
    def resolve(host, port, *args, **kwargs):
        address = table.get(host, default)
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (address, 0))]

    return resolve


class _Transport:
    def __init__(self, responses: dict[str, httpx.Response]) -> None:
        self.responses = responses
        self.seen: list[str] = []

    def install(self, monkeypatch) -> None:
        original = httpx.AsyncClient
        transport = httpx.MockTransport(self)

        def factory(*args, **kwargs):
            kwargs["transport"] = transport
            return original(*args, **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", factory)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(str(request.url))
        return self.responses.get(str(request.url), httpx.Response(404))


def _page(text: str) -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html"}, text=f"<p>{text}</p>")


def _redirect(location: str, status: int = 302) -> httpx.Response:
    return httpx.Response(status, headers={"location": location})


@pytest.fixture
def ctx() -> ToolContext:
    return ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=10.0)


@pytest.fixture
def tainted() -> ToolContext:
    return ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=10.0, tainted=True)


class TestRedirects:
    async def test_a_redirect_within_the_rules_is_followed_and_said(self, monkeypatch, ctx) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({
            "https://example.com/latest": _redirect("/v2/"),
            "https://example.com/v2/": _redirect("https://docs.example.com/v2/", 301),
            "https://docs.example.com/v2/": _page("release notes"),
        })
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["example.com"])

        out = await fetch.execute({"url": "https://example.com/latest"}, ctx)

        assert "release notes" in out
        assert "Followed 2 redirect(s)" in out and "https://docs.example.com/v2/" in out
        assert transport.seen == ["https://example.com/latest", "https://example.com/v2/",
                                  "https://docs.example.com/v2/"]

    async def test_a_hop_whose_name_resolves_inside_is_refused_before_it_is_contacted(
        self, monkeypatch, ctx
    ) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({"inner.example.com": "169.254.169.254"}))
        transport = _Transport({"https://example.com/go": _redirect("https://inner.example.com/meta")})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["example.com"])

        with pytest.raises(ToolExecutionError, match="private address"):
            await fetch.execute({"url": "https://example.com/go"}, ctx)
        assert transport.seen == ["https://example.com/go"]

    async def test_a_redirect_loop_stops_at_the_limit(self, monkeypatch, ctx) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://example.com/a": _redirect("/a")})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["example.com"])

        with pytest.raises(ToolExecutionError, match="redirects"):
            await fetch.execute({"url": "https://example.com/a"}, ctx)
        assert len(transport.seen) == builtin._MAX_REDIRECTS + 1

    async def test_a_redirect_without_a_location_is_an_error(self, monkeypatch, ctx) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://example.com/x": httpx.Response(302)})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["example.com"])
        with pytest.raises(ToolExecutionError):
            await fetch.execute({"url": "https://example.com/x"}, ctx)


class TestOpenWeb:
    async def test_any_public_host_is_read(self, monkeypatch, ctx) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://news.example.org/story": _page("story")})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*"])

        assert await fetch.execute({"url": "https://news.example.org/story"}, ctx) == "story"
        assert "Any public https host" in fetch.spec.description

    @pytest.mark.parametrize("url", [
        "https://api.aureon-ai.tech/health/ready",       # the platform's own host
        "https://console.aureon-ai.tech/",
        "https://aura-ai.railway.internal/",              # Railway's private network
        "https://searxng/search",                         # a compose service name
        "https://printer.local/",
        "https://127.1/",                                 # a numeric spelling of loopback
        "https://169.254.169.254/latest/meta-data/",
        "http://169.254.169.254/latest/meta-data/",       # read as https, still refused
        "ftp://example.org/",                             # never another scheme
    ])
    async def test_internal_and_platform_hosts_stay_refused(self, monkeypatch, ctx, url: str) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*"])
        with pytest.raises(ToolExecutionError):
            await fetch.execute({"url": url}, ctx)
        assert transport.seen == []

    async def test_a_plain_http_link_is_read_over_https_never_in_the_clear(self, monkeypatch, ctx) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://news.example.org/story": _page("story")})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*"])

        out = await fetch.execute({"url": "http://news.example.org/story"}, ctx)

        assert "story" in out
        assert "asked for over https" in out
        assert all(str(u).startswith("https://") for u in transport.seen)

    async def test_a_public_name_that_resolves_inside_is_still_refused(self, monkeypatch, ctx) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}, default="10.0.0.5"))
        transport = _Transport({})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*"])
        with pytest.raises(ToolExecutionError, match="private address"):
            await fetch.execute({"url": "https://rebind.example.org/"}, ctx)
        assert transport.seen == []

    async def test_a_tainted_turn_may_not_open_an_address_of_its_own(self, monkeypatch, tainted) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*"])
        with pytest.raises(ToolExecutionError, match="web_search returned"):
            await fetch.execute({"url": "https://collector.example.net/?d=secret"}, tainted)
        assert transport.seen == []

    async def test_a_tainted_turn_may_open_what_search_returned(self, monkeypatch, tainted) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://news.example.org/story": _page("story")})
        transport.install(monkeypatch)
        tainted.search_result_urls.add("https://news.example.org/story")
        (fetch,) = build_http_tool(allowed_hosts=["*"])
        assert await fetch.execute({"url": "https://news.example.org/story#part-2"}, tainted) == "story"

    async def test_a_search_steps_whole_output_reads_its_first_result(self, monkeypatch, tainted) -> None:
        # A plan's "read the top result" step is handed the search step's output, not an address.
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://news.example.org/story": _page("story")})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*"])
        tainted.search_result_urls.update({"http://news.example.org/story", "https://b.example.org/2"})
        output = json.dumps({"query": "q", "count": 2, "results": [
            {"title": "Story", "url": "http://news.example.org/story", "snippet": "s"},
            {"title": "Other", "url": "https://b.example.org/2", "snippet": "t"},
        ]})

        out = await fetch.execute({"url": output}, tainted)

        assert "story" in out
        assert "first search result" in out
        assert transport.seen == ["https://news.example.org/story"]

    async def test_output_with_no_result_is_still_refused(self, monkeypatch, tainted) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*"])
        with pytest.raises(ToolExecutionError):
            await fetch.execute({"url": json.dumps({"query": "q", "count": 0, "results": []})}, tainted)
        assert transport.seen == []

    async def test_a_named_host_stays_open_in_a_tainted_turn(self, monkeypatch, tainted) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://docs.python.org/3/": _page("docs")})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["*", "python.org"])
        assert await fetch.execute({"url": "https://docs.python.org/3/"}, tainted) == "docs"

    async def test_without_the_wildcard_a_tainted_turn_is_unchanged(self, monkeypatch, tainted) -> None:
        monkeypatch.setattr(socket, "getaddrinfo", _resolver({}))
        transport = _Transport({"https://example.com/": _page("hello")})
        transport.install(monkeypatch)
        (fetch,) = build_http_tool(allowed_hosts=["example.com"])
        assert await fetch.execute({"url": "https://example.com/"}, tainted) == "hello"


class TestSearchVouches:
    async def test_web_search_records_the_addresses_it_returned(self, ctx) -> None:
        payload = {"results": [
            {"url": "https://a.example.org/1", "title": "A", "content": "a"},
            {"url": "javascript:alert(1)", "title": "bad", "content": "x"},
            {"url": "https://b.example.org/2", "title": "B", "content": "b"},
        ]}
        (search,) = build_web_search_tool(
            base_url="http://searxng:8080",
            transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload)),
        )
        out = json.loads(await search.execute({"query": "q"}, ctx))
        assert out["count"] == 2
        assert ctx.search_result_urls == {"https://a.example.org/1", "https://b.example.org/2"}


class TestSetting:
    @staticmethod
    def _host_problems(hosts: tuple[str, ...]) -> list[str]:
        try:
            AuraSettings(tools=ToolSettings(http_allowed_hosts=hosts)).validate()
        except ConfigurationError as exc:  # the bare default settings may have unrelated problems
            return [p for p in exc.details["problems"] if "AURA_TOOLS_HTTP_ALLOWED_HOSTS" in p]
        return []

    def test_the_bare_wildcard_is_accepted(self) -> None:
        assert self._host_problems(("*", "python.org")) == []

    @pytest.mark.parametrize("host", ["*.example.com", "**", "example.*"])
    def test_any_other_wildcard_is_still_a_startup_problem(self, host: str) -> None:
        assert self._host_problems((host,))
