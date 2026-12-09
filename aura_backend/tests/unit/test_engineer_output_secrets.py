"""A secret file's diff is counted, never stored or shown (audit 2026-12-08, ENG-B06).

``git_diff`` returns one diff for many files, so the record-wide guard in ``run_detail`` (which looks
at a single ``path``) never saw a ``.env`` inside it: the whole body went into the run ledger and
``GET /engineering/runs``. ``withhold_secret_diffs`` drops a secret file's hunks per file.
"""

from __future__ import annotations

from aura_core.domain.engineer_output import (
    SECRET_DIFF_WITHHELD,
    run_detail,
    withhold_secret_diffs,
)

_GIT_DIFF = """diff --git a/src/app.py b/src/app.py
index 1111111..2222222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -1 +1 @@
-print("old")
+print("new")
diff --git a/.env b/.env
index 3333333..4444444 100644
--- a/.env
+++ b/.env
@@ -1,2 +1,2 @@
--- not a header, a removed line
+++ not a header, an added line
-API_KEY=sk-old-not-real
+API_KEY=sk-new-not-real
diff --git a/README.md b/README.md
--- a/README.md
+++ b/README.md
@@ -1 +1 @@
-hello
+hello world"""


class TestWithholdSecretDiffs:
    def test_a_secret_file_s_hunks_are_dropped_and_its_header_kept(self) -> None:
        text = withhold_secret_diffs(_GIT_DIFF)

        assert "sk-old-not-real" not in text and "sk-new-not-real" not in text
        assert "diff --git a/.env b/.env" in text, "which secret file changed is still said"
        assert SECRET_DIFF_WITHHELD in text

    def test_a_hunk_line_shaped_like_a_header_does_not_end_the_secret_file_early(self) -> None:
        text = withhold_secret_diffs(_GIT_DIFF)
        assert "not a header" not in text

    def test_every_other_file_is_kept_as_it_was(self) -> None:
        text = withhold_secret_diffs(_GIT_DIFF)
        assert '+print("new")' in text
        assert "+hello world" in text

    def test_a_plain_unified_diff_of_a_key_is_withheld(self) -> None:
        plain = "--- a/certs/server.key\n+++ b/certs/server.key\n@@ -1 +1 @@\n-OLDKEY\n+NEWKEY"
        text = withhold_secret_diffs(plain)
        assert "OLDKEY" not in text and "NEWKEY" not in text
        assert "+++ b/certs/server.key" in text

    def test_text_that_is_not_a_diff_comes_back_unchanged(self) -> None:
        assert withhold_secret_diffs("nothing changed") == "nothing changed"
        assert withhold_secret_diffs("") == ""


class TestRunDetail:
    def test_a_git_diff_record_never_holds_a_secret_body(self) -> None:
        detail = run_detail("git_diff", {}, _GIT_DIFF)

        assert "sk-new-not-real" not in (detail["diff"] or "")
        assert all("sk-new-not-real" not in (b.get("diff") or "") for b in detail["blocks"])
        assert '+print("new")' in detail["diff"]
