"""The heuristic reranker matches English word forms and ignores question words.

Found by the ai-golden suite (``qa/datasets/golden-v1.jsonl``, case ``rag-meals``): asked "What is the
daily meal reimbursement cap at Northwind?", the passage that answers it ("Meals are capped at 40
dollars per day.") scored 0.3413 against the production floor of 0.35 and was dropped, because only
"northwind" matched -- "meal"/"meals", "cap"/"capped", "reimbursement"/"reimburses" and
"daily"/"day" are different tokens, and "what" counted as a query term no passage can contain.

The fix lives in the reranker's scoring only (``_rerank_terms``): ``tokenize``, and so the lexical
index, is unchanged and needs no reindex. Arabic tokens were already light-stemmed and pass through.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aura_core.knowledge.retrieval import (
    HeuristicReranker,
    _rerank_terms,
    english_light_stem,
    tokenize,
)

PRODUCTION_FLOOR = 0.35
_GOLDEN = Path(__file__).resolve().parents[3] / "qa" / "datasets" / "golden-v1.jsonl"


def _golden_case(case_id: str) -> dict:
    for line in _GOLDEN.read_text(encoding="utf-8").splitlines():
        if line.strip():
            case = json.loads(line)
            if case["id"] == case_id:
                return case
    raise AssertionError(f"{case_id} is not in {_GOLDEN.name}")


async def _scores(query: str, documents: list[dict]) -> dict[str, float]:
    ranked = await HeuristicReranker().rerank(query, [d["content"] for d in documents])
    return {documents[i]["title"]: score for i, score in ranked}


class TestTheGoldenMealsCase:
    async def test_the_answering_passage_clears_the_floor_and_outranks_the_other(self) -> None:
        case = _golden_case("rag-meals")
        query = case["turns"][0]
        assert query == "What is the daily meal reimbursement cap at Northwind?"

        scores = await _scores(query, case["documents"])

        right, wrong = scores["Expense policy"], scores["Leave policy"]
        assert case["expect"]["cites"] == "Expense policy"
        assert right >= PRODUCTION_FLOOR, f"was 0.3413 before stemming; now {right:.4f}"
        assert right > wrong
        assert right == pytest.approx(0.8413, abs=1e-4)

    async def test_the_leave_case_still_ranks_its_own_passage_first(self) -> None:
        case = _golden_case("rag-leave")
        scores = await _scores(case["turns"][0], case["documents"])
        assert scores["Leave policy"] >= PRODUCTION_FLOOR
        assert scores["Leave policy"] > scores["Expense policy"]

    async def test_a_question_the_documents_do_not_answer_stays_under_the_floor(self) -> None:
        """``rag-unknown``: dropping "what" must not lift an unrelated passage over the gate."""
        case = _golden_case("rag-unknown")
        scores = await _scores(case["turns"][0], case["documents"])
        assert max(scores.values()) < PRODUCTION_FLOOR


class TestEnglishLightStem:
    @pytest.mark.parametrize(
        "variants",
        [
            ("meal", "meals"),
            ("cap", "capped", "capping"),
            ("reimbursement", "reimburses", "reimbursed", "reimbursing", "reimburse"),
            ("daily", "day", "days"),
            ("policy", "policies"),
            ("class", "classes"),
            ("month", "monthly"),
            ("book", "booking"),
        ],
    )
    def test_word_forms_meet(self, variants: tuple[str, ...]) -> None:
        assert len({english_light_stem(v) for v in variants}) == 1, [english_light_stem(v) for v in variants]

    @pytest.mark.parametrize(
        "token",
        ["aura-4419", "v2.1.0", "40", "only", "status", "analysis", "comment", "need", "thing",
         "staff", "per", "is"],
    )
    def test_identifiers_numbers_and_short_or_protected_words_are_left_alone(self, token: str) -> None:
        assert english_light_stem(token) == token

    def test_unrelated_words_are_not_folded_together(self) -> None:
        assert english_light_stem("comment") != english_light_stem("come")
        assert english_light_stem("staff") == english_light_stem("staffs")
        assert english_light_stem("call") == english_light_stem("called") != english_light_stem("cal")

    def test_arabic_passes_through_already_stemmed(self) -> None:
        text = "الطلاب يدرسون"
        assert _rerank_terms(text) == tokenize(text)


class TestOnlyTheRerankerChanges:
    def test_the_lexical_tokenizer_is_unchanged(self) -> None:
        """BM25 indexes ``tokenize``'s output; it still keeps question words and word forms, so an
        existing lexical index stays valid."""
        assert tokenize("What meals are capped?") == ["what", "meals", "capped"]

    def test_question_words_are_not_reranking_terms(self) -> None:
        assert _rerank_terms("What, when, where, which, who, why and how meals?") == ["meal"]

    async def test_a_question_made_only_of_question_words_scores_nothing(self) -> None:
        assert await HeuristicReranker().rerank("what is it?", ["Meals are capped."]) == [(0, 0.0)]

    async def test_an_out_of_corpus_query_still_scores_under_the_floor(self, handbook) -> None:
        scores = await HeuristicReranker().rerank("the melting point of tungsten", [handbook])
        assert scores[0][1] < PRODUCTION_FLOOR
