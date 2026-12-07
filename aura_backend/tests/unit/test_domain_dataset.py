"""Dataset checks and splits for the domain fine-tuning kit (stdlib only, no model)."""

from __future__ import annotations

import json

import pytest

from aura_core.learning.domain_dataset import arabic_ratio, prose_of, split_jsonl, validate_jsonl


def row(user: str, assistant: str, **extra) -> str:
    return json.dumps({"messages": [{"role": "user", "content": user},
                                    {"role": "assistant", "content": assistant}], **extra},
                      ensure_ascii=False)


AR_OK = row("ما هو الـ recursion؟",
            "الـ recursion هو أن تستدعي الدالة نفسها حتى تصل إلى حالة الإيقاف. مثال:\n"
            "```python\ndef fact(n):\n    return 1 if n <= 1 else n * fact(n - 1)\n```\n"
            "وهنا $n! = n \\cdot (n-1)!$ لكل $n \\ge 1$.")
EN_OK = row("What is recursion?",
            "Recursion is when a function calls itself until it reaches a base case, "
            "for example:\n```python\ndef f(n):\n    return 1 if n <= 1 else n * f(n-1)\n```")


def codes(report):
    return {(i.line, i.code) for i in report.issues}


def test_prose_drops_code_and_maths_so_arabic_around_english_code_passes():
    ratio, letters = arabic_ratio(prose_of(json.loads(AR_OK)["messages"][1]["content"]))
    assert ratio > 0.8 and letters > 20  # English terms inside the prose count as Latin
    assert validate_jsonl(AR_OK, language="ar").ok


def test_english_answer_in_the_arabic_file_is_an_error_and_vice_versa():
    r = validate_jsonl(EN_OK, language="ar")
    assert not r.ok and (1, "language") in codes(r)
    r = validate_jsonl(AR_OK, language="en")
    assert not r.ok and (1, "language") in codes(r)
    assert validate_jsonl(EN_OK, language="en").ok


def test_mostly_code_answers_are_not_judged_on_language():
    only_code = row("اكتب دالة", "```python\nprint('hi')\n```")
    assert validate_jsonl(only_code, language="ar").ok


def test_translated_code_is_warned():
    translated = row("اكتب دالة", "الحل:\n```\n" + "دالة جمع أ ب ارجع أ زائد ب نهاية " * 3 + "\n```")
    r = validate_jsonl(translated, language="ar")
    assert (1, "code_translated") in codes(r) and r.ok  # a warning, not an error


@pytest.mark.parametrize("bad", [
    row("q", "```python\nx = 1"),                    # open fence
    row("q", "so $$ x = 1"),                          # open display maths
    row("q", "so \\( x = 1"),                         # open inline maths
])
def test_unbalanced_code_and_maths_are_errors(bad):
    r = validate_jsonl(bad, language="en")
    assert (1, "unbalanced") in codes(r)


def test_structure_errors():
    bad_role = json.dumps({"messages": [{"role": "bot", "content": "x"}]})
    no_answer = json.dumps({"messages": [{"role": "user", "content": "x"}]})
    empty = json.dumps({"messages": [{"role": "user", "content": "x"},
                                     {"role": "assistant", "content": "  "}]})
    two_users = json.dumps({"messages": [{"role": "user", "content": "x"},
                                         {"role": "user", "content": "y"},
                                         {"role": "assistant", "content": "z"}]})
    r = validate_jsonl("\n".join([bad_role, no_answer, empty, two_users, "{oops", "[1]"]),
                       language="en")
    assert {i.line for i in r.errors} == {1, 2, 3, 4, 5, 6}
    assert r.valid_rows == 0 and not r.ok


def test_system_message_is_allowed():
    ok = json.dumps({"messages": [{"role": "system", "content": "s"},
                                  {"role": "user", "content": "u"},
                                  {"role": "assistant", "content": "an answer"}]})
    assert validate_jsonl(ok, language="en").ok


def test_exact_duplicates_are_errors_and_near_duplicates_warnings():
    a = row("Explain binary search on a sorted array of integers in detail please",
            "Halve the range at each step until the target is found or the range is empty.")
    shouting = row("explain BINARY search on a sorted array of integers, in detail please!!",
                   "Halve the range at each step until the target is found or the range is empty.")
    near = row("Explain binary search on a sorted array of integers in detail please today",
               "Halve the range at each step until the target is found or the range is empty.")
    r = validate_jsonl("\n".join([a, a, near]), language="en", near_duplicate_threshold=0.75)
    assert (2, "duplicate") in codes(r)
    # case and punctuation do not make a row different
    assert (2, "duplicate") in codes(validate_jsonl("\n".join([a, shouting]), language="en"))
    assert (3, "near_duplicate") in codes(r) and (3, "duplicate") not in codes(r)


def test_validation_never_modifies_input_and_reports_valid_count():
    text = "\n".join([EN_OK, row("q", "```python")])
    before = text
    r = validate_jsonl(text, language="en")
    assert text == before and (r.rows, r.valid_rows) == (2, 1)
    assert r.as_dict()["issue_counts"]["unbalanced"] == 1


def _corpus(n=100):
    lines = []
    for i in range(n):
        lines.append(row(f"Question number {i} about topic {i % 17} with unique words w{i}",
                         f"Answer {i}", group=f"g{i // 2}"))
    return "\n".join(lines)


def test_split_is_deterministic_keeps_groups_whole_and_preserves_lines():
    text = _corpus()
    a = split_jsonl(text, seed=1, validation=0.1, test=0.1)
    b = split_jsonl(text, seed=1, validation=0.1, test=0.1)
    assert a == b
    assert sum(map(len, a.values())) == 100
    assert sorted(sum(a.values(), [])) == sorted(text.splitlines())  # byte for byte
    groups = {name: {json.loads(l)["group"] for l in lines} for name, lines in a.items()}
    assert not groups["train"] & groups["test"]
    assert not groups["train"] & groups["validation"]
    assert not groups["validation"] & groups["test"]
    assert len(a["test"]) == 10 and len(a["validation"]) == 10
    assert split_jsonl(text, seed=2, validation=0.1, test=0.1) != a


def test_split_merges_paraphrases_into_one_group():
    base = "Explain how a hash table handles collisions using chaining with linked lists"
    lines = [row(base, "a"), row(base + " today", "b")] + [
        row(f"Unrelated {i} question zebra{i} apple{i} banana{i} cherry{i}", "c") for i in range(30)
    ]
    for seed in range(5):
        parts = split_jsonl("\n".join(lines), seed=seed, validation=0.1, test=0.1)
        homes = {name for name, ls in parts.items() for l in ls
                 if json.loads(l)["messages"][0]["content"].startswith("Explain how a hash")}
        assert len(homes) == 1


def test_zero_fractions_and_bad_fractions():
    parts = split_jsonl(_corpus(10), validation=0.0, test=0.0)
    assert len(parts["train"]) == 10 and not parts["test"] and not parts["validation"]
    with pytest.raises(ValueError):
        split_jsonl(_corpus(10), validation=0.6, test=0.5)
    with pytest.raises(ValueError):
        validate_jsonl("", language="fr")
