from aura_logic.diagnostics import engine as E
from aura_logic.diagnostics.stats import mcnemar_exact, wilson


def R(arm, cat, i, out, target="True", answer="True", group=None, fam="f"):
    return {"arm": arm, "family": fam, "category": cat, "id": f"{cat}-{i}", "group": group or f"{cat}-{i}", "variant": 0,
            "target": target, "answer": answer, "outcome": out, "correct": out == "correct"}


def test_wilson_known_values():
    lo, hi = wilson(5, 10); assert abs(lo - 0.237) < 0.01 and abs(hi - 0.763) < 0.01
    assert wilson(0, 0) == (0.0, 1.0)


def test_mcnemar_exact_known_values():
    assert mcnemar_exact(0, 0) == 1.0 and abs(mcnemar_exact(10, 0) - 0.001953125) < 1e-9 and mcnemar_exact(3, 3) == 1.0


def test_small_n_is_not_a_verdict():
    recs = [R("m", "c", i, "wrong_answer") for i in range(3)]
    assert E.profile(recs)["m"]["f/c"]["verdict"] == "too_few"


def test_a_constant_answer_model_is_caught_not_credited():
    recs = [R("m", "c", i, "correct" if i % 3 == 0 else "wrong_answer", target="True" if i % 3 == 0 else "False", answer="True") for i in range(30)]
    row = E.profile(recs)["m"]["f/c"]
    assert row["answer_skew"]["share"] == 1.0 and row["rate"] < row["baseline"] and row["verdict"] == "below_baseline"
    assert any("response habit" in f["text"] or "below the" in f["text"] for f in E.analyse(recs)["findings"])


def test_infra_errors_are_excluded_from_accuracy_and_reported():
    recs = [R("m", "c", i, "correct") for i in range(6)] + [R("m", "c", 10 + i, "infra_error") for i in range(4)]
    row = E.profile(recs)["m"]["f/c"]
    assert row["n"] == 10 and row["n_scored"] == 6 and row["rate"] == 1.0
    assert any(f["kind"] == "harness" for f in E.analyse(recs)["findings"])


def test_paired_comparison_uses_only_shared_items_and_returns_none_otherwise():
    a = [R("aura-direct/x", "c", i, "correct" if i < 8 else "wrong_answer") for i in range(10)]
    b = [R("aura/chat|direct", "c", i, "correct" if i < 3 else "wrong_answer") for i in range(10)]
    c = E.compare(a + b, "aura-direct/x", "aura/chat|direct")
    assert (c["only_a"], c["only_b"], c["paired_items"]) == (5, 0, 10) and c["mcnemar_p"] < 0.1
    assert E.compare(a + [R("other", "zzz", 1, "correct")], "aura-direct/x", "other") is None


def test_brittleness_flags_mixed_groups():
    recs = []
    for g in range(6):
        recs += [R("m", "c", f"{g}a", "correct", group=f"g{g}"), R("m", "c", f"{g}b", "wrong_answer", group=f"g{g}")]
    assert E.consistency(recs)["m"]["f/c"]["brittle_share"] == 1.0


def test_baseline_regression_needs_non_overlapping_intervals():
    old = {"m": {"f/c": E._row([R("m", "c", i, "correct") for i in range(30)])}}
    bad = {"m": {"f/c": E._row([R("m", "c", i, "wrong_answer") for i in range(30)])}}
    near = {"m": {"f/c": E._row([R("m", "c", i, "correct" if i < 27 else "wrong_answer") for i in range(30)])}}
    assert E.compare_to_baseline(bad, old)[0]["status"] == "regression"
    assert E.compare_to_baseline(near, old) == []


def test_bare_replies_are_reported_as_their_own_finding():
    from aura_logic.diagnostics import engine
    recs = [{"arm": "a", "outcome": "correct", "correct": True, "family": "f", "category": "c", "group": "g", "variant": 0,
             "target": "Unknown", "answer": "Unknown", "flags": {"bare_reply": True}}]
    out = engine.findings(recs, {}, {})
    assert any("only the answer token" in f["text"] and f["evidence"]["count"] == 1 for f in out)
