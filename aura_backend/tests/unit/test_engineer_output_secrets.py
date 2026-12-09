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

    # Security review of ENG-B06: git C-quotes unusual names. A quoted header must start a new
    # file, be unquoted before the secret check, and an unreadable one must withhold.
    def test_a_quoted_secret_header_after_a_normal_file_is_still_withheld(self) -> None:
        diff = (
            'diff --git a/app.py b/app.py\n--- a/app.py\n+++ b/app.py\n@@ -1 +1 @@\n-a\n+b\n'
            'diff --git "a/my \\"prod\\"/.env" "b/my \\"prod\\"/.env"\n'
            '--- "a/my \\"prod\\"/.env"\n+++ "b/my \\"prod\\"/.env"\n'
            "@@ -1 +1 @@\n-TOKEN=old-not-real\n+TOKEN=new-not-real"
        )
        text = withhold_secret_diffs(diff)
        assert "new-not-real" not in text and "old-not-real" not in text
        assert "+b" in text

    def test_a_non_ascii_quoted_secret_path_is_decoded_and_withheld(self) -> None:
        # git writes "é" as \303\251 when core.quotePath is on (the default).
        diff = (
            'diff --git "a/caf\\303\\251/.env" "b/caf\\303\\251/.env"\n'
            "@@ -1 +1 @@\n+KEY=new-not-real"
        )
        assert "new-not-real" not in withhold_secret_diffs(diff)

    def test_a_header_this_parser_cannot_read_withholds_its_hunks(self) -> None:
        diff = 'diff --git "a/unterminated\n@@ -1 +1 @@\n+KEY=new-not-real'
        assert "new-not-real" not in withhold_secret_diffs(diff)

    def test_a_quoted_ordinary_path_is_kept(self) -> None:
        diff = 'diff --git "a/my \\"x\\".py" "b/my \\"x\\".py"\n@@ -1 +1 @@\n+print(1)'
        assert "+print(1)" in withhold_secret_diffs(diff)

    def test_text_that_is_not_a_diff_comes_back_unchanged(self) -> None:
        assert withhold_secret_diffs("nothing changed") == "nothing changed"
        assert withhold_secret_diffs("") == ""


class TestIsSecretPath:
    def test_a_name_ending_in_env_is_secret_like_the_daemon_says(self) -> None:
        from aura_core.domain.engineer_output import is_secret_path

        for path in (".env", "config/.env.production", "prod.env", "deploy/local.ENV"):
            assert is_secret_path(path), path
        # The example exemption is for the ``*.env`` suffix rule only. A ``.env.*`` name stays
        # withheld whatever follows the dot (the older, stricter rule), ``.env.example`` included:
        # its body is not shown, which errs on the safe side.
        assert is_secret_path(".env.example")
        for path in ("sample.env", "env.example.env", "src/environment.py", "README.md"):
            assert not is_secret_path(path), path


class TestRunDetail:
    def test_a_git_diff_record_never_holds_a_secret_body(self) -> None:
        detail = run_detail("git_diff", {}, _GIT_DIFF)

        assert "sk-new-not-real" not in (detail["diff"] or "")
        assert all("sk-new-not-real" not in (b.get("diff") or "") for b in detail["blocks"])
        assert '+print("new")' in detail["diff"]
