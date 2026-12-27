"""When an answer written without the person's private content should say so (``planning/private_intent.py``)."""

from __future__ import annotations

import pytest

from aura_core.planning.private_intent import asks_for_private

TOOLS = ("propose_task", "list_tasks", "list_finance_records", "create_image", "clone_repository")


@pytest.mark.parametrize("message", [
    "Summarise my contract file", "what did I tell you about the exam?", "plan my week", "What's in the attached PDF?",
    "How many days of annual leave do I get?", "summarize report-2026.pdf", "what do you know about me",
    "add a task to buy milk", "generate an image of a cat", "clone https://github.com/a/b and review it",
    "لخّص لي ملف العقد بتاعي", "إيه اللي في الملف ده؟", "فاكر قلتلك إيه امبارح؟", "كم صرفت الشهر ده", "نظم لي أسبوعي",
    "راجع مشروعي", "ذكرني أكلم أحمد بكرة",
])
def test_asks_for_something_private(message: str) -> None:
    assert asks_for_private(message, TOOLS)


@pytest.mark.parametrize("message", [
    "solve this equation:\nthe integration of tanh(x)", "hello", "thanks!", "What is the capital of France?",
    "solve my equation x^2 = 4", "in my opinion tea is better, what about you?", "How do I get to the airport?",
    "write a poem about the sea", "explain recursion", "Which plan is cheaper, $5 or $10?",
    "احسب تكامل tanh(x)", "شكرا", "إيه عاصمة فرنسا؟", "اكتب قصيدة عن البحر", "اشرح لي قانون نيوتن",
])
def test_a_plain_question_does_not(message: str) -> None:
    assert not asks_for_private(message, TOOLS)
