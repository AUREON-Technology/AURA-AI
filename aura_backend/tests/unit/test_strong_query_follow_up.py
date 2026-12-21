"""A forced search's query takes the question before it only for a follow-up that points back at it.

Review of #591 (2026-12-21): "any news?" after a private message used to send both to the search
engine. "its price in EGP" after "the new iPhone" still needs the earlier question.
"""

from __future__ import annotations

import pytest

from aura_core.kernel.kernel import AIKernel

PRIVATE = "my biopsy results from the clinic came back and I am worried"


@pytest.mark.parametrize("message", ["today's news?", "weather tomorrow", "اخبار النهارده"])
def test_a_short_message_that_does_not_point_back_goes_alone(message: str) -> None:
    query = AIKernel._strong_query(message, PRIVATE)
    assert "biopsy" not in query and query == " ".join(message.split())


@pytest.mark.parametrize("message", ["search for its price in EGP", "look it up online", "ابحث عن سعره"])
def test_a_follow_up_that_points_back_keeps_the_question(message: str) -> None:
    assert "iPhone" in AIKernel._strong_query(message, "how much is the new iPhone")
