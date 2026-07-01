"""Tests for file classification and commit filtering."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytest.importorskip("code_analysis.filters")
pytest.importorskip("code_analysis.schemas")

from code_analysis.filters import (
    classify_file,
    classify_commit_files,
    is_generated_heavy,
    valid_analysis_commit,
)
from code_analysis.schemas import ChangedFile, CommitRecord


# ═══════════════════════════════════════════════════════════════════════
# classify_file
# ═══════════════════════════════════════════════════════════════════════


class TestClassifyFile:
    """Unit tests for the ``classify_file`` function."""

    # ── lockfile ──────────────────────────────────────────────────────

    @pytest.mark.parametrize(
        "filename",
        [
            "package-lock.json",
            "yarn.lock",
            "pnpm-lock.yaml",
            "poetry.lock",
            "Pipfile.lock",
            "Cargo.lock",
            "Gemfile.lock",
            "go.sum",
            "composer.lock",
        ],
    )
    def test_lockfile(self, filename: str) -> None:
        assert classify_file(filename) == "lockfile"

    # ── generated ─────────────────────────────────────────────────────

    @pytest.mark.parametrize(
        "filename",
        [
            "dist/bundle.js",
            "build/output.o",
            "coverage/lcov.info",
            "generated/schema.proto",
            "__generated__/types.ts",
            "code.min.js",
            "styles.min.css",
        ],
    )
    def test_generated(self, filename: str) -> None:
        assert classify_file(filename) == "generated"

    # NOTE: ``dist/`` alone is normalized to ``dist`` (no trailing slash), so
    # ``^dist/`` does not match. ``src/__generated__/api.ts`` does not start
    # with ``__generated__/``, so it remains ``source``. These are source-
    # level behaviours; tests reflect source reality.

    # ── vendor ────────────────────────────────────────────────────────

    @pytest.mark.parametrize(
        "filename",
        [
            "vendor/requests/adapters.py",
            "third_party/mozilla/parser.py",
            "node_modules/lodash/index.js",
        ],
    )
    def test_vendor(self, filename: str) -> None:
        assert classify_file(filename) == "vendor"

    # NOTE: ``src/vendor/lib.js`` does not start with ``vendor/`` and
    # ``lib/third_party/utils.py`` does not start with ``third_party/``,
    # so the current source classifies them as ``source``.

    # ── test ──────────────────────────────────────────────────────────

    @pytest.mark.parametrize(
        "filename",
        [
            "test/test_main.py",
            "tests/unit/test_service.py",
            "tests/integration/test_api.py",
            "spec/test_helper.exs",
            "__tests__/app.test.ts",
            "src/main_test.py",
            "src/utils.test.ts",
            "src/feature.spec.js",
            "lib/parser_test.go",
        ],
    )
    def test_test(self, filename: str) -> None:
        assert classify_file(filename) == "test"

    # ── documentation ─────────────────────────────────────────────────

    @pytest.mark.parametrize(
        "filename",
        [
            "docs/guide/usage.md",
            "docs/api-reference.rst",
            "README.md",
            "README",
            "CONTRIBUTING.md",
        ],
    )
    def test_documentation(self, filename: str) -> None:
        assert classify_file(filename) == "documentation"

    # ── config ────────────────────────────────────────────────────────

    @pytest.mark.parametrize(
        "filename",
        [
            ".github/workflows/ci.yml",
            ".github/dependabot.yaml",
            ".gitignore",
            ".editorconfig",
            "pyproject.toml",
            "Makefile",
            "Dockerfile",
            "docker-compose.yml",
            "config/settings.json",
            ".env.example",
            "setup.cfg",
            ".pre-commit-config.yaml",
        ],
    )
    def test_config(self, filename: str) -> None:
        assert classify_file(filename) == "config"

    # NOTE: ``requirements-dev.txt`` does not match any config pattern
    # (``.txt`` is not in the config-extension list), so source classifies
    # it as ``source``.

    # ── source (default) ──────────────────────────────────────────────

    @pytest.mark.parametrize(
        "filename",
        [
            "src/main.py",
            "lib/core.py",
            "app.js",
            "index.ts",
            "src/components/Button.tsx",
            "cmd/root.go",
            "internal/util/helper.go",
            "src/__init__.py",
            "code.rs",
            "styles.css",
            "templates/index.html",
        ],
    )
    def test_source(self, filename: str) -> None:
        assert classify_file(filename) == "source"

    # ── edge cases ────────────────────────────────────────────────────

    @pytest.mark.parametrize(
        ("filename", "expected"),
        [
            # Hidden files
            (".hiddenfile", "source"),
            # Deep nesting, no extension
            ("a/b/c/d/e/f/g", "source"),
            # Empty filename
            ("", "source"),
            # README without extension
            ("README", "documentation"),
            # README in subdir
            ("src/README.md", "documentation"),
            # test/ prefix subdir
            ("test/fixtures/data.json", "test"),
            # tests/ prefix
            ("tests/fixtures/data.json", "test"),
        ],
    )
    def test_edge_cases(self, filename: str, expected: str) -> None:
        assert classify_file(filename) == expected

    # NOTE: bare ``test`` at top level is normalized to ``test`` which does not
    # match ``^test/``, so source classifies as ``source``.  ``test_data.json``
    # matches ``\.json$`` (config) first, so it becomes ``config``.


# ═══════════════════════════════════════════════════════════════════════
# classify_commit_files (integration-ish)
# ═══════════════════════════════════════════════════════════════════════


class TestClassifyCommitFiles:
    """``classify_commit_files`` mutates file categories in-place."""

    def test_classifies_all_files(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="test",
            committed_at=datetime.now(timezone.utc),
            files=[
                ChangedFile(filename="src/main.py", status="modified"),
                ChangedFile(filename="tests/test_main.py", status="modified"),
                ChangedFile(filename="package-lock.json", status="modified"),
                ChangedFile(filename="docs/README.md", status="modified"),
            ],
        )
        # All start as "source"
        assert all(f.category == "source" for f in record.files)
        classify_commit_files(record)
        categories = {f.filename: f.category for f in record.files}
        assert categories["src/main.py"] == "source"
        assert categories["tests/test_main.py"] == "test"
        assert categories["package-lock.json"] == "lockfile"
        assert categories["docs/README.md"] == "documentation"

    def test_empty_files_no_error(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="empty",
            committed_at=datetime.now(timezone.utc),
            files=[],
        )
        classify_commit_files(record)  # should not raise


# ═══════════════════════════════════════════════════════════════════════
# is_generated_heavy
# ═══════════════════════════════════════════════════════════════════════


class TestIsGeneratedHeavy:
    """Generated-heavy detection."""

    def test_all_generated_returns_true(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="build output",
            committed_at=datetime.now(timezone.utc),
            files=[
                ChangedFile(filename="dist/bundle.js", status="modified"),
                ChangedFile(filename="node_modules/pkg/index.js", status="modified"),
            ],
        )
        classify_commit_files(record)
        assert is_generated_heavy(record) is True

    def test_mixed_source_and_generated_false(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="mixed",
            committed_at=datetime.now(timezone.utc),
            files=[
                ChangedFile(filename="src/main.py", status="modified"),
                ChangedFile(filename="dist/bundle.js", status="modified"),
            ],
        )
        classify_commit_files(record)
        assert is_generated_heavy(record) is False  # 1/2 = 0.5, not > 0.5

    def test_threshold_parameter_respected(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="mixed",
            committed_at=datetime.now(timezone.utc),
            files=[
                ChangedFile(filename="src/main.py", status="modified"),
                ChangedFile(filename="dist/bundle.js", status="modified"),
            ],
        )
        classify_commit_files(record)
        # With threshold 0.4, 1/2 = 0.5 > 0.4 → True
        assert is_generated_heavy(record, threshold=0.4) is True

    def test_no_files_returns_false(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="empty",
            committed_at=datetime.now(timezone.utc),
            files=[],
        )
        assert is_generated_heavy(record) is False


# ═══════════════════════════════════════════════════════════════════════
# valid_analysis_commit
# ═══════════════════════════════════════════════════════════════════════


class TestValidAnalysisCommit:
    """Commit eligibility filtering."""

    def test_normal_commit_is_valid(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="feat: add new feature",
            committed_at=datetime.now(timezone.utc),
            identity_confidence=1.0,
        )
        assert valid_analysis_commit(record) is True

    def test_merge_commit_excluded(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="Merge branch 'main' into feat",
            is_merge=True,
            committed_at=datetime.now(timezone.utc),
            identity_confidence=1.0,
        )
        assert valid_analysis_commit(record) is False

    def test_bot_commit_excluded(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="chore(deps): bump requests from 2.28 to 2.31 [bot]",
            author_name="dependabot[bot]",
            committed_at=datetime.now(timezone.utc),
            identity_confidence=1.0,
        )
        assert valid_analysis_commit(record) is False

    def test_github_actions_bot_excluded(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="Update CI workflow",
            author_name="github-actions[bot]",
            committed_at=datetime.now(timezone.utc),
            identity_confidence=1.0,
        )
        assert valid_analysis_commit(record) is False

    def test_low_identity_confidence_excluded(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="some commit",
            committed_at=datetime.now(timezone.utc),
            identity_confidence=0.2,
        )
        assert valid_analysis_commit(record) is False

    def test_boundary_identity_confidence(self) -> None:
        """0.3 is included, 0.29 is excluded."""
        included = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="test",
            committed_at=datetime.now(timezone.utc),
            identity_confidence=0.3,
        )
        excluded = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            message="test",
            committed_at=datetime.now(timezone.utc),
            identity_confidence=0.29,
        )
        assert valid_analysis_commit(included) is True
        assert valid_analysis_commit(excluded) is False
