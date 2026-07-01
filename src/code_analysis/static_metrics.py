"""Static analysis metrics using lizard and heuristic rules."""

from __future__ import annotations

import logging
import subprocess
import tempfile
from pathlib import Path

from code_analysis.diff_parser import (
    detect_debug_additions,
    detect_linter_disable_additions,
    detect_todo_additions,
)
from code_analysis.filters import classify_file
from code_analysis.schemas import CommitMetrics, CommitRecord, LizardMetrics

logger = logging.getLogger(__name__)


def compute_commit_metrics(record: CommitRecord) -> CommitMetrics:
    """Compute heuristic / static metrics for a single commit.

    Does not require a local checkout.  Works from the patch diffs.
    """
    metrics = CommitMetrics(commit_sha=record.sha)
    metrics.total_additions = record.total_additions
    metrics.total_deletions = record.total_deletions
    metrics.files_changed = len(record.files)

    for f in record.files:
        cat = classify_file(f.filename)
        patch = f.patch or ""

        if cat == "source":
            metrics.source_additions += f.additions
            metrics.source_deletions += f.deletions
            metrics.debug_additions.extend(detect_debug_additions(patch))
            metrics.todo_additions.extend(detect_todo_additions(patch))
            metrics.linter_disable_additions.extend(detect_linter_disable_additions(patch))
        elif cat == "test":
            metrics.test_additions += f.additions
            metrics.test_deletions += f.deletions
        elif cat in ("config",):
            metrics.config_changes += 1
        elif cat == "documentation":
            metrics.docs_changes += 1
        elif cat in ("generated", "vendor", "lockfile"):
            metrics.generated_changes += 1

    # Test co-change: any source file changed AND any test file changed
    has_source = any(classify_file(f.filename) == "source" for f in record.files)
    has_test = any(classify_file(f.filename) == "test" for f in record.files)
    metrics.has_test_cochange = has_source and has_test

    # Lizard metrics (best-effort, requires local checkout; skipped if not available)
    # In v1 we attempt a quick lizard run only if there's a local clone available.
    # For now return None — caller can attempt via run_lizard_on_files() separately.

    return metrics


def run_lizard_on_files(file_paths: list[Path]) -> LizardMetrics | None:
    """Run lizard on a list of file paths and parse the JSON output.

    Returns None if lizard is not installed or fails.
    """
    if not file_paths:
        return None
    try:
        result = subprocess.run(
            ["lizard", "--languages", "python,javascript,typescript,go,java,cpp",
             "-o", "json"] + [str(p) for p in file_paths],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            logger.debug("lizard exit code %d: %s", result.returncode, result.stderr[:200])
            return None
        return _parse_lizard_json(result.stdout)
    except FileNotFoundError:
        logger.debug("lizard not installed — skipping complexity metrics")
        return None
    except subprocess.TimeoutExpired:
        logger.debug("lizard timed out — skipping")
        return None
    except Exception as exc:
        logger.debug("lizard error: %s", exc)
        return None


def _parse_lizard_json(raw: str) -> LizardMetrics | None:
    """Parse lizard JSON output into LizardMetrics."""
    import json

    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, ValueError):
        return None

    # lizard wraps output in a dict with key "lizard" or top-level array
    if isinstance(data, dict):
        entries = data.get("lizard", [])
    elif isinstance(data, list):
        entries = data
    else:
        return None

    if not entries:
        return None

    complexities = [e.get("cyclomatic_complexity", 0) for e in entries if isinstance(e, dict)]
    nlocs = [e.get("nloc", 0) for e in entries if isinstance(e, dict)]
    params_list = [e.get("parameter_count", 0) for e in entries if isinstance(e, dict)]
    warnings = [e.get("warning", "") for e in entries if isinstance(e, dict) and e.get("warning")]

    if not complexities:
        return None

    return LizardMetrics(
        avg_complexity=sum(complexities) / len(complexities),
        max_complexity=max(complexities),
        func_count=len(complexities),
        avg_nloc=sum(nlocs) / len(nlocs) if nlocs else None,
        avg_parameters=sum(params_list) / len(params_list) if params_list else None,
        warnings=warnings,
    )
