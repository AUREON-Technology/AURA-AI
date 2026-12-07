import collections

from aura_logic.datasets import memory_cases as M
from aura_logic.datasets.loader import read_items


def test_build_is_deterministic_and_paired_by_distance():
    a, b = M.build(), M.build()
    assert a == b
    by = collections.defaultdict(list)
    for it in a:
        by[it["group"]].append(it)
    assert all({x["tags"][0] for x in g} == {"near", "far"} and len({x["target"] for x in g}) == 1 for g in by.values())


def test_far_items_put_the_facts_beyond_the_default_window():
    for it in M.build():
        n_facts = len(it["witness"]["facts"])
        fillers = len(it["turns"]) - n_facts
        assert fillers == (3 if it["tags"][0] == "far" else 0)


def test_all_families_and_label_kinds_present():
    items = M.build()
    assert {i["category"] for i in items} == set(M.FAMILIES)
    targets = {i["target"] for i in items}
    assert {"Unknown", "Conflict"} <= targets and any(t.isdigit() for t in targets)


def test_loader_serves_dataset_and_turns_never_contain_the_answer_label_word_alone():
    items = read_items("aura-memory-v1", variants=[0])
    assert items and all(it["turns"] for it in items)
    assert all("ANSWER" not in t for it in items for t in it["turns"])
