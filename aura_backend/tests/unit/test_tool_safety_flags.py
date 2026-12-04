"""Safety flags on tools whose peers carry them (module-readiness, 2026-12-03)."""

from __future__ import annotations

from aura_core.domain.tools import NETWORK_TAG


def test_tools_that_send_text_out_carry_the_network_tag() -> None:
    from aura_core.adapters.runtime import FrozenClock
    from aura_core.tools.extract import build_extract_tools
    from aura_core.tools.websearch import build_web_search_tool

    (search,) = build_web_search_tool(base_url="https://search.example.test")
    assert NETWORK_TAG in search.spec.tags
    # Building the tool makes no call, so inert stand-ins are enough to read its declaration.
    (extract,) = build_extract_tools(extractor=object(), audit=object(), clock=FrozenClock())
    assert NETWORK_TAG in extract.spec.tags
