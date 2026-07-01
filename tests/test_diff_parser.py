"""Tests for diff parsing — line counting, detection signals, redaction, truncation."""

from __future__ import annotations

import pytest

pytest.importorskip("code_analysis.diff_parser")

from code_analysis.diff_parser import (
    count_lines,
    detect_debug_additions,
    detect_linter_disable_additions,
    detect_todo_additions,
    redact_secrets,
    truncate_patch,
)

from tests.fixtures.sample_patches import (
    PATCH_MIXED,
    PATCH_WITH_DEBUG,
    PATCH_WITH_LINTER_DISABLE,
    PATCH_WITH_SECRETS,
    PATCH_WITH_TODO,
    PYTHON_ADDITION_PATCH,
    PYTHON_DELETION_PATCH,
    PYTHON_SIMPLE_PATCH,
)


# ═══════════════════════════════════════════════════════════════════════
# count_lines
# ═══════════════════════════════════════════════════════════════════════


class TestCountLines:
    """Added / deleted line counting from unified-diff patches."""

    def test_simple_patch_counts(self) -> None:
        added, deleted = count_lines(PYTHON_SIMPLE_PATCH)
        assert added == 3  # + lines (not +++)
        assert deleted == 1  # - lines (not ---)

    def test_addition_only(self) -> None:
        added, deleted = count_lines(PYTHON_ADDITION_PATCH)
        assert added == 10
        assert deleted == 0

    def test_deletion_only(self) -> None:
        added, deleted = count_lines(PYTHON_DELETION_PATCH)
        assert added == 0  # no additions
        assert deleted == 8  # blank lines + function defs + return statements

    def test_empty_patch(self) -> None:
        added, deleted = count_lines("")
        assert added == 0
        assert deleted == 0

    def test_no_diff_lines(self) -> None:
        added, deleted = count_lines("just some text\nno diff markers")
        assert added == 0
        assert deleted == 0

    def test_only_header_lines(self) -> None:
        added, deleted = count_lines("--- a/foo\n+++ b/foo")
        assert added == 0
        assert deleted == 0

    def test_whitespace_only_changes(self) -> None:
        """Whitespace-only diffs still count as lines."""
        patch = """@@ -1,3 +1,3 @@
 def foo():
-    x = 1
+    x = 1  
     return x
 """
        added, deleted = count_lines(patch)
        assert added == 1
        assert deleted == 1

    def test_trailing_newline_edge(self) -> None:
        patch = """@@ -1 +1 @@
-old line
+new line"""
        added, deleted = count_lines(patch)
        assert added == 1
        assert deleted == 1

    def test_context_lines_not_counted(self) -> None:
        patch = """@@ -5,8 +5,10 @@
 context line one
 context line two
-old deleted line
+new added line
 context line three
 """
        added, deleted = count_lines(patch)
        assert added == 1
        assert deleted == 1


# ═══════════════════════════════════════════════════════════════════════
# detect_debug_additions
# ═══════════════════════════════════════════════════════════════════════


