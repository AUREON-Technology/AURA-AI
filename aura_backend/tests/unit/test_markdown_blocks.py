"""The Markdown subset ``create_pdf`` accepts (ADR-074): what it parses, and what it refuses."""

from __future__ import annotations

import time

import pytest

from aura_core.domain.documents import CodeBlock, Heading, ListItem, Paragraph, Quote, Rule, Table
from aura_core.text.markdown_blocks import (
    UnsupportedElementError,
    detect_language,
    parse_markdown,
    plain_text,
)


def test_each_supported_block_is_recognised() -> None:
    blocks = parse_markdown(
        "# One\n## Two\n#### Four\n\nA paragraph\nover two lines.\n\n- a\n  - b\n1. c\n\n"
        "| h1 | h2 |\n|---|---|\n| x | y |\n\n> quoted\n\n---\n\n```\ncode\n```\n"
    )
    kinds = [type(b).__name__ for b in blocks]
    assert kinds == ["Heading", "Heading", "Heading", "Paragraph", "ListItem", "ListItem", "ListItem",
                     "Table", "Quote", "Rule", "CodeBlock"]
    assert [b.level for b in blocks[:3]] == [1, 2, 3], "levels deeper than three become three"
    assert plain_text(blocks[3].spans) == "A paragraph over two lines."
    assert [(b.depth, b.marker) for b in blocks[4:7]] == [(0, "•"), (1, "•"), (0, "1.")]
    table = blocks[7]
    assert isinstance(table, Table) and len(table.header) == 2 and len(table.rows) == 1
    assert isinstance(blocks[8], Quote) and isinstance(blocks[9], Rule)
    assert isinstance(blocks[10], CodeBlock) and blocks[10].text == "code"


def test_bold_italic_and_code_runs_across_arabic_and_english() -> None:
    (para,) = parse_markdown("نص **غامق** و *مائل* and `code` and **bold *both* here**")
    assert isinstance(para, Paragraph)
    styles = [(s.text, s.bold, s.italic, s.code) for s in para.spans]
    assert ("غامق", True, False, False) in styles
    assert ("مائل", False, True, False) in styles
    assert ("code", False, False, True) in styles
    assert ("both", True, True, False) in styles


def test_snake_case_and_unmatched_markers_stay_as_written() -> None:
    (para,) = parse_markdown("a snake_case_name and 2 * 3 * 4 and an unmatched ** pair")
    assert plain_text(para.spans) == "a snake_case_name and 2 * 3 * 4 and an unmatched ** pair"


def test_a_link_is_written_out_never_kept() -> None:
    (para,) = parse_markdown("see [the docs](https://example.com/x) now")
    assert plain_text(para.spans) == "see the docs (https://example.com/x) now"


@pytest.mark.parametrize("text", [
    "![chart](https://evil.example/x.png)",
    "before\n![](data:image/png;base64,AAAA)\nafter",
    "<script>alert(1)</script>",
    "<img src=x onerror=alert(1)>",
    "> ![q](x)",
])
def test_images_and_block_html_are_refused(text: str) -> None:
    with pytest.raises(UnsupportedElementError):
        parse_markdown(text)


def test_a_stray_angle_bracket_inside_text_is_just_text() -> None:
    (para,) = parse_markdown("if a < b and c > d then List<int> is fine")
    assert plain_text(para.spans) == "if a < b and c > d then List<int> is fine"


def test_html_inside_a_code_fence_is_code_not_a_refusal() -> None:
    (block,) = parse_markdown("```\n<script>x</script>\n```")
    assert isinstance(block, CodeBlock) and "<script>" in block.text


def test_an_unterminated_fence_runs_to_the_end() -> None:
    (block,) = parse_markdown("```\nline one\nline two")
    assert isinstance(block, CodeBlock) and block.text == "line one\nline two"


def test_list_nesting_stops_at_two_levels() -> None:
    items = parse_markdown("\n".join(" " * (2 * n) + "- item" for n in range(60)))
    assert {i.depth for i in items if isinstance(i, ListItem)} == {0, 1}


def test_hostile_input_is_linear_not_quadratic() -> None:
    started = time.monotonic()
    parse_markdown("*" * 200_000)
    parse_markdown("**a " * 50_000)
    parse_markdown("[" * 100_000)
    parse_markdown("| a " * 20_000 + "|\n" + "|---" * 20_000 + "|\n")
    parse_markdown("\n".join("- " * 5 + "x" for _ in range(20_000)))
    assert time.monotonic() - started < 5.0


def test_a_table_is_capped_in_width_and_padded() -> None:
    wide = "|" + "|".join(f"c{i}" for i in range(40)) + "|\n|" + "|".join("---" for _ in range(40)) + "|\n|1|\n"
    (table,) = parse_markdown(wide)
    assert len(table.header) == 12 and all(len(r) == 12 for r in table.rows)


@pytest.mark.parametrize("text, expected", [
    ("مرحبا بكم في أورا", "ar"),
    ("Hello world", "en"),
    ("خطة المشروع (Project Plan) للإصدار v3", "ar"),
    ("The report mentions عربي once in a long English sentence about quarterly results", "en"),
    ("12345 !!!", "en"),
])
def test_language_detection_for_the_page_direction(text: str, expected: str) -> None:
    assert detect_language(text) == expected
