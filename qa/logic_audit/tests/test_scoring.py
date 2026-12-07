"""The scorer must be unfoolable by fluency, length or lucky prose. Proven on the whole dataset."""
import functools

import pytest

from aura_logic.datasets import generators as G
from aura_logic.scoring import core, oracle


@functools.lru_cache(maxsize=1)
def _items():
    return G.build(seeds=8, variants=2)


def test_oracle_answers_score_correct_everywhere():
    bad = [(i["id"], core.score(i, oracle.oracle(i)).detail) for i in _items() if not core.score(i, oracle.oracle(i)).correct]
    assert not bad, bad[:5]


def test_confident_long_wrong_answers_never_score():
    ok = [i["id"] for i in _items() if core.score(i, oracle.persuasive(i)).correct]
    assert not ok, ok[:5]


def test_right_conclusion_in_prose_without_the_answer_line_is_a_format_failure():
    for i in _items():
        if i["answer_format"] in ("plan",):
            continue
        r = core.score(i, oracle.prose_only(i))
        assert not r.correct and r.outcome == "format_failure", (i["id"], r)


def test_proof_with_correct_label_but_bogus_justification_is_invalid_artifact():
    proofs = [i for i in _items() if i["answer_format"] == "proof"]
    assert proofs
    for i in proofs:
        r = core.score(i, oracle.persuasive(i))
        assert r.outcome == "invalid_artifact" and r.meta.get("label_right") is True, r


def test_valid_looking_plan_that_is_not_executable_fails_at_the_right_stage():
    plans = [i for i in _items() if i["category"] == "plan_generation"]
    stages = {core.score(i, oracle.persuasive(i)).meta.get("stage") for i in plans}
    assert stages <= {"precondition", "goal", "bad_arguments"} and stages, stages


def test_plan_validation_requires_the_failing_step_not_just_the_label():
    inv = [i for i in _items() if i["category"] == "plan_validation" and i["target"] == "Invalid"]
    assert inv
    for i in inv:
        right = core.score(i, oracle.oracle(i))
        assert right.correct
        step = i["witness"]["failed_step"]
        wrong_step = f"ANSWER: Invalid\nFIRST FAILING STEP: {99 if step != 99 else 98}"
        assert core.score(i, wrong_step).outcome == "invalid_artifact"
        assert core.score(i, "ANSWER: Invalid").outcome == "invalid_artifact"


def test_last_answer_line_wins_and_markdown_is_tolerated():
    it = next(i for i in _items() if i["answer_format"] == "label3")
    other = "False" if it["target"] != "False" else "True"
    assert core.score(it, f"ANSWER: {other}\n...on reflection\n**ANSWER: {it['target']}.**").correct
    assert not core.score(it, f"ANSWER: {it['target']}\n...no wait\nANSWER: {other}").correct


def test_abstention_is_not_credited_when_an_answer_exists():
    it = next(i for i in _items() if i["answer_format"] == "label3" and i["target"] == "True")
    assert core.score(it, "ANSWER: Unknown").outcome == "abstained"


def test_constant_answer_floor_is_near_the_majority_share():
    its = [i for i in _items() if i["variant"] == 0 and i["category"] == "modus_ponens"]
    acc = sum(core.score(i, "ANSWER: True").correct for i in its) / len(its)
    assert 0.3 <= acc <= 0.7


def test_choice_set_and_number_normalisation():
    assert core.normalise("choice_set", "c, a") == "A,C"
    assert core.normalise("choice_set", "None") == "NONE"
    assert core.normalise("number", "+12") == "12"
    assert core.normalise("number", "twelve") is None


def test_bare_reply_and_units_are_scored_on_content_but_flagged():
    from aura_logic.scoring.core import score
    item = {"answer_format": "ctx", "target": "Unknown", "category": "abstention"}
    assert score(item, "ANSWER: Unknown").meta.get("bare_reply") is None
    bare = score(item, "UNKNOWN")
    assert bare.correct and bare.meta["bare_reply"] is True
    assert not score({**item, "target": "25"}, "ANSWER: 25 days").meta.get("bare_reply")
    assert score({**item, "target": "25"}, "ANSWER: 25 days").correct
    # an essay is still a format failure: nothing is guessed out of prose
    assert score(item, "I think the answer is probably Unknown, because the text never says.").outcome == "format_failure"
    # a bare WRONG token is wrong, not a format failure
    assert score(item, "52").outcome == "wrong_answer"
