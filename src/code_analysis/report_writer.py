"""Markdown report writer for the weekly self-improvement report."""

from __future__ import annotations

from datetime import datetime, timezone

from code_analysis.schemas import WeeklyReportData


def write_report(data: WeeklyReportData) -> str:
    """Render the report data as Markdown string."""
    lines: list[str] = []

    # ── Header ───────────────────────────────────────────────────────
    lines.append("# Weekly Code Self-Improvement Report")
    lines.append("")
    lines.append(
        f"**Developer:** {data.username}  "
        f"**Period:** {data.since.strftime('%Y-%m-%d')} – {data.until.strftime('%Y-%m-%d')}"
    )
    lines.append("")

    # ── Summary ──────────────────────────────────────────────────────
    lines.append("## Summary")
    lines.append("")
    repo_count = len(data.repos_analyzed)
    lines.append(
        f"- **Repositories analyzed:** {repo_count} ({', '.join(data.repos_analyzed[:5])}"
        + (f" and {repo_count - 5} more" if repo_count > 5 else "")
        + ")"
    )
    lines.append(f"- **Commits analyzed:** {data.commits_analyzed}")
    lines.append(
        f"- **Estimated engineering time:** "
        f"{data.estimated_hours.total_hours}h "
        f"(confidence: {data.estimated_hours.confidence_label})"
    )
    lines.append("")

    # ── Estimated Time ───────────────────────────────────────────────
    lines.append("## Estimated Engineering Time")
    lines.append("")
    est = data.estimated_hours
    lines.append(f"| Component | Hours |")
    lines.append(f"|-----------|------:|")
    lines.append(f"| Session-based | {est.session_hours:.1f} |")
    lines.append(f"| Diff-size-based | {est.diff_size_hours:.1f} |")
    lines.append(f"| Complexity/context | {est.complexity_hours:.1f} |")
    lines.append(f"| **Reconciled estimate** | **{est.total_hours:.1f}** |")
    lines.append("")
    lines.append(f"**Confidence:** {est.confidence_label} ({est.confidence:.2f})")
    lines.append("")

    lines.append("### Caveats")
    for caveat in est.caveats:
        lines.append(f"- {caveat}")
    lines.append("")

    # ── Strengths ────────────────────────────────────────────────────
    lines.append("## What You Did Well")
    lines.append("")
    if data.top_strengths:
        for i, s in enumerate(data.top_strengths, 1):
            lines.append(f"### {i}. {s.title}")
            lines.append("")
            if s.description:
                lines.append(f"{s.description}")
            for ex in s.examples:
                lines.append(f"- _Evidence:_ {ex}")
            lines.append(f"  _Appeared in {s.frequency} commit(s)_")
            lines.append("")
    else:
        lines.append("No strength themes identified from the data available.")
        lines.append("")

    # ── Improvements ─────────────────────────────────────────────────
    lines.append("## Improvement Opportunities")
    lines.append("")
    if data.top_improvements:
        for i, imp in enumerate(data.top_improvements, 1):
            lines.append(f"### {i}. {imp.title}")
            lines.append("")
            if imp.description:
                lines.append(f"_{imp.description}_")
                lines.append("")
            for ex in imp.examples:
                lines.append(f"- {ex}")
            lines.append(f"  _Appeared in {imp.frequency} commit(s)_")
            lines.append("")
    else:
        lines.append("No improvement themes identified from the data available.")
        lines.append("")

    # ── Quality Signals ──────────────────────────────────────────────
    lines.append("## Code Quality Signals")
    lines.append("")
    q = data.quality_summary
    if q.sample_count > 0:
        lines.append("| Dimension | Average Score (1–5) |")
        lines.append("|-----------|-------------------:|")
        for dim, val in [
            ("Readability", q.readability),
            ("Maintainability", q.maintainability),
            ("Testing", q.testing),
            ("Complexity Management", q.complexity_management),
            ("Reliability", q.reliability),
        ]:
            if val is not None:
                lines.append(f"| {dim} | {val} |")
        lines.append("")
        lines.append(f"_Based on {q.sample_count} commit(s) with LLM analysis._")
    else:
        lines.append("No LLM-based quality scores available for this period.")
    lines.append("")

    # ── Testing & Reliability ────────────────────────────────────────
    lines.append("## Testing and Reliability Signals")
    lines.append("")
    test_commits = [c for c in data.per_commit_results if c.get("has_tests")]
    lines.append(f"- Commits with test co-changes: **{len(test_commits)}** of **{data.commits_analyzed}**")
    debug_commits = [
        c for c in data.per_commit_results
        if (scores := c.get("scores")) and scores.get("reliability", 5) <= 2
    ]
    if debug_commits:
        lines.append(f"- {len(debug_commits)} commit(s) had low reliability scores, suggesting possible debug code or error-handling gaps.")
    lines.append("")

    # ── Work Rhythm ──────────────────────────────────────────────────
    lines.append("## Work Rhythm Signals")
    lines.append("")
    if data.per_commit_results:
        times = []
        for c in data.per_commit_results:
            try:
                dt = datetime.fromisoformat(c["committed_at"])
                times.append(dt)
            except (ValueError, TypeError):
                pass
        if times:
            weekend = sum(1 for t in times if t.weekday() >= 5)
            late_night = sum(1 for t in times if t.hour < 6 or t.hour >= 22)
            lines.append(f"- Weekend commits: **{weekend}**")
            lines.append(f"- Late-night/early-morning commits: **{late_night}**")
            if times:
                first_t = min(times)
                last_t = max(times)
                span = (last_t - first_t).total_seconds() / 3600
                lines.append(f"- Commit span: **{span:.1f}h** (from first to last commit)")
            lines.append("")
            lines.append(
                "_These signals suggest work rhythm and sustainability patterns. "
                "They are not moral judgments — use them to reflect on balance._"
            )
    else:
        lines.append("No commits to analyze for work rhythm.")
    lines.append("")

    # ── Representative Commits ──────────────────────────────────────
    lines.append("## Representative Commits")
    lines.append("")
    for c in data.per_commit_results[:10]:
        lines.append(f"- **[{c['repo']}] {c['message']}**")
        lines.append(f"  _+{c['additions']}/-{c['deletions']} across {c['files_changed']} file(s)_")
        if c["summary"]:
            lines.append(f"  _Analysis: {c['summary']}_")
        lines.append("")

    # ── Confidence & Caveats ────────────────────────────────────────
    lines.append("## Confidence and Caveats")
    lines.append("")
    for caveat in data.caveats:
        lines.append(f"- {caveat}")
    lines.append("")

    # ── Suggested Focus ─────────────────────────────────────────────
    lines.append("## Suggested Focus for Next Week")
    lines.append("")
    if data.top_improvements:
        lines.append("Based on this week's analysis, consider focusing on:")
        for i, imp in enumerate(data.top_improvements[:3], 1):
            lines.append(f"{i}. **{imp.title}**")
    else:
        lines.append(
            "Keep up the good work! Consider reviewing the detailed commit feedback "
            "for specific improvement ideas."
        )
    lines.append("")

    # ── Privacy note ─────────────────────────────────────────────────
    lines.append("---")
    lines.append("")
    if data.mimo_used:
        lines.append(
            "_This report was generated with MiMo v2.5 Pro (hosted API). "
            "Private repository diffs were sent to the MiMo API for analysis. "
            "Review the cache in ~/.cache/code-analysis/ for stored LLM responses._"
        )
    else:
        lines.append(
            "_LLM analysis was not available; this report is based on "
            "static and heuristic signals only._"
        )
    lines.append("")
    lines.append(
        "_Estimated hours are for personal reflection only and are not "
        "accurate enough for billing, productivity ranking, or compensation decisions._"
    )
    lines.append("")

    return "\n".join(lines)
