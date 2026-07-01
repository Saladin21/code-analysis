"""CLI entry point for the code-analysis tool."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.logging import RichHandler

from code_analysis.aggregator import aggregate
from code_analysis.cache import _cache_dir
from code_analysis.commit_collector import collect_commits
from code_analysis.config import CLIOptions, Settings, validate_settings
from code_analysis.filters import classify_commit_files, valid_analysis_commit
from code_analysis.github_client import GitHubClient
from code_analysis.llm_client import LLMClient
from code_analysis.repo_discovery import discover_repos
from code_analysis.report_writer import write_report
from code_analysis.schemas import CommitAnalysis, CommitMetrics
from code_analysis.static_metrics import compute_commit_metrics
from code_analysis.time_estimator import estimate_time

app = typer.Typer(
    name="code-analysis",
    help="GitHub Weekly Code Self-Improvement Analyzer",
    no_args_is_help=True,
)

console = Console()
logger = logging.getLogger(__name__)


def _setup_logging(verbose: bool) -> None:
    """Configure logging with Rich handler."""
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[RichHandler(rich_tracebacks=True, show_path=verbose)],
    )
    # Keep noisy libs quiet
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("github").setLevel(logging.WARNING)
    logging.getLogger("langchain").setLevel(logging.WARNING)
    logging.getLogger("urllib3").setLevel(logging.WARNING)


@app.command()
def analyze(
    since: str = typer.Option(
        "7d", "--since", help='Analysis window (e.g. "7d", "24h", or ISO date).'
    ),
    scope: str = typer.Option(
        "all", "--scope", help='Scope: "all" or "repo".'
    ),
    repo: Optional[str] = typer.Option(
        None, "--repo", help='Repository when --scope repo (format: owner/name).'
    ),
    output: Path = typer.Option(
        Path("code-analysis-report.md"),
        "--output",
        help="Output report path.",
        writable=True,
    ),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Show what would be sent without calling MiMo."
    ),
    include_private: bool = typer.Option(
        True, "--include-private/--no-include-private",
        help="Include private repositories accessible to token.",
    ),
    max_gap_minutes: int = typer.Option(
        120, "--max-gap-minutes", help="Session grouping threshold in minutes."
    ),
    first_commit_minutes: int = typer.Option(
        120, "--first-commit-minutes",
        help="Initial work allowance per session in minutes.",
    ),
    verbose: bool = typer.Option(
        False, "--verbose", help="Enable detailed logs (no secrets)."
    ),
) -> None:
    """Analyze GitHub contributions and generate a self-improvement report."""
    _setup_logging(verbose)

    cli = CLIOptions(
        since_raw=since,
        scope=scope,
        repo=repo,
        output=output,
        dry_run=dry_run,
        include_private=include_private,
        max_gap_minutes=max_gap_minutes,
        first_commit_minutes=first_commit_minutes,
        verbose=verbose,
    )

    # Load settings from env/.env
    console.print("[bold]Loading configuration…[/bold]")
    settings = Settings()  # type: ignore[call-arg]

    # Validate
    try:
        validate_settings(settings, cli)
    except SystemExit as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    if verbose:
        console.print(f"[dim]Settings: {settings.redacted_repr()}[/dim]")

    since_dt = cli.since_datetime
    console.print(f"Analysis window: {since_dt.strftime('%Y-%m-%d %H:%M UTC')} → now")

    # ── GitHub auth & repo discovery ────────────────────────────────
    console.print("[bold]Connecting to GitHub…[/bold]")
    gh_client = GitHubClient(token=settings.github_token)

    try:
        username = gh_client.get_authenticated_user()
    except SystemExit as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(code=1) from exc

    console.print(f"Authenticated as [green]{username}[/green]")

    console.print("[bold]Discovering repositories…[/bold]")
    repos = discover_repos(
        client=gh_client,
        scope=cli.scope,
        repo_arg=cli.repo,
        since=since_dt,
        include_private=cli.include_private,
    )

    if not repos:
        console.print("[yellow]No repositories found with matching commits.[/yellow]")
        raise typer.Exit(code=0)

    console.print(f"Found [green]{len(repos)}[/green] repo(s) with commits")

    # ── Commit collection ───────────────────────────────────────────
    console.print("[bold]Collecting commits…[/bold]")
    commits = collect_commits(
        client=gh_client,
        repos=repos,
        since=since_dt,
        user_login=username,
    )

    if not commits:
        console.print("[yellow]No matching commits found for this user and time window.[/yellow]")
        raise typer.Exit(code=0)

    # Filter
    for c in commits:
        classify_commit_files(c)

    valid_commits = [c for c in commits if valid_analysis_commit(c)]

    console.print(
        f"Collected [green]{len(valid_commits)}[/green] valid commits "
        f"(filtered {len(commits) - len(valid_commits)} merge/bot/low-confidence)"
    )

    if not valid_commits:
        console.print("[yellow]No valid commits after filtering.[/yellow]")
        raise typer.Exit(code=0)

    # ── Static metrics ──────────────────────────────────────────────
    console.print("[bold]Computing static metrics…[/bold]")
    all_metrics: list[CommitMetrics] = []
    for c in valid_commits:
        metrics = compute_commit_metrics(c)
        all_metrics.append(metrics)

    # Report debug/todo/linter stats
    total_debug = sum(len(m.debug_additions) for m in all_metrics)
    total_todo = sum(len(m.todo_additions) for m in all_metrics)
    total_linter = sum(len(m.linter_disable_additions) for m in all_metrics)
    if total_debug or total_todo or total_linter:
        console.print(
            f"[dim]  Debug adds: {total_debug}, TODO/FIXME adds: {total_todo}, "
            f"Linter-disable adds: {total_linter}[/dim]"
        )

    # ── Time estimation ─────────────────────────────────────────────
    console.print("[bold]Estimating engineering time…[/bold]")
    time_est = estimate_time(
        valid_commits,
        max_gap_minutes=cli.max_gap_minutes,
        first_commit_minutes=cli.first_commit_minutes,
    )
    console.print(
        f"  Estimated: [green]{time_est.total_hours}h[/green] "
        f"(confidence: {time_est.confidence_label})"
    )

    # ── Dry run ─────────────────────────────────────────────────────
    if dry_run:
        console.print("\n[bold]── DRY RUN ──[/bold]\n")
        console.print("Repos and commits that would be analyzed:")
        for c in valid_commits:
            msg_first_line = (c.message or "").split("\n")[0][:60]
            source_files = [f for f in c.files if f.category == "source"]
            console.print(
                f"  • [{c.repo_full_name}] {c.sha[:8]} {msg_first_line} "
                f"({len(source_files)} source files)"
            )
        console.print(
            f"\n[bold]Total:[/bold] {len(valid_commits)} commits, "
            f"{sum(len(c.files) for c in valid_commits)} files"
        )
        console.print(
            "[yellow]MiMo was NOT called. Run without --dry-run to generate the report.[/yellow]"
        )
        raise typer.Exit(code=0)

    # ── LLM Analysis ────────────────────────────────────────────────
    console.print("[bold]Analyzing commits with MiMo…[/bold]")
    llm_client = LLMClient(settings)

    analyses: list[CommitAnalysis] = []
    for i, c in enumerate(valid_commits):
        console.print(f"  [{i+1}/{len(valid_commits)}] {c.sha[:8]} — {c.repo_full_name}")

        # Prepare file summaries
        file_summaries = [
            {
                "filename": f.filename,
                "status": f.status,
                "additions": f.additions,
                "deletions": f.deletions,
                "category": f.category,
            }
            for f in c.files
        ]

        # Prepare diff excerpts (source files only, redacted)
        diff_excerpts = [
            f.patch
            for f in c.files
            if f.category == "source" and f.patch
        ]

        # Static metrics for this commit
        metrics_dict = None
        for m in all_metrics:
            if m.commit_sha == c.sha:
                metrics_dict = m.model_dump(exclude_none=True)
                break

        try:
            result = llm_client.analyze_commit(
                repo_full_name=c.repo_full_name,
                commit_sha=c.sha,
                message=c.message,
                author_name=c.author_name,
                committed_at=c.committed_at.isoformat(),
                file_summaries=file_summaries,
                diff_excerpts=diff_excerpts,
                static_metrics=metrics_dict,
            )
        except Exception as exc:
            logger.warning("LLM analysis failed for %s: %s", c.sha, exc)
            result = CommitAnalysis(
                summary="LLM analysis unavailable.",
                confidence="low",
            )

        analyses.append(result)

    # ── Aggregation ─────────────────────────────────────────────────
    console.print("[bold]Aggregating results…[/bold]")
    report_data = aggregate(
        username=username,
        since=since_dt,
        commits=valid_commits,
        metrics=all_metrics,
        analyses=analyses,
        time_estimate=time_est,
    )

    # ── Write report ────────────────────────────────────────────────
    console.print("[bold]Writing report…[/bold]")
    markdown = write_report(report_data)
    output_path = cli.output
    try:
        output_path.write_text(markdown, encoding="utf-8")
        console.print(f"[green]Report written to {output_path.resolve()}[/green]")
    except OSError as exc:
        console.print(f"[red]Failed to write report: {exc}[/red]")
        raise typer.Exit(code=1) from exc

    console.print("[bold green]Done![/bold green]")
    console.print(
        f"[dim]Cache directory: {_cache_dir()}[/dim]"
    )


@app.callback()
def main() -> None:
    """Code Analysis — GitHub Weekly Code Self-Improvement Analyzer."""


if __name__ == "__main__":
    app()
