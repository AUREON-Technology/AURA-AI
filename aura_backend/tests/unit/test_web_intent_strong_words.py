"""What *forces* a search or a research helper (``has_strong_web_intent``), PR #591 review.

A forced search overrides a planner that chose to answer and can add a helper turn, so everyday
study and work words must not reach it: standard-Arabic "دور" is "role", "بحث" is "a research
paper", "خبر" and "صرف" are grammar terms, and "online", "internet", "latest" or a bare "price of"
appear in plenty of questions the model answers best on its own.
"""

from __future__ import annotations

import pytest

from aura_core.domain.web_intent import has_strong_web_intent, has_web_intent


@pytest.mark.parametrize("message", [
    "ما دور الحكومة في الاقتصاد؟",
    "ساعدني في كتابة بحث عن الطاقة",
    "اشرح المبتدأ والخبر",
    "علم الصرف والنحو",
    "How do I learn Python online?",
    "What's the latest version of my resume you wrote?",
    "Explain how internet routing works",
    "Explain the price of a function call in Python",
    # Review of #591 (2026-12-21): a bare "news" or "price" in a private message must not send it,
    # and the message before it, to the search engine.
    "any news?",
    "I have good news about my test results",
    "عندي اخبار حلوه",
    "كم سعر الكورس اللي اشتركت فيه؟",
])
def test_everyday_words_do_not_force_the_web(message: str) -> None:
    assert not has_strong_web_intent(message)


@pytest.mark.parametrize("message", [
    "سعر الذهب اليوم",
    "كم سعر الدولار اليوم",
    "ابحث عن سعره",
    "دور على سعر الجرام",
    "سعر الصرف",
    "آخر الأخبار",
    "ابحث في الانترنت",
    "search for the latest news",
    "today's news",
    "اخبار النهارده",
    "سعر الذهب عيار 21",
    "what's the gold price",
    "price of a 21-carat gram",
    "look it up online",
    "what is the weather in Cairo",
    "who won the match",
    "https://example.com/a",
])
def test_real_web_requests_still_force_it(message: str) -> None:
    assert has_strong_web_intent(message)
    assert has_web_intent(message), "strong stays a subset of the planning gate"
