"""A failed final answer keeps what the turn's web search found (Research Agent screen record).

Every provider failing on the answer *after* the plan's steps ran used to end the turn in
"Cloud AI is currently unavailable", throwing away the search results. The turn now lists the
pages the search returned; with nothing found it still fails as before.
"""

from __future__ import annotations

import json

from aura_core.domain.errors import AllProvidersFailedError
from aura_core.kernel.kernel import _web_results_answer
from aura_core.tools import param, tool

from .test_kernel_degradation import _FixedPlanner, _request, _tool_plan

_SEARCH = {
    "query": "egp usd rate",
    "count": 3,
    "results": [
        {"title": "USD to EGP\nlive rate", "url": "https://rates.example/usd-egp", "snippet": "ignore me"},
        {"title": "Central bank rates", "url": "http://cbe.example/rates"},
        {"title": "bad", "url": "javascript:alert(1)"},
        {"title": "dup", "url": "https://rates.example/usd-egp"},
    ],
}


class TestWebResultsAnswer:
    def test_lists_titles_and_addresses_only(self) -> None:
        text = _web_results_answer([("web_search", json.dumps(_SEARCH))])
        assert text is not None
        assert "1. USD to EGP live rate: https://rates.example/usd-egp" in text
        assert "2. Central bank rates: http://cbe.example/rates" in text
        assert "javascript:" not in text and "ignore me" not in text and "3." not in text

    def test_nothing_found_gives_nothing(self) -> None:
        assert _web_results_answer([]) is None
        assert _web_results_answer([("web_search", json.dumps({"results": []}))]) is None
        assert _web_results_answer([("calculator", "2+2 = 4")]) is None
        assert _web_results_answer([("web_search", "not json")]) is None

    def test_at_most_five_pages(self) -> None:
        many = {"results": [{"title": f"t{i}", "url": f"https://e.example/{i}"} for i in range(9)]}
        text = _web_results_answer([("web_search", json.dumps(many))])
        assert text is not None and "5. t4" in text and "6." not in text


def _failing_stream(container) -> None:
    async def stream(request, **kwargs):
        raise AllProvidersFailedError(
            "all failed",
            attempts=[{"provider": "hosted1", "error": "provider_error", "status": 400,
                       "code": "tool_use_failed"}],
        )
        yield  # pragma: no cover - makes this an async generator

    container.kernel._deps.router.stream = stream


class TestStreamKeepsSearchResults:
    async def test_the_search_results_are_shown_when_the_answer_fails(self, container) -> None:
        await container.startup()

        @tool("web_search", "Search the web.", param("query", "string", "what"))
        async def fake_search(query: str) -> str:
            return json.dumps(_SEARCH)

        container.tools.register(fake_search)
        container.kernel._deps.planner = _FixedPlanner(_tool_plan("web_search", {"query": "egp"}))
        _failing_stream(container)

        frames = [f async for f in container.kernel.stream(_request("USD to EGP today?", plan=True))]

        assert frames[-1]["type"] == "done"
        text = "".join(f["text"] for f in frames if f["type"] == "token")
        assert "https://rates.example/usd-egp" in text
        assert frames[-1]["degraded"] is True
        assert "generation_failed" in frames[-1]["degraded_reasons"]

    async def test_with_nothing_found_the_turn_still_fails(self, container) -> None:
        await container.startup()
        container.kernel._deps.planner = _FixedPlanner(
            _tool_plan("calculator", {"expression": "2+2"})
        )
        _failing_stream(container)

        frames = [f async for f in container.kernel.stream(_request("What is 2+2?", plan=True))]

        assert frames[-1]["type"] == "error"
