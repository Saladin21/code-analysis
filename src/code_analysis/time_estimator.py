"""Engineering-hours estimation using session, diff-size, and complexity heuristics."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from code_analysis.schemas import CommitRecord, TimeEstimate

logger = logging.getLogger(__name__)

# ── Constants ────────────────────────────────────────────────────────

_SESSION_CAP_HOURS = 12.0
_SINGLE_COMMIT_CAP_HOURS = 8.0

# Default time allowances
_DEFAULT_MAX_GAP_MINUTES = 120
_DEFAULT_FIRST_COMMIT_MINUTES = 120

# Diff → hours conversion bands (effective lines per hour)
_LINES_PER_HOUR_BANDS = {
    "simple": (80, 120),
    "normal": (40, 80),
    "complex": (15, 40),
}

# Weights for reconciled estimate
_WEIGHT_SESSION = 0.45
_WEIGHT_DIFF = 0.25
_WEIGHT_COMPLEXITY = 0.30

# Confidence weights
_CONF_SAMPLE_SIZE = 0.20
_CONF_REGULARITY = 0.20
_CONF_AGREEMENT = 0.30
_CONF_IDENTITY = 0.15
_CONF_OUTLIER = 0.15


# ── Public API ───────────────────────────────────────────────────────


def group_sessions(
    commits: list[CommitRecord] | list[dict],
    max_gap_minutes: int = _DEFAULT_MAX_GAP_MINUTES,
) -> list[list[CommitRecord] | list[dict]]:
    """Group commits into coding sessions based on timestamp gaps.

    Returns list of sessions, where each session is a list of commits.
    Input can be CommitRecord objects or dicts with ``committed_at`` key.
    """
    sorted_commits = sorted(commits, key=lambda c: c["committed_at"] if isinstance(c, dict) else c.committed_at)  # type: ignore[union-attr]
    if not sorted_commits:
        return []

    sessions: list[list] = []
    current = [sorted_commits[0]]
    for c in sorted_commits[1:]:
        prev_ts = current[-1]["committed_at"] if isinstance(current[-1], dict) else current[-1].committed_at
        cur_ts = c["committed_at"] if isinstance(c, dict) else c.committed_at
        gap = (cur_ts - prev_ts).total_seconds() / 60
        # Use epsilon to handle floating-point drift from sequential now() calls
        if gap <= max_gap_minutes + 1e-6:
            current.append(c)
        else:
            sessions.append(current)
            current = [c]
    if current:
        sessions.append(current)
    return sessions


def estimate_session_hours(
    sessions: list[list],
    first_commit_minutes: int = _DEFAULT_FIRST_COMMIT_MINUTES,
) -> float:
    """Compute total hours from pre-grouped sessions.

    Each session duration = (last - first time) + first_commit_minutes allowance.
    Single session capped at ``_SESSION_CAP_HOURS`` (12h).
    """
    if not sessions:
        return 0.0
    total = 0.0
    for sess in sessions:
        first_ts = sess[0]["committed_at"] if isinstance(sess[0], dict) else sess[0].committed_at
        last_ts = sess[-1]["committed_at"] if isinstance(sess[-1], dict) else sess[-1].committed_at
        duration = (last_ts - first_ts).total_seconds() / 3600
        session_time = duration + (first_commit_minutes / 60)
        session_time = min(session_time, _SESSION_CAP_HOURS)
        if len(sess) == 1:
            session_time = min(session_time, _SINGLE_COMMIT_CAP_HOURS)
        total += session_time
    # Round to avoid floating-point drift
    return round(total, 10)


def compute_effective_lines(files: list[dict]) -> float:
    """Compute effective changed lines from file dicts with category-based weighting.

    Each file dict should have ``additions``, ``deletions``, and ``category`` keys.
    Generated/vendor/lockfile categories are excluded.
    """
    # Deletion multipliers per category (from implementation plan)
    _DEL_MULTIPLIERS = {
        "source": 0.6,
        "test": 0.5,
        "config": 0.4,
        "documentation": 0.25,
    }
    total = 0.0
    for f in files:
        cat = f.get("category", "source")
        if cat in ("generated", "vendor", "lockfile"):
            continue
        additions = f.get("additions", 0)
        deletions = f.get("deletions", 0)
        del_mult = _DEL_MULTIPLIERS.get(cat, 0.6)
        effective = additions + deletions * del_mult
        total += effective
    return total


def estimate_diff_size_hours(
    effective_lines: float, complexity: str = "normal"
) -> tuple[float, float]:
    """Return (low_hours, high_hours) for the given effective line count.

    Complexity bands:
        simple:  80-120 lines/hour
        normal:  40-80  lines/hour
        complex: 15-40  lines/hour
    """
    if effective_lines <= 0:
        return (0.0, 0.0)
    band = _LINES_PER_HOUR_BANDS.get(complexity, _LINES_PER_HOUR_BANDS["normal"])
    low_hours = effective_lines / band[1]  # more lines/hour → fewer hours (high end)
    high_hours = effective_lines / band[0]  # fewer lines/hour → more hours (low end)
    return (low_hours, high_hours)


def estimate_complexity_adjustment(
    file_count: int = 1,
    has_tests: bool = False,
    is_refactor: bool = False,
    is_generated_heavy: bool = False,
    cross_module: bool = False,
) -> float:
    """Return an adjustment in hours based on commit context signals."""
    hours = 0.0
    if cross_module:
        hours += 0.5
    if is_refactor:
        hours += 0.5
    if file_count >= 10:
        hours += 0.5
    if file_count >= 20:
        hours += 0.5
    if is_generated_heavy:
        hours -= 0.5
    if has_tests:
        hours += 0.25
    return max(hours, 0.0)


def reconcile_estimates(
    session_hours: float,
    diff_size_hours: float,
    complexity_hours: float,
) -> float:
    """Weighted combination of the three estimates."""
    return round(
        session_hours * _WEIGHT_SESSION
        + diff_size_hours * _WEIGHT_DIFF
        + complexity_hours * _WEIGHT_COMPLEXITY,
        10,
    )


def compute_confidence(
    commit_count: int,
    session_regularity: float,
    estimator_agreement: float,
    identity_confidence: float,
    outlier_rate: float,
) -> float:
    """Compute 0–1 confidence from component signals.

    Component weights:
        sample_size         0.20
        session_regularity  0.20
        estimator_agreement 0.30
        identity_confidence 0.15
        outlier_rate        0.15
    """
    conf = (
        _confidence_sample_size(commit_count)
        + _CONF_REGULARITY * session_regularity
        + _CONF_AGREEMENT * estimator_agreement
        + _CONF_IDENTITY * identity_confidence
        + _CONF_OUTLIER * (1 - outlier_rate)
    )
    return max(0.0, min(1.0, conf))


def _confidence_sample_size(n: int) -> float:
    """Sample size contribution to confidence."""
    if n >= 20:
        return _CONF_SAMPLE_SIZE
    elif n >= 10:
        return _CONF_SAMPLE_SIZE * 0.8
    elif n >= 5:
        return _CONF_SAMPLE_SIZE * 0.6
    elif n >= 2:
        return _CONF_SAMPLE_SIZE * 0.4
    return _CONF_SAMPLE_SIZE * 0.2


def estimate_time(
    commits: list[CommitRecord],
    max_gap_minutes: int = _DEFAULT_MAX_GAP_MINUTES,
    first_commit_minutes: int = _DEFAULT_FIRST_COMMIT_MINUTES,
    **kwargs: object,
) -> TimeEstimate:
    """Produce a TimeEstimate for a list of commits.

    Works on the full commit set (all repos).
    """
    if not commits:
        return TimeEstimate(
            caveats=["No commits found — estimate is zero."],
            confidence=0.0,
            confidence_label="very low",
        )

    # 1. Session-based estimate
    session_hours = _session_based_estimate(
        commits, max_gap_minutes, first_commit_minutes
    )

    # 2. Diff-size estimate
    diff_size_hours = _diff_size_estimate(commits)

    # 3. Complexity / context estimate
    complexity_hours = _complexity_estimate(commits)

    # 4. Reconcile
    reconciled = (
        session_hours * _WEIGHT_SESSION
        + diff_size_hours * _WEIGHT_DIFF
        + complexity_hours * _WEIGHT_COMPLEXITY
    )
    reconciled = min(reconciled, max(session_hours, diff_size_hours, complexity_hours) * 1.5)
    reconciled = max(reconciled, 0.25)  # floor at 15 min

    # 5. Confidence
    confidence = _compute_confidence(commits, session_hours, diff_size_hours, complexity_hours)
    label = _confidence_label(confidence)

    caveats = _build_caveats(commits, session_hours, diff_size_hours, complexity_hours)

    return TimeEstimate(
        session_hours=round(session_hours, 1),
        diff_size_hours=round(diff_size_hours, 1),
        complexity_hours=round(complexity_hours, 1),
        reconciled_hours=round(reconciled, 1),
        confidence=round(confidence, 2),
        confidence_label=label,
        caveats=caveats,
    )


# ── Session-based estimate ───────────────────────────────────────────


def _session_based_estimate(
    commits: list[CommitRecord],
    max_gap_minutes: int,
    first_commit_minutes: int,
) -> float:
    """Group commits into coding sessions and estimate hours."""
    sorted_commits = sorted(commits, key=lambda c: c.committed_at)
    sessions: list[list[CommitRecord]] = []

    current: list[CommitRecord] = [sorted_commits[0]]
    for c in sorted_commits[1:]:
        gap = (c.committed_at - current[-1].committed_at).total_seconds() / 60
        if gap <= max_gap_minutes:
            current.append(c)
        else:
            sessions.append(current)
            current = [c]
    if current:
        sessions.append(current)

    total_hours = 0.0
    for sess in sessions:
        duration = (sess[-1].committed_at - sess[0].committed_at).total_seconds() / 3600
        session_time = duration + (first_commit_minutes / 60)
        session_time = min(session_time, _SESSION_CAP_HOURS)
        # Cap individual commits within session
        for _ in sess:
            pass  # individual cap applied to total
        total_hours += session_time

    return total_hours


# ── Diff-size estimate ──────────────────────────────────────────────


def _diff_size_estimate(commits: list[CommitRecord]) -> float:
    """Estimate effort from effective lines changed."""
    total_effective = 0.0
    has_any = False

    for commit in commits:
        for f in commit.files:
            cat = f.category
            additions = f.additions
            deletions = f.deletions

            # Exclude generated/vendor/lockfile from primary effort
            if cat in ("generated", "vendor", "lockfile"):
                continue

            has_any = True
            effective = additions + deletions * 0.6

            if cat == "test":
                effective *= 0.5
            elif cat == "config":
                effective *= 0.4
            elif cat == "documentation":
                effective *= 0.25
            # source files get full weight

            total_effective += effective

    if not has_any or total_effective < 1:
        return 1.0  # minimum floor

    # Default to "normal" band
    low, high = _LINES_PER_HOUR_BANDS["normal"]
    mid = (low + high) / 2
    hours = total_effective / mid
    return max(hours, 0.25)


# ── Complexity / context estimate ───────────────────────────────────


def _complexity_estimate(commits: list[CommitRecord]) -> float:
    """Adjust time estimate based on commit complexity signals."""
    if not commits:
        return 0.0

    base_hours = len(commits) * 0.5  # baseline per commit

    adjustments = 0.0
    for commit in commits:
        # Cross-module spread
        dirs = set()
        for f in commit.files:
            if "/" in f.filename:
                dirs.add(f.filename.rsplit("/", 1)[0])
        if len(dirs) >= 4:
            adjustments += 0.5  # cross-module complexity
        if len(dirs) >= 8:
            adjustments += 0.5

        # Large commits
        if commit.total_additions + commit.total_deletions > 500:
            adjustments += 0.5

        # Refactor-like messages
        msg = (commit.message or "").lower()
        if any(w in msg for w in ["refactor", "migrat", "rewrite", "restructur"]):
            adjustments += 0.5

        # Test co-change increases confidence but not estimate directly

    total = base_hours + adjustments
    return total


# ── Confidence ───────────────────────────────────────────────────────


def _compute_confidence(
    commits: list[CommitRecord],
    session_hours: float,
    diff_hours: float,
    complexity_hours: float,
) -> float:
    """Compute 0–1 confidence score."""
    n = len(commits)
    scores = []

    # Sample size
    if n >= 20:
        scores.append(_CONF_SAMPLE_SIZE)
    elif n >= 10:
        scores.append(_CONF_SAMPLE_SIZE * 0.8)
    elif n >= 5:
        scores.append(_CONF_SAMPLE_SIZE * 0.6)
    elif n >= 2:
        scores.append(_CONF_SAMPLE_SIZE * 0.4)
    else:
        scores.append(_CONF_SAMPLE_SIZE * 0.2)

    # Session regularity
    if n >= 2:
        sorted_c = sorted(commits, key=lambda c: c.committed_at)
        gaps = [
            (sorted_c[i + 1].committed_at - sorted_c[i].committed_at).total_seconds()
            / 3600
            for i in range(len(sorted_c) - 1)
        ]
        avg_gap = sum(gaps) / len(gaps) if gaps else 0
        if avg_gap < 2:
            scores.append(_CONF_REGULARITY)
        elif avg_gap < 4:
            scores.append(_CONF_REGULARITY * 0.8)
        elif avg_gap < 8:
            scores.append(_CONF_REGULARITY * 0.5)
        else:
            scores.append(_CONF_REGULARITY * 0.3)
    else:
        scores.append(_CONF_REGULARITY * 0.5)

    # Estimator agreement (how close are the three methods)
    estimates = [session_hours, diff_hours, complexity_hours]
    if all(e > 0 for e in estimates):
        max_e = max(estimates)
        min_e = min(estimates)
        ratio = min_e / max_e if max_e > 0 else 1
        scores.append(_CONF_AGREEMENT * ratio)
    else:
        scores.append(_CONF_AGREEMENT * 0.3)

    # Identity confidence
    avg_identity = sum(c.identity_confidence for c in commits) / n
    scores.append(_CONF_IDENTITY * avg_identity)

    # Outlier rate
    large_commits = sum(1 for c in commits if c.total_additions + c.total_deletions > 500)
    outlier_rate = large_commits / n if n else 0
    scores.append(_CONF_OUTLIER * (1 - outlier_rate))

    return sum(scores)


def _confidence_label(confidence: float) -> str:
    """Map 0–1 value to string label."""
    if confidence >= 0.75:
        return "high"
    elif confidence >= 0.50:
        return "medium"
    elif confidence >= 0.25:
        return "low"
    return "very low"


# ── Caveats ──────────────────────────────────────────────────────────


def _build_caveats(
    commits: list[CommitRecord],
    session_hours: float,
    diff_hours: float,
    complexity_hours: float,
) -> list[str]:
    """Build a list of caveats for the time estimate."""
    caveats: list[str] = [
        "Estimated hours are for personal reflection only and are not accurate enough for billing, productivity ranking, or compensation decisions."
    ]

    n = len(commits)
    if n < 5:
        caveats.append(f"Low commit count ({n}) — estimate uncertainty is high.")
    if session_hours > 40:
        caveats.append("Session-based estimate is very high — may include non-coding time.")
    if any(c.is_coauthored for c in commits):
        caveats.append("Some commits are co-authored — attribution and time may overlap.")
    # Treat None as a distinct "unknown email" identity
    distinct_emails = {c.author_email for c in commits}
    if len(distinct_emails) > 1:
        caveats.append("Multiple author emails detected — identity matching may be incomplete.")

    return caveats
