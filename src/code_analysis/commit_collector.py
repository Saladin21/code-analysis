"""Commit collection — fetch detailed commit data for selected repos."""

from __future__ import annotations

import logging
import re
from datetime import datetime

from code_analysis.github_client import GitHubClient
from code_analysis.schemas import ChangedFile, CommitRecord

logger = logging.getLogger(__name__)

# Regex to detect co-authored-by trailers in commit messages
_CO_AUTHOR_RE = re.compile(r"^Co-authored-by:\s+", re.MULTILINE | re.IGNORECASE)

# Regex to detect merge commits by message pattern
_MERGE_RE = re.compile(r"^Merge\s", re.MULTILINE)


def collect_commits(
    client: GitHubClient,
    repos: list[dict],
    since: datetime,
    user_login: str,
) -> list[CommitRecord]:
    """Fetch and normalise commits for a list of repositories.

    Returns ``CommitRecord`` objects filtered to the authenticated user.
    """
    records: list[CommitRecord] = []

    for repo in repos:
        full_name = repo["full_name"]
        logger.info("Collecting commits for %s", full_name)

        # Get shalist with author filter
        raw_commits = client.get_commits_since(
            full_name, since=since, author_login=user_login
        )

        for raw in raw_commits:
            sha = raw["sha"]
            detail = client.get_commit_detail(full_name, sha)
            if not detail:
                continue

            record = _build_commit_record(full_name, detail, user_login)
            records.append(record)

    logger.info("Collected %d commit records total", len(records))
    return records


def _build_commit_record(
    repo_full_name: str,
    detail: dict,
    user_login: str,
) -> CommitRecord:
    """Build a CommitRecord from raw commit detail dict."""
    message = detail.get("message", "") or ""
    files = []
    for f in detail.get("files", []):
        files.append(
            ChangedFile(
                filename=f.get("filename", ""),
                status=f.get("status", "modified"),
                additions=f.get("additions", 0),
                deletions=f.get("deletions", 0),
                changes=f.get("changes", 0),
                patch=f.get("patch"),
            )
        )

    # Identity confidence
    author_login = detail.get("github_author_login")
    identity_conf = 1.0 if author_login and author_login == user_login else 0.6

    is_coauthored = bool(_CO_AUTHOR_RE.search(message))
    is_merge = bool(_MERGE_RE.search(message)) or len(detail.get("parents", [])) > 1

    return CommitRecord(
        repo_full_name=repo_full_name,
        sha=detail.get("sha", ""),
        parent_shas=detail.get("parents", []),
        message=message,
        author_name=detail.get("author_name"),
        author_email=detail.get("author_email"),
        github_author_login=author_login,
        committed_at=detail.get("committed_at", datetime.min),
        files=files,
        is_merge=is_merge,
        is_coauthored=is_coauthored,
        identity_confidence=identity_conf,
    )
