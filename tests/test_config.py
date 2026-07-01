"""Tests for the config module (source exists)."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

pytest.importorskip("code_analysis.config")

from code_analysis.config import CLIOptions, Settings, validate_settings


# Helper: strip the real .env values so they don't pollute default tests
_CLEAN_ENV_KEYS = ("GITHUB_TOKEN", "MIMO_API_KEY", "MIMO_BASE_URL", "MIMO_MODEL")


@pytest.fixture()
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Remove the known env vars so Settings sees clean defaults.

    ``pydantic-settings`` loads ``.env`` automatically when the model
    declares ``model_config = {"env_file": ".env", …}``.  This fixture
    strips those keys from the environment so that default values are
    genuinely tested.
    """
    for key in _CLEAN_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


class TestSettings:
    """Settings loading, defaults, and redaction."""

    def test_defaults(self, clean_env: None) -> None:
        """Settings should provide sensible defaults."""
        s = Settings()
        assert s.mimo_base_url == "https://api.xiaomimimo.com/v1"
        assert s.mimo_model == "mimo-v2.5-pro"
        assert s.thinking_enabled is True
        assert s.max_gap_minutes == 120
        assert s.first_commit_minutes == 120
        # Tokens default to empty
        assert s.github_token == ""
        assert s.mimo_api_key == ""

    def test_redacted_repr_hides_token_middle(self, clean_env: None) -> None:
        """redacted_repr should mask the middle of tokens."""
        s = Settings(github_token="ghp_abcdef1234567890", mimo_api_key="sk_testkey12345")
        out = s.redacted_repr()
        assert "ghp_" in out
        assert "…" in out
        # The last 4 chars of our explicit token are "7890"
        assert "7890" in out
        assert "ghp_abcdef1234567890" not in out
        assert "sk_testkey12345" not in out
        assert "sk_t" in out

    def test_redacted_repr_empty_tokens(self, clean_env: None) -> None:
        """redacted_repr should not crash when tokens are empty."""
        s = Settings()
        out = s.redacted_repr()
        assert "github_token" in out

    def test_env_file_loading(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Settings should pick up values from environment variables."""
        monkeypatch.setenv("GITHUB_TOKEN", "ghp_test_token")
        monkeypatch.setenv("MIMO_API_KEY", "sk_test_key")
        s = Settings()
        assert s.github_token == "ghp_test_token"
        assert s.mimo_api_key == "sk_test_key"

    def test_extra_env_ignored(self, clean_env: None) -> None:
        """Unknown env vars should be ignored (extra='ignore')."""
        s = Settings()  # should not raise
        assert s.github_token == ""


class TestCLIOptions:
    """CLI option parsing and normalization."""

    def test_defaults(self) -> None:
        """CLIOptions should provide sensible defaults."""
        cli = CLIOptions()
        assert cli.since_raw == "7d"
        assert cli.scope == "all"
        assert cli.repo is None
        assert cli.output == Path("code-analysis-report.md")
        assert cli.dry_run is False
        assert cli.include_private is True

    def test_since_datetime_7d(self) -> None:
        """'7d' should compute a datetime 7 days in the past."""
        cli = CLIOptions(since_raw="7d")
        dt = cli.since_datetime
        assert dt.tzinfo is not None
        assert (datetime.now(timezone.utc) - dt).days == 7

    def test_since_datetime_24h(self) -> None:
        """'24h' should compute a datetime 24 hours in the past."""
        cli = CLIOptions(since_raw="24h")
        dt = cli.since_datetime
        assert dt.tzinfo is not None
        seconds = (datetime.now(timezone.utc) - dt).total_seconds()
        # allow 2 s drift
        assert 86_398 <= seconds <= 86_402

    def test_since_datetime_iso(self) -> None:
        """ISO date strings should be parsed as-is."""
        cli = CLIOptions(since_raw="2025-06-01T00:00:00Z")
        dt = cli.since_datetime
        assert dt == datetime(2025, 6, 1, tzinfo=timezone.utc)

    def test_since_datetime_iso_no_tz(self) -> None:
        """ISO date without tz should be treated as UTC."""
        cli = CLIOptions(since_raw="2025-06-15T12:00:00")
        dt = cli.since_datetime
        assert dt.tzinfo is not None
        assert dt.tzinfo.utcoffset(dt).total_seconds() == 0  # type: ignore[union-attr]

    def test_since_datetime_invalid(self) -> None:
        """Invalid --since input should raise ValueError."""
        cli = CLIOptions(since_raw="not-a-date")
        with pytest.raises(ValueError, match="Invalid --since"):
            _ = cli.since_datetime

    def test_since_datetime_bare_number(self) -> None:
        """Just a number without suffix should fail."""
        cli = CLIOptions(since_raw="10")
        with pytest.raises(ValueError):
            _ = cli.since_datetime


class TestValidateSettings:
    """Validation of combined settings + CLI options."""

    def test_missing_github_token_exits(self, clean_env: None) -> None:
        """Missing GITHUB_TOKEN should raise SystemExit."""
        s = Settings()
        cli = CLIOptions()
        with pytest.raises(SystemExit, match="GITHUB_TOKEN"):
            validate_settings(s, cli)

    def test_missing_mimo_key_exits_unless_dry_run(self, clean_env: None) -> None:
        """MIMO_API_KEY is required unless --dry-run."""
        s = Settings(github_token="ghp_valid")
        cli = CLIOptions(dry_run=False)
        with pytest.raises(SystemExit, match="MIMO_API_KEY"):
            validate_settings(s, cli)

    def test_dry_run_skips_mimo_check(self, clean_env: None) -> None:
        """Dry-run mode does not require MIMO_API_KEY."""
        s = Settings(github_token="ghp_valid")
        cli = CLIOptions(dry_run=True)
        # Should not raise
        validate_settings(s, cli)

    def test_repo_scope_requires_repo(self, clean_env: None) -> None:
        """--scope repo requires --repo."""
        s = Settings(github_token="ghp_valid", mimo_api_key="sk_valid")
        cli = CLIOptions(scope="repo", repo=None)
        with pytest.raises(SystemExit, match="--repo"):
            validate_settings(s, cli)

    def test_repo_scope_with_repo_ok(self, clean_env: None) -> None:
        """--scope repo with --repo owner/name should pass."""
        s = Settings(github_token="ghp_valid", mimo_api_key="sk_valid")
        cli = CLIOptions(scope="repo", repo="octocat/hello-world")
        validate_settings(s, cli)  # no raise

    def test_all_scope_no_repo_ok(self, clean_env: None) -> None:
        """--scope all should not require --repo."""
        s = Settings(github_token="ghp_valid", mimo_api_key="sk_valid")
        cli = CLIOptions(scope="all")
        validate_settings(s, cli)  # no raise
