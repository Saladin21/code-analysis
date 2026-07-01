"""GitHub API client wrapper using PyGithub."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from github import Github, GithubException, RateLimitExceededException

logger = logging.getLogger(__name__)


class GitHubClient:
    """Thin wrapper around PyGithub with rate-limit awareness."""

    def __init__(self, token: str) -> None:
        self._token = token
        self._client = Github(token, per_page=100)

    @property
    def client(self) -> Github:
        return self._client

    def get_authenticated_user(self) -> str:
        """Return the authenticated user's login."""
        try:
            user = self._client.get_user()
            login = user.login
            logger.info("Authenticated as %s", login)
            return login
        except GithubException as exc:
            if exc.status == 401:
                raise SystemExit(
                    "GitHub authentication failed. Check token and repo permissions."
                ) from exc
            raise

    def get_user_repos(self, include_private: bool = True) -> list[dict]:
        """Return list of repo dicts accessible to the token."""
        repos = []
        try:
            user = self._client.get_user()
            for repo in user.get_repos(type="all", sort="updated"):
                if not include_private and repo.private:
                    continue
                repos.append(self._repo_to_dict(repo))
        except GithubException as exc:
            logger.warning("Error fetching user repos: %s", exc)
        return repos

    def get_repo_by_name(self, full_name: str) -> dict | None:
        """Fetch a single repo by 'owner/name'."""
        try:
            repo = self._client.get_repo(full_name)
            return self._repo_to_dict(repo)
        except GithubException as exc:
            if exc.status == 404:
                raise SystemExit(
                    f"Repository not found or token lacks access: {full_name}"
                ) from exc
            logger.warning("Error fetching repo %s: %s", full_name, exc)
            return None

    def get_commits_since(
        self,
        repo_full_name: str,
        since: datetime,
        author_login: str | None = None,
    ) -> list[dict]:
        """Fetch commits for a repo since a given datetime.

        Returns list of raw commit dicts with basic metadata.
        """
        commits = []
        try:
            repo = self._client.get_repo(repo_full_name)
            # PyGithub get_commits accepts since= as datetime
            raw_commits = repo.get_commits(since=since)
            for c in raw_commits:
                # Filter by author login
                if author_login and c.author and c.author.login != author_login:
                    continue
                commits.append(self._commit_to_dict(c))
            logger.debug(
                "Fetched %d commits for %s since %s", len(commits), repo_full_name, since
            )
        except RateLimitExceededException:
            reset = self._client.rate_limiting_reset
            raise SystemExit(
                f"GitHub rate limit reached. Retry after {reset}."
            ) from None
        except GithubException as exc:
            # Some repos might be empty or inaccessible
            logger.debug("Skipping %s (no commits or error): %s", repo_full_name, exc)
        return commits

    def get_commit_detail(self, repo_full_name: str, sha: str) -> dict | None:
        """Fetch full commit detail including file patches."""
        try:
            repo = self._client.get_repo(repo_full_name)
            commit = repo.get_commit(sha)
            return self._commit_to_dict(commit, include_patch=True)
        except GithubException as exc:
            logger.warning("Error fetching commit %s/%s: %s", repo_full_name, sha, exc)
            return None

    # ── helpers ──────────────────────────────────────────────────────

    @staticmethod
    def _repo_to_dict(repo) -> dict:
        return {
            "full_name": repo.full_name,
            "private": repo.private,
            "fork": repo.fork,
            "default_branch": repo.default_branch,
        }

    @staticmethod
    def _commit_to_dict(commit, include_patch: bool = False) -> dict:
        """Convert a PyGithub Commit to a plain dict."""
        files_data = []
        if include_patch and commit.files:
            for f in commit.files:
                files_data.append(
                    {
                        "filename": f.filename,
                        "status": f.status,
                        "additions": f.additions,
                        "deletions": f.deletions,
                        "changes": f.changes,
                        "patch": getattr(f, "patch", None),
                    }
                )
        elif commit.files:
            for f in commit.files:
                files_data.append(
                    {
                        "filename": f.filename,
                        "status": f.status,
                        "additions": f.additions,
                        "deletions": f.deletions,
                        "changes": f.changes,
                        "patch": None,
                    }
                )

        author = commit.author
        return {
            "sha": commit.sha,
            "parents": [p.sha for p in commit.parents],
            "message": commit.commit.message,
            "author_name": commit.commit.author.name,
            "author_email": commit.commit.author.email,
            "github_author_login": author.login if author else None,
            "committed_at": commit.commit.author.date,
            "files": files_data,
        }

    def check_rate_limit(self) -> tuple[int, int]:
        """Return (remaining, limit)."""
        return self._client.rate_limiting
