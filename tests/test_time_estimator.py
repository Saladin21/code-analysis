"""Tests for time estimation — session grouping, caps, effective lines, confidence.

The public API is ``estimate_time()``.  Private helpers are tested
directly to cover the algorithmic details.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

pytest.importorskip("code_analysis.time_estimator")

from code_analysis.time_estimator import estimate_time

# Private helpers — imported for unit coverage
from code_analysis.time_estimator import (
    _build_caveats,
    _complexity_estimate,
    _compute_confidence,
    _confidence_label,
    _diff_size_estimate,
    _session_based_estimate,
)

from code_analysis.schemas import ChangedFile, CommitRecord, TimeEstimate

TZ = timezone.utc


# ── Helpers ────────────────────────────────────────────────────────────


def _record(
    sha: str,
    minutes_ago: int,
    repo: str = "owner/repo",
    additions: int = 10,
    deletions: int = 2,
    category: str = "source",
    is_coauthored: bool = False,
    identity_confidence: float = 1.0,
    message: str = "feat: implement feature",
) -> CommitRecord:
    """Build a CommitRecord with standard fields."""
    return CommitRecord(
        repo_full_name=repo,
        sha=sha,
        message=message,
        committed_at=datetime.now(TZ) - timedelta(minutes=minutes_ago),
        files=[
            ChangedFile(
                filename="src/main.py",
                status="modified",
                additions=additions,
                deletions=deletions,
                category=category,
            )
        ],
        is_coauthored=is_coauthored,
        identity_confidence=identity_confidence,
    )


def _record_files(
    sha: str,
    minutes_ago: int,
    files: list[ChangedFile],
    message: str = "feat: stuff",
    is_coauthored: bool = False,
    identity_confidence: float = 1.0,
) -> CommitRecord:
    return CommitRecord(
        repo_full_name="owner/repo",
        sha=sha,
        message=message,
        committed_at=datetime.now(TZ) - timedelta(minutes=minutes_ago),
        files=files,
        is_coauthored=is_coauthored,
        identity_confidence=identity_confidence,
    )


# ═══════════════════════════════════════════════════════════════════════
# _session_based_estimate
# ═══════════════════════════════════════════════════════════════════════


class TestSessionBasedEstimate:
    """Session grouping and time caps."""

    def test_single_commit(self) -> None:
        commits = [_record("a", 10)]
        hours = _session_based_estimate(commits, 120, 120)
        # 0 duration + 120 min allowance = 2.0 h
        assert hours == 2.0

    def test_two_commits_one_hour_apart(self) -> None:
        commits = [_record("a", 120), _record("b", 60)]
        hours = _session_based_estimate(commits, 120, 120)
        # duration = 60 min, allowance = 120 min → 180 min = 3.0 h
        assert hours == pytest.approx(3.0, abs=0.01)

    def test_gap_exceeds_max_creates_separate_sessions(self) -> None:
        commits = [_record("a", 300), _record("b", 30)]
        hours = _session_based_estimate(commits, 120, 120)
        # Session 1: a alone → 0 + 120 = 120 min = 2 h
        # Session 2: b alone → 0 + 120 = 120 min = 2 h
        # Total = 4 h
        assert hours == 4.0

    def test_session_capped_at_12_hours(self) -> None:
        """Single session capped at 12 hours."""
        base = datetime.now(TZ) - timedelta(hours=14)
        commits = [
            CommitRecord(
                repo_full_name="owner/repo",
                sha=f"{i:040d}",
                message="test",
                committed_at=base + timedelta(hours=i),
                files=[ChangedFile(filename=f"f{i}.py", status="modified")],
                identity_confidence=1.0,
            )
            for i in range(13)
        ]
        hours = _session_based_estimate(commits, max_gap_minutes=120, first_commit_minutes=120)
        # duration = 12 h, allowance = 2 h → capped at 12 h
        assert hours == 12.0

    def test_custom_first_commit_minutes(self) -> None:
        commits = [_record("a", 10)]
        hours = _session_based_estimate(commits, 120, 60)
        assert hours == 1.0

    def test_sorted_regardless_of_input_order(self) -> None:
        commits = [_record("c", 30), _record("a", 90), _record("b", 60)]
        hours = _session_based_estimate(commits, 120, 120)
        # All in one session: gap between a(90) and b(60) = 30 min,
        # b(60) and c(30) = 30 min, all ≤ 120.
        # duration = 60 min, allowance = 120 min → 180 min = 3 h
        assert hours == pytest.approx(3.0, abs=0.01)

    def test_empty_commits(self) -> None:
        with pytest.raises(IndexError):
            _session_based_estimate([], 120, 120)


# ═══════════════════════════════════════════════════════════════════════
# _diff_size_estimate
# ═══════════════════════════════════════════════════════════════════════


class TestDiffSizeEstimate:
    """Line-count-based estimate with category weighting."""

    def test_source_only(self) -> None:
        commits = [_record("a", 10, additions=80, deletions=20)]
        hours = _diff_size_estimate(commits)
        # effective = 80 + 20*0.6 = 92
        # normal band mid = (40+80)/2 = 60
        # hours = 92 / 60 ≈ 1.53
        assert 1.4 <= hours <= 1.6

    def test_mixed_categories(self) -> None:
        files = [
            ChangedFile(filename="src/main.py", status="modified", additions=100, deletions=20, category="source"),
            ChangedFile(filename="tests/test_main.py", status="modified", additions=30, deletions=10, category="test"),
            ChangedFile(filename="config/settings.json", status="modified", additions=10, deletions=0, category="config"),
            ChangedFile(filename="docs/README.md", status="modified", additions=50, deletions=10, category="documentation"),
        ]
        commits = [_record_files("a", 10, files)]
        hours = _diff_size_estimate(commits)
        # source: 100 + 20*0.6 = 112
        # test: (30 + 10*0.6) * 0.5 = 18
        # config: (10 + 0*0.6) * 0.4 = 4
        # docs: (50 + 10*0.6) * 0.25 = 14
        # total effective = 112 + 18 + 4 + 14 = 148
        # hours = 148 / 60 ≈ 2.47
        assert 2.2 <= hours <= 2.7

    def test_generated_excluded(self) -> None:
        commits = [
            _record("a", 10, additions=50, deletions=5, category="source"),
            _record("b", 10, additions=500, deletions=200, category="generated"),
        ]
        hours = _diff_size_estimate(commits)
        # Only source commit counts: 50 + 5*0.6 = 53
        # hours = 53 / 60 ≈ 0.88
        assert 0.7 <= hours <= 1.0

    def test_zero_effective(self) -> None:
        """Minimum floor of 1.0 hour."""
        commits = [_record("a", 10, additions=0, deletions=0)]
        hours = _diff_size_estimate(commits)
        assert hours == 1.0

    def test_all_generated_no_source(self) -> None:
        commits = [_record("a", 10, additions=100, deletions=10, category="generated")]
        hours = _diff_size_estimate(commits)
        # generated excluded entirely → no has_any → minimum floor
        assert hours == 1.0


# ═══════════════════════════════════════════════════════════════════════
# _complexity_estimate
# ═══════════════════════════════════════════════════════════════════════


class TestComplexityEstimate:
    """Context-based adjustments."""

    def test_baseline_per_commit(self) -> None:
        commits = [_record("a", 10), _record("b", 20)]
        hours = _complexity_estimate(commits)
        # baseline = 2 * 0.5 = 1.0
        assert hours == 1.0

    def test_cross_module_adjustment(self) -> None:
        files = [ChangedFile(filename=f"module{i}/file.py", status="modified") for i in range(5)]
        commits = [_record_files("a", 10, files)]
        hours = _complexity_estimate(commits)
        # baseline = 1 * 0.5 = 0.5, cross-module (5 ≥ 4 dirs) +0.5 = 1.0
        assert hours == 1.0

    def test_large_commit_adjustment(self) -> None:
        commits = [_record("a", 10, additions=300, deletions=250)]  # 550 > 500
        hours = _complexity_estimate(commits)
        assert hours == 1.0  # baseline 0.5 + large 0.5

    def test_refactor_message_adjustment(self) -> None:
        commits = [_record("a", 10, message="refactor: extract service layer")]
        hours = _complexity_estimate(commits)
        assert hours == 1.0  # baseline 0.5 + refactor 0.5

    def test_multiple_adjustments_stack(self) -> None:
        files = [
            ChangedFile(filename=f"mod{i}/f.py", status="modified", additions=100, deletions=50)
            for i in range(5)
        ]
        commits = [
            _record_files(
                "a", 10, files,
                message="refactor: migrate to new API",
            )
        ]
        hours = _complexity_estimate(commits)
        # baseline 0.5 + cross-module 0.5 + large 0.5 (750 > 500) + refactor 0.5 = 2.0
        assert hours == 2.0

    def test_empty_commits(self) -> None:
        assert _complexity_estimate([]) == 0.0


# ═══════════════════════════════════════════════════════════════════════
# _compute_confidence / _confidence_label
# ═══════════════════════════════════════════════════════════════════════


class TestComputeConfidence:
    """Confidence score 0–1 from multiple signals."""

    def test_many_regular_commits_high_confidence(self) -> None:
        now = datetime.now(TZ)
        commits = [
            CommitRecord(
                repo_full_name="owner/repo",
                sha=f"{i:040d}",
                message="commit",
                committed_at=now - timedelta(hours=i),
                identity_confidence=1.0,
                files=[ChangedFile(filename="f.py", status="modified")],
            )
            for i in range(20)
        ]
        conf = _compute_confidence(commits, 10.0, 8.0, 9.0)
        assert conf >= 0.75

    def test_few_irregular_commits_low_confidence(self) -> None:
        now = datetime.now(TZ)
        commits = [
            CommitRecord(
                repo_full_name="owner/repo",
                sha=f"{i:040d}",
                message="commit",
                committed_at=now - timedelta(days=7 * i),
                identity_confidence=0.5,
                files=[ChangedFile(filename="f.py", status="modified")],
            )
            for i in range(3)
        ]
        conf = _compute_confidence(commits, 2.0, 10.0, 1.0)
        assert conf <= 0.6

    def test_single_commit(self) -> None:
        commits = [_record("a", 10)]
        conf = _compute_confidence(commits, 2.0, 1.0, 0.5)
        assert 0.0 <= conf <= 1.0


class TestConfidenceLabel:
    def test_high(self) -> None:
        assert _confidence_label(0.75) == "high"
        assert _confidence_label(0.90) == "high"

    def test_medium(self) -> None:
        assert _confidence_label(0.50) == "medium"
        assert _confidence_label(0.74) == "medium"

    def test_low(self) -> None:
        assert _confidence_label(0.25) == "low"
        assert _confidence_label(0.49) == "low"

    def test_very_low(self) -> None:
        assert _confidence_label(0.0) == "very low"
        assert _confidence_label(0.24) == "very low"


# ═══════════════════════════════════════════════════════════════════════
# _build_caveats
# ═══════════════════════════════════════════════════════════════════════


class TestBuildCaveats:
    """Caveat generation."""

    def test_always_includes_main_caveat(self) -> None:
        commits = [_record("a", 10)]
        caveats = _build_caveats(commits, 2.0, 1.0, 0.5)
        assert any("personal reflection" in c for c in caveats)

    def test_low_commit_count(self) -> None:
        commits = [_record("a", 10)]
        caveats = _build_caveats(commits, 2.0, 1.0, 0.5)
        assert any("Low commit count" in c for c in caveats)

    def test_no_low_commit_warning_for_many(self) -> None:
        commits = [_record(f"c{i}", i * 10 + 1) for i in range(10)]
        caveats = _build_caveats(commits, 10.0, 8.0, 7.0)
        low = [c for c in caveats if "Low commit count" in c]
        assert len(low) == 0

    def test_coauthored_caveat(self) -> None:
        commits = [_record("a", 10, is_coauthored=True)]
        caveats = _build_caveats(commits, 2.0, 1.0, 0.5)
        assert any("co-authored" in c for c in caveats)

    def test_multiple_emails_caveat(self) -> None:
        commits = [
            CommitRecord(
                repo_full_name="owner/repo",
                sha="a" + "0" * 39,
                message="test",
                committed_at=datetime.now(TZ) - timedelta(minutes=10),
                author_email="primary@example.com",
                files=[ChangedFile(filename="f.py", status="modified")],
                identity_confidence=1.0,
            ),
            CommitRecord(
                repo_full_name="owner/repo",
                sha="b" + "0" * 39,
                message="test",
                committed_at=datetime.now(TZ) - timedelta(minutes=5),
                author_email="other@example.com",
                files=[ChangedFile(filename="f.py", status="modified")],
                identity_confidence=1.0,
            ),
        ]
        caveats = _build_caveats(commits, 3.0, 2.0, 1.0)
        assert any("Multiple author emails" in c for c in caveats)


# ═══════════════════════════════════════════════════════════════════════
# estimate_time  (top-level integration)
# ═══════════════════════════════════════════════════════════════════════


class TestEstimateTime:
    """Public API — full estimate pipeline."""

    def test_returns_time_estimate(self) -> None:
        commits = [_record("a", 60), _record("b", 30)]
        result = estimate_time(commits)
        assert isinstance(result, TimeEstimate)
        assert result.reconciled_hours > 0
        assert 0.0 <= result.confidence <= 1.0

    def test_zero_commits(self) -> None:
        result = estimate_time([])
        assert result.reconciled_hours == 0.0
        assert result.confidence == 0.0
        assert result.confidence_label == "very low"
        assert len(result.caveats) >= 1

    def test_single_commit(self) -> None:
        commits = [_record("a", 10, additions=50, deletions=5)]
        result = estimate_time(commits)
        assert result.reconciled_hours > 0
        assert result.session_hours == 2.0  # 120 min allowance

    def test_custom_gap_parameters(self) -> None:
        commits = [_record("a", 300), _record("b", 30)]
        # With max_gap_minutes=300, both in one session
        # duration = 270 min, allowance = 120 min → 390 min = 6.5 h
        result = estimate_time(commits, max_gap_minutes=300)
        assert result.session_hours == pytest.approx(6.5, abs=0.01)

    def test_caveats_structure(self) -> None:
        commits = [_record("a", 10)]
        result = estimate_time(commits)
        assert isinstance(result.caveats, list)
        assert all(isinstance(c, str) for c in result.caveats)
