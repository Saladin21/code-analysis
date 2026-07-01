"""Aggregation — combine per-commit findings into weekly themes."""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from datetime import datetime, timezone

from code_analysis.schemas import (
    CommitAnalysis,
    CommitMetrics,
    CommitRecord,
    QualitySummary,
    Theme,
    TimeEstimate,
    WeeklyReportData,
)
from code_analysis.time_estimator import estimate_time

logger = logging.getLogger(__name__)


def aggregate(
    username: str,
    since: datetime,
    commits: list[CommitRecord],
    metrics: list[CommitMetrics],
    analyses: list[CommitAnalysis],
    time_estimate: TimeEstimate | None = None,
) -> WeeklyReportData:
    """Aggregate per-commit data into a weekly report."""
    if time_estimate is None:
        time_estimate = estimate_time(commits)

    repos = sorted({c.repo_full_name for c in commits})
    until = datetime.now(timezone.utc)

    # Quality scores
    quality = _aggregate_scores(analyses)

    # Themes
    strengths = _extract_strengths(analyses)
    improvements = _extract_improvements(analyses)

    # Caveats
    caveats = list(time_estimate.caveats)
    if not analyses:
        caveats.append("No LLM analysis available — report is based on static signals only.")
    if len(commits) == 0:
        caveats.append("No matching commits found for this user and time window.")

    mimo_used = any(a.raw_response is not None for a in analyses if a.raw_response)

    # Per-commit results for the report
    per_commit = []
    for c, m, a in zip(commits, metrics, analyses):
        per_commit.append(
            {
                "sha": c.sha,
                "repo": c.repo_full_name,
                "message": c.message.split("\n")[0][:80],
                "committed_at": c.committed_at.isoformat(),
                "files_changed": len(c.files),
                "additions": c.total_additions,
                "deletions": c.total_deletions,
                "has_tests": c.has_tests,
                "summary": a.summary,
                "strengths": [s.title for s in a.strengths],
                "improvements": [i.title for i in a.improvements],
                "scores": a.scores.model_dump() if a.scores else None,
            }
        )

    return WeeklyReportData(
        username=username,
        since=since,
        until=until,
        repos_analyzed=repos,
        commits_analyzed=len(commits),
        estimated_hours=time_estimate,
        top_strengths=strengths[:5],
        top_improvements=improvements[:5],
        quality_summary=quality,
        caveats=caveats,
        per_commit_results=per_commit,
        mimo_used=mimo_used,
    )


def _aggregate_scores(analyses: list[CommitAnalysis]) -> QualitySummary:
    """Compute average quality scores from LLM analyses."""
    if not analyses:
        return QualitySummary(sample_count=0)

    scores = [a.scores for a in analyses if a.scores]
    if not scores:
        return QualitySummary(sample_count=0)

    n = len(scores)
    return QualitySummary(
        readability=round(sum(s.readability for s in scores) / n, 1),
        maintainability=round(sum(s.maintainability for s in scores) / n, 1),
        testing=round(sum(s.testing for s in scores) / n, 1),
        complexity_management=round(sum(s.complexity_management for s in scores) / n, 1),
        reliability=round(sum(s.reliability for s in scores) / n, 1),
        sample_count=n,
    )


def _extract_strengths(analyses: list[CommitAnalysis]) -> list[Theme]:
    """Deduplicate and aggregate strength findings."""
    theme_counter: defaultdict = defaultdict(lambda: {"count": 0, "examples": []})
    for a in analyses:
        for s in a.strengths:
            title = s.title.strip().lower()
            if not title:
                continue
            key = title[:60]  # Normalise
            theme_counter[key]["count"] += 1
            if len(theme_counter[key]["examples"]) < 3:
                theme_counter[key]["examples"].append(s.evidence[:200])

    themes = []
    for key, data in sorted(theme_counter.items(), key=lambda x: -x[1]["count"]):
        themes.append(Theme(title=key, description="", examples=data["examples"], frequency=data["count"]))
    return themes


def _extract_improvements(analyses: list[CommitAnalysis]) -> list[Theme]:
    """Deduplicate and aggregate improvement findings."""
    theme_counter: defaultdict = defaultdict(lambda: {"count": 0, "examples": [], "severities": []})
    for a in analyses:
        for imp in a.improvements:
            title = imp.title.strip().lower()
            if not title:
                continue
            key = title[:60]
            theme_counter[key]["count"] += 1
            if len(theme_counter[key]["examples"]) < 3:
                theme_counter[key]["examples"].append(
                    f"{imp.evidence[:150]} — Suggestion: {imp.suggestion[:150]}"
                )
            if imp.severity:
                theme_counter[key]["severities"].append(imp.severity)

    themes = []
    for key, data in sorted(theme_counter.items(), key=lambda x: -x[1]["count"]):
        dominant_severity = "medium"
        if data["severities"]:
            sev_counts = Counter(data["severities"])
            dominant_severity = sev_counts.most_common(1)[0][0]
        themes.append(
            Theme(title=key, description=f"Severity: {dominant_severity}", examples=data["examples"], frequency=data["count"])
        )
    return themes
