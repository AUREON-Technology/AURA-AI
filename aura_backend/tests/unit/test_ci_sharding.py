"""The CI shard split: every module lands in exactly one shard, and the split is stable."""

from __future__ import annotations

from tests.conftest import assign_shards

WEIGHTS = {"a.py": 50, "b.py": 30, "c.py": 30, "d.py": 5, "e.py": 1}


def test_every_module_is_in_exactly_one_shard() -> None:
    assert set(assign_shards(WEIGHTS, 3)) == set(WEIGHTS)


def test_the_split_is_the_same_every_time() -> None:
    assert assign_shards(WEIGHTS, 3) == assign_shards(dict(reversed(list(WEIGHTS.items()))), 3)


def test_no_shard_is_left_idle_when_there_are_enough_modules() -> None:
    assert set(assign_shards(WEIGHTS, 3).values()) == {0, 1, 2}