class TestDetectDebugAdditions:
    """Detection of leftover debug statements in added lines."""

    def test_detects_print(self) -> None:
        matches = detect_debug_additions(PATCH_WITH_DEBUG)
        assert any("print" in m for m in matches)
        # NOTE: ``import pdb; pdb.set_trace()`` is matched by the ``import pdb``
        # pattern (the whole line is returned), so we check for that.
        assert any("import pdb" in m for m in matches)

    def test_no_debug_in_clean_patch(self) -> None:
        matches = detect_debug_additions(PYTHON_SIMPLE_PATCH)
        assert matches == []

    def test_various_debug_patterns(self) -> None:
        patch = """@@ -0,0 +1,5 @@
+print("hello")
+console.log("debug")
+debugger
+pdb.set_trace()
+breakpoint()
"""
        matches = detect_debug_additions(patch)
        assert len(matches) >= 4
        assert any("print" in m for m in matches)
        assert any("console.log" in m for m in matches)
        assert any("debugger" in m for m in matches)
        assert any("pdb.set_trace" in m for m in matches)
        assert any("breakpoint" in m for m in matches)

    def test_empty_patch_empty_list(self) -> None:
        assert detect_debug_additions("") == []

    def test_commented_print_not_detected(self) -> None:
        """A commented-out print in an added line matches the regex
        only if the print statement is syntactically active.  The source
        pattern ``^\\+\\s*print\\s*\\(`` matches print-calls, not comments."""
        patch = """@@ -0,0 +1,2 @@
+# print("commented out")
+pass
"""
        matches = detect_debug_additions(patch)
        # The line ``+# print("commented out")`` starts with ``+``, then ``#``,
        # then ``print(...)``.  The regex ``^\\+\\s*print\\s*\\(`` would match
        # this because ``\\s*`` matches zero or more whitespace after ``+``,
        # and ``#`` is not whitespace — so this does NOT match!
        # The source regex requires ``+`` immediately followed by optional
        # whitespace then ``print(``.  The ``#`` prevents the match.
        assert len(matches) == 0


# ═══════════════════════════════════════════════════════════════════════
# detect_todo_additions
# ═══════════════════════════════════════════════════════════════════════


class TestDetectTodoAdditions:
    """Detection of TODO / FIXME / HACK / XXX in added lines."""

    def test_detects_todo_and_fixme(self) -> None:
        matches = detect_todo_additions(PATCH_WITH_TODO)
        assert len(matches) == 3
        assert any("TODO" in m for m in matches)
        assert any("FIXME" in m for m in matches)

    def test_no_todo_in_clean_patch(self) -> None:
        assert detect_todo_additions(PYTHON_SIMPLE_PATCH) == []

    def test_multiple_formats(self) -> None:
        patch = """@@ -0,0 +1,4 @@
+# TODO: python style
+// TODO: js style
+<!-- TODO: html style -->
+/* TODO: css style */
"""
        matches = detect_todo_additions(patch)
        assert len(matches) == 4

    def test_hack_and_xxx_detected(self) -> None:
        patch = """@@ -0,0 +1,2 @@
+# HACK: this is a hack
+// XXX: fix later
"""
        matches = detect_todo_additions(patch)
        assert len(matches) == 2
        assert any("HACK" in m for m in matches)
        assert any("XXX" in m for m in matches)

    def test_empty_patch(self) -> None:
        assert detect_todo_additions("") == []


# ═══════════════════════════════════════════════════════════════════════
# detect_linter_disable_additions
# ═══════════════════════════════════════════════════════════════════════


class TestDetectLinterDisableAdditions:
    """Detection of linter-disabling comments in added lines."""

    def test_detects_various_linter_disables(self) -> None:
        matches = detect_linter_disable_additions(PATCH_WITH_LINTER_DISABLE)
        # The patch has two added lines::
        #   +# type: ignore          → matches ``#\\s*type:\\s*ignore``
        #   +    # ts-ignore          → no pattern for ``# ts-ignore``
        # Other linter disables appear on context (non-``+``) lines and are
        # correctly ignored.  Only ``# type: ignore`` is detected.
        assert len(matches) == 1
        assert "type: ignore" in matches[0]

    def test_no_linter_disable_in_clean_patch(self) -> None:
        assert detect_linter_disable_additions(PYTHON_SIMPLE_PATCH) == []

    def test_all_patterns(self) -> None:
        patch = """@@ -0,0 +1,5 @@
+// eslint-disable-next-line
+// @ts-ignore
+# type: ignore
+# noqa
+# pylint: disable=unused-argument
"""
        matches = detect_linter_disable_additions(patch)
        assert len(matches) == 5

    def test_empty_patch(self) -> None:
        assert detect_linter_disable_additions("") == []


