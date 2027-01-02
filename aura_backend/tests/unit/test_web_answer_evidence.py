"""An answer says which web pages it read, and never describes one it could not open.

Found live (2027-01-02, docs/plans/web-answer-evidence_plan.md): the Research Agent was asked in Arabic for
a crochet book. Both page reads went to the same search result, whose site refused them with 403; the
answer then described the books as if it had read about them, with the addresses written out as percent
codes. The live path had told the model nothing about the failed reads.

No network: DNS is replaced at ``socket.getaddrinfo`` and HTTP at ``httpx``'s transport.
"""

from __future__ import annotations

import asyncio
import json
import socket

import httpx
import pytest

from aura_core.domain import ToolCall, ToolCallId, UserId
from aura_core.domain.answer_sources import WebSource, answer_sources, rewrite_source_tags
from aura_core.domain.errors import ToolExecutionError
from aura_core.domain.web_links import PageNames
from aura_core.domain.web_reads import MAX_OPENED, PageEnd, WebReads, failure_words, results_for_prompt
from aura_core.planning import PlanningEngine
from aura_core.domain.planning import Goal
from aura_core.ports.runtime import ToolContext
from aura_core.prompts import build_default_registry
from aura_core.tools import param, tool
from aura_core.tools.builtin import build_http_tool
from aura_core.tools.registry import ToolRegistry

from .test_kernel_degradation import _FixedPlanner, _request, _tool_plan

BOOKS = "https://www.books.example/tag/%D9%83%D8%B1%D9%88%D8%B4%D9%8A%D9%87"
BOOKS_2 = "https://books.example/second"
CRAFT = "https://craft.example/crochet"
SHOP = "https://shop.example/patterns"
RESULTS = [
    {"title": "Crochet books", "url": BOOKS, "snippet": "Books tagged crochet"},
    {"title": "More books", "url": BOOKS_2, "snippet": "Another list"},
    {"title": "Learn crochet", "url": CRAFT, "snippet": "Stitches for beginners"},
    {"title": "Patterns", "url": SHOP, "snippet": "Patterns to buy"},
]
OUTPUT = json.dumps({"query": "crochet", "count": len(RESULTS), "results": RESULTS})


def _html(text: str, title: str = "") -> httpx.Response:
    return httpx.Response(200, headers={"content-type": "text/html"},
                          text=f"<html><title>{title}</title><p>{text}</p></html>")


