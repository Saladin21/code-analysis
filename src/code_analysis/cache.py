"""Simple local file cache for LLM responses.

Cache key is SHA-256 of (repo + commit_sha + normalised_diff + prompt_version).
Cache entries include timestamp and model name for basic staleness checks.
"""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

CACHE_VERSION = "v1"


def _cache_dir() -> Path:
    """Return the cache directory, creating it if needed."""
    path = Path.home() / ".cache" / "code-analysis" / "llm-responses"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _cache_key(
    repo_full_name: str, commit_sha: str, diff_text: str, prompt_version: str
) -> str:
    """Produce a hex digest key."""
    raw = f"{repo_full_name}|{commit_sha}|{diff_text}|{prompt_version}|{CACHE_VERSION}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def store(
    repo_full_name: str,
    commit_sha: str,
    diff_text: str,
    prompt_version: str,
    response_data: dict,
    model: str,
) -> None:
    """Write a cached LLM response to disk."""
    key = _cache_key(repo_full_name, commit_sha, diff_text, prompt_version)
    payload = {
        "key": key,
        "repo": repo_full_name,
        "commit_sha": commit_sha,
        "prompt_version": prompt_version,
        "cache_version": CACHE_VERSION,
        "model": model,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "response": response_data,
    }
    path = _cache_dir() / f"{key}.json"
    try:
        path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        logger.debug("Cached LLM response for %s @ %s", repo_full_name, commit_sha)
    except OSError as exc:
        logger.warning("Failed to write cache for %s: %s", commit_sha, exc)


def load(
    repo_full_name: str,
    commit_sha: str,
    diff_text: str,
    prompt_version: str,
) -> dict | None:
    """Read a cached LLM response, or None on miss."""
    key = _cache_key(repo_full_name, commit_sha, diff_text, prompt_version)
    path = _cache_dir() / f"{key}.json"
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        logger.debug("Cache HIT for %s @ %s", repo_full_name, commit_sha)
        return payload.get("response")
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Cache read error for %s: %s", commit_sha, exc)
        return None
