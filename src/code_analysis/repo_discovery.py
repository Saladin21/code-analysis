"""Repository discovery — find repos with user commits in the window."""

from __future__ import annotations

import logging
from datetime import datetime

from code_analysis.github_client import GitHubClient

logger = logging.getLogger(__name__)


def discover_repos(
    client: GitHubClient,
    scope: str,
    repo_arg: str | None,
    since: datetime,
    include_private: bool,
) -> list[dict]:
    """Return list of repo dicts to analyze.

    In ``all`` mode, discovers all accessible repositories that have
    at least one commit by the authenticated user since ``since``.
    In ``repo`` mode, returns the single requested repository.
    """
    if scope == "repo":
        if not repo_arg:
            raise ValueError("--scope repo requires --repo")
        repo = client.get_repo_by_name(repo_arg)
        return [repo] if repo else []

    # ── all mode ─────────────────────────────────────────────────
    user_login = client.get_authenticated_user()
    candidate_repos = client.get_user_repos(include_private=include_private)
    logger.info("Found %d candidate repositories", len(candidate_repos))

    valid_repos: list[dict] = []
    skipped = 0
    for r in candidate_repos:
        commits = client.get_commits_since(
            r["full_name"], since=since, author_login=user_login
        )
        if commits:
            r["_commit_count"] = len(commits)
            valid_repos.append(r)
        else:
            skipped += 1

    logger.info(
        "Discovered %d repos with user commits (%d skipped)",
        len(valid_repos),
        skipped,
    )
    return valid_repos