class _Web:
    """The sites of these tests: an address is a response, a status, or an exception to raise."""

    def __init__(self, monkeypatch, pages: dict) -> None:
        self.pages, self.seen = pages, []
        monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 0))])
        original, transport = httpx.AsyncClient, httpx.MockTransport(self)

        def factory(*args, **kwargs):
            kwargs["transport"] = transport
            return original(*args, **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", factory)

    async def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(str(request.url))
        await asyncio.sleep(0)
        answer = self.pages.get(str(request.url), 404)
        if isinstance(answer, BaseException):
            raise answer
        return httpx.Response(answer) if isinstance(answer, int) else answer


@pytest.fixture
def ctx() -> ToolContext:
    context = ToolContext(user_id=UserId("u"), correlation_id="c", deadline_s=10.0, tainted=True)
    context.search_result_urls.update(r["url"] for r in RESULTS)
    context.web_reads.found(RESULTS)
    return context


@pytest.fixture
def fetch():
    (fetch_url,) = build_http_tool(allowed_hosts=["*"])
    return fetch_url


class TestReadingSearchResults:
    async def test_a_refusal_moves_on_to_another_site_and_never_back(self, monkeypatch, ctx, fetch) -> None:
        web = _Web(monkeypatch, {BOOKS: 403, CRAFT: _html("Start with a chain stitch.")})

        out = await fetch.execute({"url": OUTPUT}, ctx)

        assert "chain stitch" in out and f"Read search result 3: {CRAFT}" in out
        assert web.seen == [BOOKS, CRAFT]  # the second result is on the site that refused
        ends = {p.site: p.status for p in ctx.web_reads.tried}
        assert ends == {"books.example": PageEnd.REFUSED, "craft.example": PageEnd.OPENED}

    async def test_the_asked_for_result_is_read(self, monkeypatch, ctx, fetch) -> None:
        web = _Web(monkeypatch, {CRAFT: _html("craft"), BOOKS: _html("books")})
        assert "craft" in await fetch.execute({"url": OUTPUT, "result": 3}, ctx)
        assert web.seen == [CRAFT]

    async def test_two_reads_at_once_take_two_pages(self, monkeypatch, ctx, fetch) -> None:
        web = _Web(monkeypatch, {BOOKS: 403, CRAFT: _html("craft"), SHOP: _html("shop")})
        one, two = await asyncio.gather(fetch.execute({"url": OUTPUT}, ctx), fetch.execute({"url": OUTPUT}, ctx))
        assert one != two
        assert sorted(web.seen) == sorted([BOOKS, CRAFT, SHOP])

    async def test_no_more_than_three_pages_and_the_rest_is_no_failure(self, monkeypatch, ctx, fetch) -> None:
        web = _Web(monkeypatch, {BOOKS: _html("a"), BOOKS_2: _html("b"), CRAFT: _html("c"), SHOP: _html("d")})
        for _ in range(MAX_OPENED):
            await fetch.execute({"url": OUTPUT}, ctx)
        assert "No further page was opened" in await fetch.execute({"url": OUTPUT}, ctx)
        assert len(web.seen) == MAX_OPENED

    async def test_when_nothing_opens_it_fails_and_says_why(self, monkeypatch, ctx, fetch) -> None:
        _Web(monkeypatch, {BOOKS: 403, CRAFT: httpx.ConnectTimeout("slow"), SHOP: httpx.ConnectError("down")})
        with pytest.raises(ToolExecutionError, match="could not be reached"):
            await fetch.execute({"url": OUTPUT}, ctx)
        with pytest.raises(ToolExecutionError, match="none of these"):  # the plan's own second try
            await fetch.execute({"url": OUTPUT}, ctx)
        assert ctx.web_reads.nothing_opened
        assert [p.status for p in ctx.web_reads.tried] == [PageEnd.REFUSED, PageEnd.TIMEOUT, PageEnd.FAILED]

    async def test_the_next_part_is_the_same_pages(self, monkeypatch, ctx, fetch) -> None:
        web = _Web(monkeypatch, {BOOKS: 403, CRAFT: _html("word " * 9_000)})
        first = await fetch.execute({"url": OUTPUT}, ctx)
        assert "offset=18000" in first
        assert "18,000" in await fetch.execute({"url": OUTPUT, "offset": 18_000}, ctx)
        assert web.seen == [BOOKS, CRAFT, CRAFT]

    async def test_a_refused_site_is_not_asked_again_by_address(self, monkeypatch, ctx, fetch) -> None:
        web = _Web(monkeypatch, {BOOKS: 403})
        with pytest.raises(ToolExecutionError):
            await fetch.execute({"url": BOOKS}, ctx)
        with pytest.raises(ToolExecutionError, match="not asked again"):
            await fetch.execute({"url": BOOKS_2}, ctx)
        assert web.seen == [BOOKS]

    async def test_an_address_no_rule_allows_leaves_no_trace(self, monkeypatch, ctx, fetch) -> None:
        web = _Web(monkeypatch, {})
        with pytest.raises(ToolExecutionError, match="only an address web_search"):
            await fetch.execute({"url": "https://evil.example/?q=secret"}, ctx)
        assert web.seen == [] and ctx.web_reads.tried == [] and len(ctx.web_reads.pages) == len(RESULTS)

    async def test_an_interrupted_read_is_not_left_open(self, monkeypatch, ctx, fetch) -> None:
        _Web(monkeypatch, {BOOKS: asyncio.CancelledError()})
        with pytest.raises(asyncio.CancelledError):
            await fetch.execute({"url": BOOKS}, ctx)
        assert ctx.web_reads.tried[0].status == PageEnd.TIMEOUT


class _Counter:
    def __init__(self) -> None:
        self.used = 0

    async def admit(self, user_id, name, day, cap):
        if self.used >= cap:
            return False, self.used
        self.used += 1
        return True, self.used


class TestDailyReads:
    @pytest.mark.parametrize(("cap", "asked"), [(2, [BOOKS, CRAFT]), (1, [BOOKS])])
    async def test_every_extra_page_counts(self, monkeypatch, ctx, fetch, cap, asked) -> None:
        web = _Web(monkeypatch, {BOOKS: 403, CRAFT: _html("craft")})
        counter = _Counter()
        registry = ToolRegistry(usage=counter, daily_caps={"fetch_url": cap})
        registry.register(fetch)
        result, _ = await registry.execute(
            ToolCall(id=ToolCallId("1"), name="fetch_url", arguments={"url": OUTPUT}), ctx)
        assert web.seen == asked and counter.used == cap
        assert result.ok is (cap == 2)


class TestPlannedResult:
    async def _steps(self, *urls: str):
        body = json.dumps({"steps": [
            {"id": "s1", "kind": "tool", "tool": "web_search", "arguments": {"query": "q"}, "description": "Search"},
            *({"id": f"s{i + 2}", "kind": "tool", "tool": "fetch_url", "arguments": {"url": url},
               "description": "Read"} for i, url in enumerate(urls)),
        ]})

        class Router:
            async def complete(self, request):
                return type("R", (), {"text": body})()

        plan = await PlanningEngine(router=Router(), prompts=build_default_registry()).plan(
            Goal(description="find a book"), available_tools=[{"name": "web_search"}, {"name": "fetch_url"}])
        return [dict(s.arguments) for s in plan.steps if s.tool == "fetch_url"]

    async def test_the_result_a_plan_names_is_kept(self) -> None:
        assert await self._steps("${s1.output.results[0].url}", "${s1.output.results[1].url}", "${s1.output[2]}",
                                 "${s1.output}") == [
            {"url": "${s1.output}", "result": 1}, {"url": "${s1.output}", "result": 2},
            {"url": "${s1.output}", "result": 3}, {"url": "${s1.output}"}]


class TestWhatTheModelIsShown:
    def test_opened_pages_and_five_others_each_with_its_ref(self) -> None:
        rows = [{"title": f"t{i}", "url": f"https://s{i}.example/", "snippet": "s"} for i in range(10)]
        reads = WebReads()
        reads.found(rows)
        reads.end(reads.begin(rows[8]["url"]), PageEnd.OPENED, text="the page's own words")
        shown = json.loads(results_for_prompt("web_search", json.dumps({"results": rows}), reads))["results"]
        assert [(r["ref"], r["opened"]) for r in shown] == [
            *((f"web-0{i}", False) for i in range(1, 6)), ("web-09", True)]
        assert results_for_prompt("fetch_url", "the page's own words", reads).startswith("[This page is web-09.]")
        assert results_for_prompt("web_search", "not json", reads) == "not json"

    def test_a_research_reports_numbers_become_refs(self) -> None:
        reads = WebReads()
        reads.found(RESULTS)
        report = {"sources": [{"id": 1, "url": CRAFT}, {"id": 2, "citation": "doc"}],
                  "report_markdown": "Chain first [1]. Ours [2]."}
        out = json.loads(results_for_prompt("research_topic", json.dumps(report), reads))
        assert out["report_markdown"] == "Chain first [source=web-03]. Ours [2]."

    def test_the_note_holds_refs_and_never_a_title(self) -> None:
        reads = WebReads()
        reads.found(RESULTS)
        reads.end(reads.begin(BOOKS), PageEnd.REFUSED)
        reads.end(reads.begin("https://given.example/a"), PageEnd.MISSING)
        note = reads.note() or ""
        assert "opened: none" in note and "web-01" in note and "Could not be opened: web-05" in note
        assert not any(r["title"] in note or r["url"] in note for r in RESULTS)
        assert WebReads().note() is None

    @pytest.mark.parametrize(("message", "english"), [
        ("The 'fetch_url' tool failed: HTTP 403", "didn't let AURA"), ("HTTP 404", "no longer there"),
        ("the site did not answer in time (15s)", "too long"), ("bad gateway", "couldn't be opened")])
    def test_a_person_reads_words_not_a_status(self, message, english) -> None:
        assert english in failure_words(message, "en")
        assert "HTTP" not in failure_words(message, "ar") and failure_words(message, "ar") != failure_words(message, "en")


def _names() -> PageNames:
    reads = WebReads()
    reads.found([*RESULTS, {"title": "A [b]", "url": "https://w.example/x_(y)", "snippet": ""}])
    return PageNames(reads)


class TestAddressesInTheText:
    @pytest.mark.parametrize(("text", "shown"), [
        (f"See {BOOKS}.", f"See [Crochet books]({BOOKS})."),
        (f"({CRAFT})", f"([Learn crochet]({CRAFT}))"),
        (f"<{CRAFT}> ok", f"[Learn crochet]({CRAFT}) ok"),
        (f"[mine]({CRAFT}) ok", f"[mine]({CRAFT}) ok"),
        (f"[{CRAFT}]({CRAFT})", f"[Learn crochet]({CRAFT})"),
        ("https://w.example/x_(y)", r"[A \[b\]](https://w.example/x_%28y%29)"),
        ("go to https://short.example/a now", "go to https://short.example/a now"),
        ("https://www.other.example/%D9%83%D8%B1", "[other.example](https://www.other.example/%D9%83%D8%B1)"),
        (f"`{CRAFT}`\n```\n{CRAFT}\n```\n{CRAFT}", f"`{CRAFT}`\n```\n{CRAFT}\n```\n[Learn crochet]({CRAFT})"),
        ("Yes [web-02], 【source=web-01، web-03】.", "Yes [source=web-02], [source=web-01][source=web-03]."),
        ("An array [1] (see source) [so on] and h", "An array [1] (see source) [so on] and h"),
    ])
    def test_the_same_however_it_is_cut(self, text, shown) -> None:
        for size in (1, 2, 3, 7, len(text)):
            names = _names()
            out = "".join(names.feed(text[i:i + size]) for i in range(0, len(text), size)) + names.flush()
            assert out == shown, size


class TestWebSources:
    def _web(self, *, opened: bool) -> list[WebSource]:
        return [WebSource(ref="web-01", title="Crochet books", url=BOOKS, site="books.example", supported=False),
                WebSource(ref="web-03", title="Learn crochet", url=CRAFT, site="craft.example", opened=opened)]

    def test_numbered_in_reading_order_with_what_the_app_needs(self) -> None:
        answer = f"Chain first [source=web-03]. See [it]({BOOKS})."
        sources = answer_sources([], answer=answer, web=self._web(opened=True))
        assert [(s.n, s.refs, s.cited, s.opened) for s in sources] == [
            (1, ("web-03",), True, True), (2, ("web-01",), True, False)]
        assert sources[0].as_dict()["url"] == CRAFT and sources[0].as_dict()["kind"] == "web"
        assert rewrite_source_tags(answer, sources).startswith("Chain first [1].")
        assert "[source=web-03]" in rewrite_source_tags(answer, sources, keep_web=True)

    def test_a_ref_is_matched_whole_and_an_unknown_one_is_dropped(self) -> None:
        sources = answer_sources([], answer="", web=self._web(opened=True))
        assert rewrite_source_tags("A [source=web-09].", sources) == "A."

    def test_other_sources_are_sent_as_before(self) -> None:
        (source,) = answer_sources(["ctx-1"])
        assert set(source.as_dict()) == {"n", "kind", "title", "detail", "refs", "cited", "used"}


def _search_tool():
    @tool("web_search", "Search the web.", param("query", "string", "what"), tags=("untrusted_content",))
    async def web_search(query: str, context: ToolContext) -> str:
        context.search_result_urls.update(r["url"] for r in RESULTS)
        context.web_reads.found(RESULTS)
        return OUTPUT

    return web_search


class TestTheWholeTurn:
    async def _turn(self, container, monkeypatch, pages, answer, message="اقترح كتاب كروشيه", stream=True):
        from aura_core.domain.identifiers import PlanId, StepId
        from aura_core.domain.planning import Plan, PlanStep, StepKind

        await container.startup()
        _Web(monkeypatch, pages)
        for made in (_search_tool(), *build_http_tool(allowed_hosts=["*"])):
            if made.spec.name in container.tools:
                container.tools.unregister(made.spec.name)
            container.tools.register(made)
        plan = Plan(id=PlanId.new(), goal=Goal(description=message), steps=(
            PlanStep(id=StepId("s1"), kind=StepKind.TOOL, tool="web_search", arguments={"query": "q"}, description="Search"),
            *(PlanStep(id=StepId(f"s{n + 1}"), kind=StepKind.TOOL, tool="fetch_url", description=f"Read {n}",
                       arguments={"url": "${s1.output}", "result": n}, depends_on=(StepId("s1"),)) for n in (1, 2)),
            PlanStep(id=StepId("s4"), kind=StepKind.RESPOND, description="Answer",
                     depends_on=(StepId("s2"), StepId("s3"))),
        ))
        container.kernel._deps.planner = _FixedPlanner(plan)
        # The live server's prompts hold thousands of tokens; the default here is the CPU model's 400.
        monkeypatch.setattr(container.kernel, "_max_prompt_tokens", lambda request=None: 3_000)
        prompts: list[str] = []
        real = container.kernel._deps.router

        async def scripted(request, **kwargs):
            prompts.append("\n".join(str(m.content) for m in request.conversation))
            from aura_core.domain.llm import StreamChunk
            for i in range(0, len(answer), 5):
                yield StreamChunk(delta=answer[i:i + 5], provider="p", model="m")

        monkeypatch.setattr(real, "stream", scripted)
        frames = [f async for f in container.kernel.stream(_request(message, plan=True))]
        text = "".join(f["text"] for f in frames if f["type"] == "token")
        return frames, text, prompts[-1]

    async def test_nothing_opened_is_said_first_and_the_model_is_told(self, container, monkeypatch) -> None:
        frames, text, prompt = await self._turn(
            container, monkeypatch, {r["url"]: 403 for r in RESULTS}, f"كتاب كروشيه هنا {BOOKS} [web-01]")
        done = frames[-1]
        assert text.startswith("**AURA ماقدرش يفتح أي صفحة") and done["web"]["notice"] in text
        assert f"[Crochet books]({BOOKS})" in text
        assert "Web pages opened: none" in prompt
        assert done["web"]["searches"] == 1 and done["web"]["opened"] == 0
        assert {p["status"] for p in done["web"]["pages"]} == {"refused"}
        assert [(s["opened"], s["cited"]) for s in done["sources"]] == [(False, True)]
        assert [s["status"] for s in done["plan_summary"]] == ["succeeded", "failed", "failed", "succeeded"]
        failed = [f["detail"] for f in frames if f["type"] == "step" and f.get("status") == "failed"]
        assert failed and all("HTTP" not in d and "fetch_url" not in d for d in failed)
        assert all(f["type"] != "revision" for f in frames)

    async def test_an_opened_page_needs_no_notice_and_is_a_source(self, container, monkeypatch) -> None:
        frames, text, prompt = await self._turn(
            container, monkeypatch, {BOOKS: 403, CRAFT: _html("Begin with a chain stitch and a big hook.")},
            "Begin with a chain stitch and a big hook [source=web-03].", message="how do I start crochet")
        done = frames[-1]
        assert text.startswith("Begin") and "notice" not in done["web"] and done["web"]["opened"] == 1
        assert "Web pages opened: web-03" in prompt and "[This page is web-03.]" in prompt
        assert [(s["refs"], s["opened"], s["used"]) for s in done["sources"]] == [(["web-03"], True, True)]

    async def test_a_turn_without_the_web_is_as_before(self, container) -> None:
        await container.startup()
        container.kernel._deps.planner = _FixedPlanner(_tool_plan("calculator", {"expression": "2+2"}))
        frames = [f async for f in container.kernel.stream(_request("What is 2+2?", plan=True))]
        assert frames[-1]["web"] is None
        assert "AURA couldn't" not in "".join(f["text"] for f in frames if f["type"] == "token")
