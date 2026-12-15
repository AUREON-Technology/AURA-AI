import json, shutil
import pytest
from aura_logic.datasets import external, fetch
from aura_logic.scoring.core import score

pytestmark = pytest.mark.skipif(not fetch.LOCK.exists(), reason="external data not fetched (explicit opt-in: python -m aura_logic.datasets.fetch)")


@pytest.mark.parametrize("name", sorted(external.LOADERS))
def test_loader_is_deterministic_and_well_formed(name):
    a, b = external.load(name), external.load(name)
    assert a == b and len(a) > 20
    for it in a:
        assert it["target"] and it["prompt"] and it["answer_format"] in {"yesno", "label3_fol", "entail", "letter"}
        assert it["witness"]["source"]["license"]                    # no item without a declared license
    cats = {it["category"] for it in a}
    assert len(cats) >= 1


@pytest.mark.parametrize("name", sorted(external.LOADERS))
def test_scorer_accepts_the_benchmarks_own_label_and_rejects_the_opposite(name):
    it = external.load(name)[0]
    good = score(it, f"ANSWER: {it['target']}")
    assert good.correct and good.outcome == "correct"
    others = {"yesno": {"Yes": "No", "No": "Yes"}, "entail": {"Entailment": "Not entailment", "Not entailment": "Entailment"},
              "label3_fol": {"True": "False", "False": "True", "Uncertain": "True"}, "letter": {"A": "B", "B": "A", "C": "A", "D": "A"}}
    wrong = score(it, f"ANSWER: {others[it['answer_format']][it['target']]}")
    assert not wrong.correct and wrong.outcome == "wrong_answer"


def test_tampered_data_is_refused(tmp_path, monkeypatch):
    lock = json.loads(fetch.LOCK.read_text())
    name = "folio"
    root = fetch.EXT / name
    victim = root / next(iter(lock["datasets"][name]["files"]))
    original = victim.read_bytes()
    try:
        victim.write_bytes(original + b"\n")
        with pytest.raises(RuntimeError, match="pinned SHA-256"):
            fetch.verify_lock(name)
    finally:
        victim.write_bytes(original)
    assert fetch.verify_lock(name) == root


def test_unlicensed_datasets_are_not_in_the_lock_as_fetched():
    lock = json.loads(fetch.LOCK.read_text())
    assert not ({"proofwriter", "planbench"} & {k for k, v in lock["datasets"].items() if v["status"] == "fetched"})
    assert {"proofwriter", "planbench", "logicgame", "rulearena", "acpbench_hard", "arc_agi_2"} <= set(lock["not_run"])
