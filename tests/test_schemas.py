"""Tests for Pydantic models — validation, serialization, edge cases."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

pytest.importorskip("code_analysis.schemas")

from pydantic import ValidationError

from code_analysis.schemas import (
    ChangedFile,
    CommitAnalysis,
    CommitMetrics,
    CommitRecord,
    CommitScores,
    Finding,
    LizardMetrics,
    QualitySummary,
    Theme,
    TimeEstimate,
    WeeklyReportData,
)


# ═══════════════════════════════════════════════════════════════════════
# ChangedFile
# ═══════════════════════════════════════════════════════════════════════


class TestChangedFile:
    def test_minimal_construction(self) -> None:
        f = ChangedFile(filename="src/main.py", status="modified")
        assert f.filename == "src/main.py"
        assert f.status == "modified"
        assert f.additions == 0
        assert f.deletions == 0
        assert f.changes == 0
        assert f.patch is None
        assert f.category == "source"

    def test_full_construction(self) -> None:
        f = ChangedFile(
            filename="src/main.py",
            status="added",
            additions=10,
            deletions=2,
            changes=12,
            patch="@@ -0,0 +1,3 @@\n+new code",
            category="source",
        )
        assert f.additions == 10
        assert f.deletions == 2
        assert f.changes == 12
        assert f.patch is not None

    def test_category_field(self) -> None:
        for cat in ("source", "test", "config", "docs", "generated", "vendor", "lockfile"):
            f = ChangedFile(filename="f", status="modified", category=cat)
            assert f.category == cat

    def test_category_default(self) -> None:
        f = ChangedFile(filename="f", status="modified")
        assert f.category == "source"


# ═══════════════════════════════════════════════════════════════════════
# CommitRecord
# ═══════════════════════════════════════════════════════════════════════


class TestCommitRecord:
    NOW = datetime.now(timezone.utc)

    def test_minimal(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="abc123" * 7,  # 42 chars
            committed_at=self.NOW,
        )
        assert record.repo_full_name == "owner/repo"
        assert record.message == ""
        assert record.parent_shas == []
        assert record.files == []
        assert record.is_merge is False
        assert record.is_coauthored is False
        assert record.identity_confidence == 1.0

    def test_total_additions_computed(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            committed_at=self.NOW,
            files=[
                ChangedFile(filename="a.py", status="modified", additions=5, deletions=1),
                ChangedFile(filename="b.py", status="modified", additions=3, deletions=2),
            ],
        )
        assert record.total_additions == 8
        assert record.total_deletions == 3

    def test_source_files_filter(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            committed_at=self.NOW,
            files=[
                ChangedFile(filename="src/a.py", status="modified"),
                ChangedFile(filename="tests/test_a.py", status="modified"),
            ],
        )
        # Category defaults to "source" unless classified
        assert len(record.source_files) == 2
        # After classifying one
        record.files[1].category = "test"
        assert len(record.source_files) == 1
        assert len(record.test_files) == 1

    def test_has_tests(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            committed_at=self.NOW,
            files=[
                ChangedFile(filename="src/a.py", status="modified"),
            ],
        )
        # No test files → False
        assert record.has_tests is False
        # Set the file's category to "test" → now it IS a test file
        record.files[0].category = "test"
        assert record.has_tests is True
        # Add a non-test file alongside the test file
        record.files.append(ChangedFile(filename="src/util.py", status="modified"))
        assert record.has_tests is True

    def test_empty_files(self) -> None:
        record = CommitRecord(
            repo_full_name="owner/repo",
            sha="a" * 40,
            committed_at=self.NOW,
        )
        assert record.total_additions == 0
        assert record.total_deletions == 0
        assert record.source_files == []
        assert record.has_tests is False


# ═══════════════════════════════════════════════════════════════════════
# CommitScores
# ═══════════════════════════════════════════════════════════════════════


class TestCommitScores:
    def test_defaults(self) -> None:
        s = CommitScores()
        assert s.readability == 3
        assert s.maintainability == 3
        assert s.testing == 3
        assert s.complexity_management == 3
        assert s.reliability == 3

    def test_valid_range(self) -> None:
        s = CommitScores(
            readability=1,
            maintainability=5,
            testing=2,
            complexity_management=4,
            reliability=3,
        )
        assert s.readability == 1
        assert s.maintainability == 5

    def test_below_min_raises(self) -> None:
        with pytest.raises(ValidationError):
            CommitScores(readability=0)

    def test_above_max_raises(self) -> None:
        with pytest.raises(ValidationError):
            CommitScores(maintainability=6)

    def test_all_max(self) -> None:
        s = CommitScores(
            readability=5,
            maintainability=5,
            testing=5,
            complexity_management=5,
            reliability=5,
        )
        assert s.readability == 5


# ═══════════════════════════════════════════════════════════════════════
# CommitAnalysis
# ═══════════════════════════════════════════════════════════════════════


class TestCommitAnalysis:
    def test_defaults(self) -> None:
        a = CommitAnalysis()
        assert a.summary == ""
        assert a.strengths == []
        assert a.improvements == []
        assert a.scores.readability == 3
        assert a.confidence == "low"
        assert a.raw_response is None

    def test_with_findings(self) -> None:
        a = CommitAnalysis(
            summary="Good commit",
            strengths=[
                Finding(title="Clean code", evidence="Well formatted"),
            ],
            improvements=[
                Finding(
                    title="Missing tests",
                    evidence="No test file changed",
                    suggestion="Add unit tests",
                    severity="medium",
                ),
            ],
            scores=CommitScores(readability=4, testing=2),
            confidence="medium",
        )
        assert len(a.strengths) == 1
        assert len(a.improvements) == 1
        assert a.improvements[0].severity == "medium"
        assert a.scores.readability == 4
        assert a.scores.testing == 2

    def test_severity_constraint(self) -> None:
        """Severity should be any string; not strictly validated."""
        f = Finding(title="x", evidence="y", severity="critical")
        assert f.severity == "critical"

    def test_serialization_roundtrip(self) -> None:
        a = CommitAnalysis(
            summary="test",
            strengths=[Finding(title="S1", evidence="E1")],
            confidence="high",
        )
        d = a.model_dump()
        restored = CommitAnalysis.model_validate(d)
        assert restored.summary == "test"
        assert restored.strengths[0].title == "S1"


# ═══════════════════════════════════════════════════════════════════════
# LizardMetrics
# ═══════════════════════════════════════════════════════════════════════


class TestLizardMetrics:
    def test_all_none(self) -> None:
        m = LizardMetrics()
        assert m.avg_complexity is None
        assert m.max_complexity is None
        assert m.func_count is None
        assert m.warnings == []

    def test_with_values(self) -> None:
        m = LizardMetrics(
            avg_complexity=3.5,
            max_complexity=12,
            func_count=10,
            avg_nloc=25.0,
            avg_parameters=2.1,
            warnings=["func1 is too complex"],
        )
        assert m.avg_complexity == 3.5
        assert m.max_complexity == 12
        assert len(m.warnings) == 1


# ═══════════════════════════════════════════════════════════════════════
# CommitMetrics
# ═══════════════════════════════════════════════════════════════════════


class TestCommitMetrics:
    def test_defaults(self) -> None:
        m = CommitMetrics(commit_sha="a" * 40)
        assert m.commit_sha == "a" * 40
        assert m.total_additions == 0
        assert m.debug_additions == []
        assert m.complexity_metrics is None
        assert m.has_test_cochange is False

    def test_full_set(self) -> None:
        m = CommitMetrics(
            commit_sha="b" * 40,
            total_additions=100,
            source_additions=80,
            debug_additions=["print('debug')"],
            todo_additions=["# TODO: fix"],
            linter_disable_additions=["# noqa"],
            has_test_cochange=True,
            complexity_metrics=LizardMetrics(max_complexity=8),
        )
        assert m.source_additions == 80
        assert len(m.todo_additions) == 1
        assert m.has_test_cochange is True
        assert m.complexity_metrics is not None
        assert m.complexity_metrics.max_complexity == 8


# ═══════════════════════════════════════════════════════════════════════
# TimeEstimate
# ═══════════════════════════════════════════════════════════════════════


class TestTimeEstimate:
    def test_defaults(self) -> None:
        t = TimeEstimate()
        assert t.session_hours == 0.0
        assert t.diff_size_hours == 0.0
        assert t.complexity_hours == 0.0
        assert t.reconciled_hours == 0.0
        assert t.confidence == 0.0
        assert t.confidence_label == "very low"
        assert t.caveats == []
        assert t.total_hours == 0.0

    def test_total_hours_rounded(self) -> None:
        t = TimeEstimate(reconciled_hours=7.345)
        assert t.total_hours == 7.3

    def test_total_hours_rounds(self) -> None:
        # Python's built-in round() uses banker's rounding: 7.35 → 7.3
        t = TimeEstimate(reconciled_hours=7.35)
        assert t.total_hours == 7.3
        t2 = TimeEstimate(reconciled_hours=7.351)
        assert t2.total_hours == 7.4

    def test_zero_hours_caveats(self) -> None:
        t = TimeEstimate()
        assert t.total_hours == 0.0


# ═══════════════════════════════════════════════════════════════════════
# Theme
# ═══════════════════════════════════════════════════════════════════════


class TestTheme:
    def test_minimal(self) -> None:
        t = Theme(title="Good testing practices")
        assert t.title == "Good testing practices"
        assert t.description == ""
        assert t.examples == []
        assert t.frequency == 1

    def test_with_examples(self) -> None:
        t = Theme(
            title="Test co-change",
            description="You consistently update tests alongside production code",
            examples=["commit abc123", "commit def456"],
            frequency=3,
        )
        assert t.frequency == 3
        assert len(t.examples) == 2


# ═══════════════════════════════════════════════════════════════════════
# QualitySummary
# ═══════════════════════════════════════════════════════════════════════


class TestQualitySummary:
    def test_defaults(self) -> None:
        q = QualitySummary()
        assert q.readability is None
        assert q.sample_count == 0

    def test_with_values(self) -> None:
        q = QualitySummary(
            readability=3.5,
            maintainability=4.0,
            testing=2.5,
            complexity_management=3.0,
            reliability=4.2,
            sample_count=5,
        )
        assert q.readability == 3.5
        assert q.sample_count == 5


# ═══════════════════════════════════════════════════════════════════════
# WeeklyReportData
# ═══════════════════════════════════════════════════════════════════════


class TestWeeklyReportData:
    def test_minimal(self) -> None:
        now = datetime.now(timezone.utc)
        w = WeeklyReportData(
            username="testuser",
            since=now,
            until=now,
            repos_analyzed=["owner/repo"],
        )
        assert w.username == "testuser"
        assert w.commits_analyzed == 0
        assert w.top_strengths == []
        assert w.top_improvements == []
        assert w.caveats == []
        assert w.mimo_used is False
        assert w.estimated_hours.total_hours == 0.0

    def test_with_full_data(self) -> None:
        now = datetime.now(timezone.utc)
        w = WeeklyReportData(
            username="testuser",
            since=now,
            until=now,
            repos_analyzed=["owner/repo", "owner/other"],
            commits_analyzed=15,
            estimated_hours=TimeEstimate(
                session_hours=10.0,
                diff_size_hours=8.0,
                complexity_hours=6.0,
                reconciled_hours=8.5,
                confidence=0.72,
                confidence_label="medium",
            ),
            top_strengths=[Theme(title="Good tests")],
            top_improvements=[Theme(title="Add more error handling")],
            quality_summary=QualitySummary(readability=4.0, sample_count=15),
            caveats=["Low commit count may affect accuracy"],
            mimo_used=True,
        )
        assert w.commits_analyzed == 15
        assert w.estimated_hours.total_hours == 8.5
        assert w.mimo_used is True
        assert len(w.repos_analyzed) == 2


# ═══════════════════════════════════════════════════════════════════════
# Model serialization & JSON roundtrip
# ═══════════════════════════════════════════════════════════════════════


class TestSerialization:
    """All models should roundtrip through JSON cleanly."""

    @pytest.mark.parametrize(
        "model",
        [
            ChangedFile(filename="f.py", status="modified"),
            CommitRecord(
                repo_full_name="o/r",
                sha="a" * 40,
                committed_at=datetime.now(timezone.utc),
            ),
            CommitScores(),
            CommitAnalysis(scores=CommitScores()),
            LizardMetrics(),
            CommitMetrics(commit_sha="a" * 40),
            TimeEstimate(),
            Theme(title="x"),
            QualitySummary(),
            WeeklyReportData(
                username="u",
                since=datetime.now(timezone.utc),
                until=datetime.now(timezone.utc),
                repos_analyzed=["o/r"],
            ),
        ],
    )
    def test_json_roundtrip(self, model: object) -> None:
        """model_dump -> model_validate should preserve data."""
        from pydantic import BaseModel
        assert isinstance(model, BaseModel), f"Unexpected type: {type(model)}"
        data = model.model_dump(mode="json")
        restored = model.__class__.model_validate(data)
        assert restored.model_dump(mode="json") == data
