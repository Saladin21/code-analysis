"""Configuration loader — env + CLI overrides."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings

REPO_ROOT = Path(__file__).resolve().parent.parent.parent


# Load .env file into the environment (does not override existing env vars)
load_dotenv()


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    github_token: str = Field(default="")
    mimo_api_key: str = Field(default="")
    mimo_base_url: str = Field(default="https://api.xiaomimimo.com/v1")
    mimo_model: str = Field(default="mimo-v2.5-pro")
    thinking_enabled: bool = True
    max_gap_minutes: int = 120
    first_commit_minutes: int = 120

    model_config = {"extra": "ignore"}

    def redacted_repr(self) -> str:
        """Return a safe representation without secrets."""
        d = self.model_dump()
        if d.get("github_token"):
            d["github_token"] = d["github_token"][:4] + "…" + d["github_token"][-4:]
        if d.get("mimo_api_key"):
            d["mimo_api_key"] = d["mimo_api_key"][:4] + "…" + d["mimo_api_key"][-4:]
        return str(d)


class CLIOptions(BaseModel):
    """Parsed and validated CLI arguments."""

    since_raw: str = "7d"
    scope: str = "all"
    repo: str | None = None
    output: Path = Path("code-analysis-report.md")
    dry_run: bool = False
    include_private: bool = True
    max_gap_minutes: int = 120
    first_commit_minutes: int = 120
    verbose: bool = False

    @property
    def since_datetime(self) -> datetime:
        """Parse --since into a timezone-aware datetime."""
        raw = self.since_raw
        if raw.endswith("d"):
            days = int(raw[:-1])
            return datetime.now(timezone.utc) - timedelta(days=days)
        if raw.endswith("h"):
            hours = int(raw[:-1])
            return datetime.now(timezone.utc) - timedelta(hours=hours)
        # Try ISO date
        try:
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except ValueError:
            raise ValueError(
                f"Invalid --since format: {raw!r}. Use e.g. 7d, 24h, or ISO date."
            )


def validate_settings(settings: Settings, cli: CLIOptions) -> None:
    """Raise on missing critical configuration."""
    if not settings.github_token:
        raise SystemExit("Error: Set GITHUB_TOKEN in environment or .env file.")
    if not cli.dry_run and not settings.mimo_api_key:
        raise SystemExit(
            "Error: Set MIMO_API_KEY in environment or .env file, or use --dry-run."
        )
    if cli.scope == "repo" and not cli.repo:
        raise SystemExit("Error: --scope repo requires --repo owner/name.")
