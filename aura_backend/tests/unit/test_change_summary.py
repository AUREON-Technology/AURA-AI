"""Line counts, the result-text format the edit tools write, and the diff the phone reads."""
from aura_core.domain.change_summary import (
    CUT_MARKER, MAX_DIFF_BYTES, FileChange, argument_diffs, format_counts, is_secret_path,
    line_counts, parse_changes, unified_diff,
)


def test_counts_replace_insert_delete():
    assert line_counts("a\nb\nc\n", "a\nB\nc\nd\n") == (2, 1)
    assert line_counts(None, "x\ny\n") == (2, 0)
    assert line_counts("x\ny\n", None) == (0, 2)
    assert line_counts("same\n", "same\n") == (0, 0)


def test_unknown_removed_is_not_zero():
    assert format_counts(3, None) == "(+3 -?)"
    assert parse_changes("write_file", "Wrote 9 bytes to a.py (+3 -?)", {"path": "a.py"}) == [
        FileChange("a.py", 3, None)]


def test_single_file_results_parse_back():
    assert parse_changes("edit_file", "Edited src/a.py (1 replacement) (+9 -2)\nnote", {"path": "src/a.py"}) == [
        FileChange("src/a.py", 9, 2)]
    assert parse_changes("delete_file", "Deleted a.py", {"path": "a.py"}) == []  # a delete keeps its exact text
    assert parse_changes("edit_file", "Edited a.py (1 replacement)", {"path": "a.py"}) == []  # an older result


def test_multi_file_result_parses_each_file():
    text = "Wrote/edited 2 file(s): a.py (+1 -0), dir/b.py (+3 -?)"
    assert parse_changes("write_files", text, {}) == [FileChange("a.py", 1, 0), FileChange("dir/b.py", 3, None)]


def test_diff_is_capped_and_marked():
    big = "".join(f"line {i}\n" for i in range(40_000))
    text, cut = unified_diff("big.txt", "", big)
    assert cut and len(text.encode()) <= MAX_DIFF_BYTES
    assert argument_diffs("write_file", {"path": "big.txt", "content": big})["big.txt"].endswith(CUT_MARKER)


def test_argument_diffs_for_edits_and_multi_writes():
    d = argument_diffs("edit_file", {"path": "a.py", "find": "x = 1\n", "replace": "x = 2\n"})["a.py"]
    assert "-x = 1" in d and "+x = 2" in d
    many = argument_diffs("write_files", {"operations": [
        {"path": "a", "content": "new\n"}, {"path": "b", "find": "o", "replace": "n"}]})
    assert set(many) == {"a", "b"}


def test_secret_paths():
    for p in (".env", "app/.env.production", "keys/server.pem", "home/.ssh/config", "id_rsa", "C:\\x\\.env"):
        assert is_secret_path(p), p
    for p in ("src/env.py", "README.md", "environment.ts"):
        assert not is_secret_path(p), p