# ═══════════════════════════════════════════════════════════════════════
# Combined detection — mixed patch
# ═══════════════════════════════════════════════════════════════════════


class TestCombinedDetection:
    """All detectors on a single mixed patch."""

    def test_mixed_patch_all_signals(self) -> None:
        debug = detect_debug_additions(PATCH_MIXED)
        todo = detect_todo_additions(PATCH_MIXED)
        linter = detect_linter_disable_additions(PATCH_MIXED)
        assert any("print" in m for m in debug)
        assert any("FIXME" in m for m in todo)
        assert any("pylint" in m for m in linter)


# ═══════════════════════════════════════════════════════════════════════
# redact_secrets
# ═══════════════════════════════════════════════════════════════════════


class TestRedactSecrets:
    """Secret/credential redaction in diff text."""

    def test_redacts_github_token(self) -> None:
        result = redact_secrets(PATCH_WITH_SECRETS)
        assert "ghp_" not in result
        assert "[REDACTED]" in result

    def test_redacts_mimo_api_key(self) -> None:
        result = redact_secrets(PATCH_WITH_SECRETS)
        assert "sk-" not in result
        assert "[REDACTED]" in result

    def test_redacts_password_assignments(self) -> None:
        result = redact_secrets(PATCH_WITH_SECRETS)
        assert "hunter2" not in result
        assert "[REDACTED]" in result

    def test_redacts_api_secret(self) -> None:
        result = redact_secrets(PATCH_WITH_SECRETS)
        assert "my-secret-value" not in result

    def test_clean_text_unchanged(self) -> None:
        clean = "def add(a, b): return a + b"
        assert redact_secrets(clean) == clean

    def test_empty_string(self) -> None:
        assert redact_secrets("") == ""

    def test_custom_replacement(self) -> None:
        result = redact_secrets(PATCH_WITH_SECRETS, replacement="<HIDDEN>")
        assert "<HIDDEN>" in result
        assert "[REDACTED]" not in result

    def test_redact_case_insensitive(self) -> None:
        patch = """@@ -1 +1 @@
-API_Key = "foo"
+Api_Secret = "bar"
"""
        result = redact_secrets(patch)
        assert '"foo"' not in result
        assert '"bar"' not in result
        assert "[REDACTED]" in result


# ═══════════════════════════════════════════════════════════════════════
# truncate_patch
# ═══════════════════════════════════════════════════════════════════════


class TestTruncatePatch:
    """Patch truncation for safe LLM payload sizing."""

    def test_small_patch_not_truncated(self) -> None:
        assert truncate_patch(PYTHON_SIMPLE_PATCH) == PYTHON_SIMPLE_PATCH

    def test_truncation_by_chars(self) -> None:
        long_patch = "\n".join(f"+ line {i}" for i in range(200))
        result = truncate_patch(long_patch, max_lines=10, max_chars=50)
        # With max_lines=10 and max_chars=50, the patch exceeds max_chars,
        # so it splits lines and takes first 10 + truncation notice.
        assert "truncated" in result
        lines = result.splitlines()
        assert len(lines) <= 12  # 10 + hunk header + notice

    def test_truncation_adds_notice(self) -> None:
        many_lines = "\n".join(f"+ line {i}" for i in range(100))
        # Both max_lines AND max_chars must be exceeded for truncation to happen.
        # 100 lines of ~9 chars each ≈ 900 chars.
        result = truncate_patch(many_lines, max_lines=10, max_chars=100)
        assert "truncated" in result
        lines = result.splitlines()
        # First 10 lines (0-9) + the truncation notice line
        assert len(lines) <= 12  # 10 + header + notice

    def test_empty_patch(self) -> None:
        assert truncate_patch("") == ""

    def test_exactly_at_limit(self) -> None:
        patch = "\n".join(f"+ line {i}" for i in range(10))
        result = truncate_patch(patch, max_lines=10, max_chars=99999)
        assert result == patch  # not truncated
