"""Diff parsing — extract signals from unified-diff patches."""

from __future__ import annotations

import logging
import re
from typing import Pattern

logger = logging.getLogger(__name__)

# ── Detection patterns ───────────────────────────────────────────────

_DEBUG_PATTERNS: list[Pattern] = [
    re.compile(r"^\+\s*print\s*\(", re.MULTILINE),
    re.compile(r"^\+\s*console\.log\s*\(", re.MULTILINE),
    re.compile(r"^\+\s*debugger;?", re.MULTILINE),
    re.compile(r"^\+\s*pdb\.set_trace", re.MULTILINE),
    re.compile(r"^\+\s*breakpoint\s*\(\s*\)", re.MULTILINE),
    re.compile(r"^\+\s*import pdb", re.MULTILINE),
    re.compile(r"^\+\s*logger\.debug\s*\(", re.MULTILINE),  # only if clearly leftover
]

_TODO_PATTERNS: list[Pattern] = [
    re.compile(r"^\+\s*#\s*(TODO|FIXME|HACK|XXX)", re.MULTILINE),
    re.compile(r"^\+\s*//\s*(TODO|FIXME|HACK|XXX)", re.MULTILINE),
    re.compile(r"^\+\s*<!--\s*(TODO|FIXME|HACK|XXX)", re.MULTILINE),
    re.compile(r"^\+\s*/\*\s*(TODO|FIXME|HACK|XXX)", re.MULTILINE),
]

_LINTER_DISABLE_PATTERNS: list[Pattern] = [
    re.compile(r"^\+\s*//\s*eslint-disable", re.MULTILINE),
    re.compile(r"^\+\s*//\s*@ts-ignore", re.MULTILINE),
    re.compile(r"^\+\s*#\s*type:\s*ignore", re.MULTILINE),
    re.compile(r"^\+\s*#\s*noqa", re.MULTILINE),
    re.compile(r"^\+\s*#\s*pylint:\s*disable", re.MULTILINE),
]

_SECRET_PATTERNS: list[Pattern] = [
    re.compile(r"(?i)(?:api[_-]?key|secret|token|password|passwd|credential)\s*[=:]\s*[\"'][^\"']+[\"']"),
    re.compile(r"(?i)ghp_[a-zA-Z0-9]{36,}"),
    re.compile(r"(?i)sk-[a-zA-Z0-9]{20,}"),
]


def count_lines(patch: str) -> tuple[int, int]:
    """Return (added_lines, deleted_lines) from a unified diff patch."""
    added = 0
    deleted = 0
    for line in patch.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            deleted += 1
    return added, deleted


def detect_debug_additions(patch: str) -> list[str]:
    """Return list of matched debug statement lines."""
    matches = []
    for pat in _DEBUG_PATTERNS:
        for m in pat.finditer(patch):
            matches.append(m.group(0).strip())
    return matches


def detect_todo_additions(patch: str) -> list[str]:
    """Return list of TODO/FIXME/HACK lines added."""
    matches = []
    for pat in _TODO_PATTERNS:
        for m in pat.finditer(patch):
            matches.append(m.group(0).strip())
    return matches


def detect_linter_disable_additions(patch: str) -> list[str]:
    """Return list of linter-disable lines added."""
    matches = []
    for pat in _LINTER_DISABLE_PATTERNS:
        for m in pat.finditer(patch):
            matches.append(m.group(0).strip())
    return matches


def redact_secrets(text: str, replacement: str = "[REDACTED]") -> str:
    """Replace known secret patterns with a placeholder."""
    result = text
    for pat in _SECRET_PATTERNS:
        result = pat.sub(replacement, result)
    return result


def truncate_patch(
    patch: str, max_lines: int = 60, max_chars: int = 8000
) -> str:
    """Truncate a patch to avoid oversized LLM payloads.

    Keeps first N lines and a note about truncation.
    """
    if len(patch) <= max_chars:
        return patch
    lines = patch.splitlines()
    if len(lines) <= max_lines:
        return patch
    truncated = lines[:max_lines]
    truncated.append(f"\n# … truncated {len(lines) - max_lines} lines")
    return "\n".join(truncated)
