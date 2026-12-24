"""A chat lists sources that have to do with it (screenshots of 2026-12-24).

"I finished the exams" listed articles that share the word "finished"; "how are you" listed the
library's favourites. Two words have to match now, and a message that is only courtesy is not looked
up at all.
"""

from __future__ import annotations

import pytest

from aura_core.domain import DocumentId, UserId
from aura_core.kernel.kernel import TurnRequest
from aura_core.knowledge.retrieval import HeuristicReranker
from aura_core.planning.evidence import is_small_talk

FLOOR = 0.35


async def _score(query: str, passage: str) -> float:
    [(_, score)] = await HeuristicReranker().rerank(query, [passage])
    return score


class TestTwoWords:
    @pytest.mark.parametrize(("query", "passage"), [
        ("خلصت الامتحانات النهارده", "بحثت الدراسة في الامتحانات الوطنية ثم نشرت نتائجها في مجلة."),
        ("I finished my exams", "The committee finished its report on the river in 1974."),
        ("great football match yesterday", "A match is a small stick of wood used to light a fire."),
    ])
    async def test_one_shared_word_is_under_the_floor(self, query: str, passage: str) -> None:
        assert await _score(query, passage) < FLOOR

    @pytest.mark.parametrize(("query", "passage"), [
        ("annual leave days", "Permanent staff have twenty one days of annual leave."),
        ("ما هي الجاذبية", "الجاذبية قوة تجذب الأجسام نحو بعضها."),
        ("explain photosynthesis", "Photosynthesis turns light into sugar."),
        ("python decorators", "Decorators wrap a function. Decorators run at import. Stacked decorators apply bottom up."),
    ])
    async def test_a_passage_about_the_message_still_passes(self, query: str, passage: str) -> None:
        assert await _score(query, passage) >= FLOOR

    async def test_order_is_kept_below_the_floor(self) -> None:
        ranked = await HeuristicReranker().rerank("great football match yesterday", [
            "Nothing here.", "A match is a small stick of wood."])
        assert [i for i, _ in ranked] == [1, 0]


class TestSmallTalk:
    @pytest.mark.parametrize("message", [
        "hi", "Hello!", "thanks a lot", "عامل ايه", "عامل إيه؟", "شكراً جداً", "السلام عليكم", "صباح الخير يا صديقي", "تمام، شكرا",
    ])
    def test_courtesy(self, message: str) -> None:
        assert is_small_talk(message)

    @pytest.mark.parametrize("message", [
        "", "thanks, what is a nonce?", "تمام، اشرح لي الدرس", "خلصت الامتحانات", "hi, summarise my notes", "nice places in Cairo",
    ])
    def test_anything_with_a_subject_is_looked_up(self, message: str) -> None:
        assert not is_small_talk(message)


USER = UserId("asker")


async def _stream(container, message: str) -> dict:
    frames = [f async for f in container.kernel.stream(TurnRequest(message=message, user_id=USER))]
    assert frames[-1]["type"] == "done"
    return frames[-1]


class TestTurns:
    async def _ready(self, container) -> list[str]:
        await container.startup()
        await container.knowledge.ingest(
            title="Leave policy", content="Permanent staff have twenty one days of annual leave per year.",
            owner_id=USER, document_id=DocumentId("leave"))
        asked: list[str] = []
        retrieve = container.knowledge.retrieve

        async def spy(query, **kwargs):
            asked.append(query)
            return await retrieve(query, **kwargs)

        container.knowledge.retrieve = spy
        return asked

    async def test_courtesy_is_never_looked_up(self, container) -> None:
        asked = await self._ready(container)
        done = await _stream(container, "عامل ايه")
        assert asked == [] and done["sources"] == [] and done["searched_but_empty"] is False

    async def test_a_question_is_looked_up_and_says_what_was_used(self, container) -> None:
        asked = await self._ready(container)
        done = await _stream(container, "annual leave days for permanent staff")
        assert asked == ["annual leave days for permanent staff"]
        assert [s["title"] for s in done["sources"]] == ["Leave policy"]
        assert isinstance(done["sources"][0]["used"], bool)

    async def test_the_turn_reports_how_long_the_person_waited(self, container) -> None:
        await self._ready(container)
        assert (await _stream(container, "annual leave days"))["elapsed_ms"] > 0

    async def test_a_pinned_document_is_not_a_source_of_a_greeting(self, container) -> None:
        await self._ready(container)
        await container.cag.set_pin(DocumentId("leave"), owner_id=USER, pinned=True)
        assert (await _stream(container, "hello"))["sources"] == []

    async def test_a_pinned_document_the_answer_used_has_its_title(self, container) -> None:
        await self._ready(container)
        await container.cag.set_pin(DocumentId("leave"), owner_id=USER, pinned=True)
        prefix = await container.cag.prefix_for(USER)
        [source] = container.kernel._answer_sources(
            TurnRequest(message="how much leave do I get?", user_id=USER), prefix.citations, None, prefix,
            "Permanent staff get twenty one days of annual leave.")
        assert (source.title, source.used) == ("Leave policy", True)
