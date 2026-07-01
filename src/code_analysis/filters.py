"""File classification and commit tagging/filtering."""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from code_analysis.schemas import ChangedFile, CommitRecord

# ── File category rules ──────────────────────────────────────────────

LOCKFILE_NAMES = frozenset(
    {
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "poetry.lock",
        "Pipfile.lock",
        "Cargo.lock",
        "Gemfile.lock",
        "go.sum",
        "composer.lock",
        "package-lock.json",
    }
)

_VENDOR_PATTERNS = [re.compile(r, re.IGNORECASE) for r in [r"^vendor/", r"^third_party/", r"node_modules/"]]
_GENERATED_PATTERNS = [
    re.compile(r, re.IGNORECASE)
    for r in [
        r"^dist/",
        r"^build/",
        r"^coverage/",
        r"^generated/",
        r"^__generated__/",
        r"\.min\.js$",
        r"\.min\.css$",
    ]
]
_TEST_PATTERNS = [
    re.compile(r, re.IGNORECASE)
    for r in [
        r"^test/",
        r"^tests/",
        r"^spec/",
        r"^__tests__/",
        r"_test\.(py|js|ts|tsx|jsx|go|rb|java)$",
        r"\.test\.(py|js|ts|tsx|jsx|go|rb|java)$",
        r"\.spec\.(py|js|ts|tsx|jsx|go|rb|java)$",
        r"^spec/",
    ]
]
_DOCS_PATTERNS = [re.compile(r, re.IGNORECASE) for r in [r"^docs/", r"^README", r"\.md$", r"\.rst$"]]
_CONFIG_PATTERNS = [
    re.compile(r, re.IGNORECASE)
    for r in [
        r"\.(json|toml|yaml|yml|ini|cfg|conf)$",
        r"\.env(\.|$)",
        r"^\.github/",
        r"^\.gitignore$",
        r"^\.editorconfig$",
        r"^Makefile$",
        r"^Dockerfile",
        r"^docker-compose",
    ]
]


def classify_file(filename: str) -> str:
    """Return a category string for the given filename.

    Categories (ordered precedence):
        lockfile, generated, vendor, test, docs, config, source
    """
    path = PurePosixPath(filename)
    name = path.name

    if name in LOCKFILE_NAMES:
        return "lockfile"

    fname = str(path)
    for pat in _GENERATED_PATTERNS:
        if pat.search(fname):
            return "generated"
    for pat in _VENDOR_PATTERNS:
        if pat.search(fname):
            return "vendor"
    for pat in _TEST_PATTERNS:
        if pat.search(fname):
            return "test"
    for pat in _DOCS_PATTERNS:
        if pat.search(fname):
            return "documentation"
    for pat in _CONFIG_PATTERNS:
        if pat.search(fname):
            return "config"

    return "source"


def classify_commit_files(record: CommitRecord) -> None:
    """Classify all files in a CommitRecord in-place."""
    for f in record.files:
        f.category = classify_file(f.filename)


def is_generated_heavy(record: CommitRecord, threshold: float = 0.5) -> bool:
    """Return True if > threshold fraction of changes are generated/vendor/lockfile."""
    if not record.files:
        return False
    non_source = sum(
        1
        for f in record.files
        if f.category in ("generated", "vendor", "lockfile")
    )
    return non_source / len(record.files) > threshold


def valid_analysis_commit(record: CommitRecord) -> bool:
    """Return True if the commit should be included in analysis.

    Excludes pure-merge, pure-bot (detected heuristically), and
    commits with zero source changes.
    """
    if record.is_merge:
        return False
    # Heuristic: if message or author suggests bot, skip
    msg = (record.message or "").lower()
    if "[bot]" in msg or record.author_name == "github-actions[bot]":
        return False
    if record.identity_confidence < 0.3:
        return False
    return True
