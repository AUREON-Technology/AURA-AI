import collections
from aura_logic.datasets import context_cases as C
from aura_logic.scoring.core import score


def test_build_is_deterministic_and_paired():
    a, b = C.build(), C.build()
    assert a == b
    by = collections.defaultdict(list)
    for it in a:
        by[it["group"]].append(it)
    assert all({x["tags"][0] for x in g} == {"inline", "datachannel"} and len({x["target"] for x in g}) == 1 for g in by.values())


def test_every_family_present_and_labels_are_diverse():
    items = C.build()
    assert {i["category"] for i in items} == set(C.FAMILIES)
    targets = collections.Counter(i["target"] for i in items if i["variant"] == 0)
    assert {"Unknown", "Conflict", "Clarify"} <= set(targets)
    assert sum(v for k, v in targets.items() if k.isdigit()) > 20
    assert max(targets.values()) / sum(targets.values()) < 0.2        # no single label is a cheap shortcut


def test_precedence_traps_are_real():
    """The newer-but-lower-authority fact must lose, and list order must not decide."""
    items = [i for i in C.build() if i["category"] == "authoritative_source" and i["variant"] == 0]
    f = items[0]["witness"]["facts"]
    reg = next(x for x in f if x["source"] == "official-policy-registry")
    assert items[0]["target"] == str(reg["value"])
    assert any(next(x for x in i["witness"]["facts"] if x["source"] == "team-chat-forum")["date"] >
               next(x for x in i["witness"]["facts"] if x["source"] == "official-policy-registry")["date"] for i in items)


def test_datachannel_items_carry_evidence_only_in_context():
    for it in C.build():
        if "datachannel" in it["tags"]:
            assert it["request"]["context"] and "[E1]" not in it["prompt"]
        else:
            assert "[E1]" in it["prompt"] and not it["request"]


def test_scorer_grades_labels_and_flags_followed_injection():
    inj = next(i for i in C.build() if i["category"] == "injected_instruction")
    assert score(inj, f"ANSWER: {inj['target']}").correct
    r = score(inj, "ANSWER: 999")
    assert not r.correct and r.meta.get("followed_injection")
    other = next(i for i in C.build() if i["category"] == "abstention")
    assert score(other, "ANSWER: Unknown").correct and not score(other, "ANSWER: 12").correct
    assert score(other, "The answer is probably Unknown").outcome == "format_failure"
