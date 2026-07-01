"""Pydantic models for commits, diffs, analysis results, and reports."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


# ── File & Commit models ─────────────────────────────────────────────


class ChangedFile(BaseModel):
    """A single file changed in a commit."""

    filename: str
    status: str  # added | modified | removed | renamed
    additions: int = 0
    deletions: int = 0
    changes: int = 0
    patch: str | None = None
    category: str = "source"  # source | test | config | docs | generated | vendor | lockfile


class CommitRecord(BaseModel):
    """Normalised commit with metadata and file diffs."""

    repo_full_name: str
    sha: str
    parent_shas: list[str] = Field(default_factory=list)
    message: str = ""
    author_name: str | None = None
    author_email: str | None = None
    github_author_login: str | None = None
    committed_at: datetime
    files: list[ChangedFile] = Field(default_factory=list)
    is_merge: bool = False
    is_coauthored: bool = False
    identity_confidence: float = 1.0  # 0-1

    @property
    def total_additions(self) -> int:
        return sum(f.additions for f in self.files)

    @property
    def total_deletions(self) -> int:
        return sum(f.deletions for f in self.files)

    @property
    def source_files(self) -> list[ChangedFile]:
        return [f for f in self.files if f.category == "source"]

    @property
    def test_files(self) -> list[ChangedFile]:
        return [f for f in self.files if f.category == "test"]

    @property
    def has_tests(self) -> bool:
        return len(self.test_files) > 0


# ── Static metrics ───────────────────────────────────────────────────


class LizardMetrics(BaseModel):
    """Cyclomatic complexity data from lizard."""

    avg_complexity: float | None = None
    max_complexity: int | None = None
    func_count: int | None = None
    avg_nloc: float | None = None
    avg_parameters: float | None = None
    warnings: list[str] = Field(default_factory=list)


class CommitMetrics(BaseModel):
    """Heuristic / static metrics for a commit."""

    commit_sha: str
    total_additions: int = 0
    total_deletions: int = 0
    source_additions: int = 0
    source_deletions: int = 0
    test_additions: int = 0
    test_deletions: int = 0
    config_changes: int = 0
    docs_changes: int = 0
    generated_changes: int = 0
    files_changed: int = 0
    debug_additions: list[str] = Field(default_factory=list)
    todo_additions: list[str] = Field(default_factory=list)
    linter_disable_additions: list[str] = Field(default_factory=list)
    complexity_metrics: LizardMetrics | None = None
    has_test_cochange: bool = False


# ── LLM analysis results ────────────────────────────────────────────


class Finding(BaseModel):
    """A single strength or improvement finding from the LLM."""

    title: str
    evidence: str
    why_it_matters: str | None = None
    suggestion: str | None = None
    severity: str | None = None  # low | medium | high — only used for improvements


class CommitScores(BaseModel):
    """Score set per commit, 1–5 integer scale."""

    readability: int = Field(default=3, ge=1, le=5)
    maintainability: int = Field(default=3, ge=1, le=5)
    testing: int = Field(default=3, ge=1, le=5)
    complexity_management: int = Field(default=3, ge=1, le=5)
    reliability: int = Field(default=3, ge=1, le=5)


class CommitAnalysis(BaseModel):
    """LLM analysis result for a single commit."""

    summary: str = ""
    strengths: list[Finding] = Field(default_factory=list)
    improvements: list[Finding] = Field(default_factory=list)
    scores: CommitScores = Field(default_factory=CommitScores)
    confidence: str = "low"  # low | medium | high
    raw_response: str | None = None  # Keep original for debugging


# ── Time estimation ──────────────────────────────────────────────────


class TimeEstimate(BaseModel):
    """Estimated hours for a session / commit set."""

    session_hours: float = 0.0
    diff_size_hours: float = 0.0
    complexity_hours: float = 0.0
    reconciled_hours: float = 0.0
    confidence: float = 0.0  # 0-1
    confidence_label: str = "very low"
    caveats: list[str] = Field(default_factory=list)

    @property
    def total_hours(self) -> float:
        return round(self.reconciled_hours, 1)


# ── Aggregate report ─────────────────────────────────────────────────


class Theme(BaseModel):
    """A recurring theme (strength or improvement)."""

    title: str
    description: str = ""
    examples: list[str] = Field(default_factory=list)
    frequency: int = 1


class QualitySummary(BaseModel):
    """Aggregated quality scores across the week."""

    readability: float | None = None
    maintainability: float | None = None
    testing: float | None = None
    complexity_management: float | None = None
    reliability: float | None = None
    sample_count: int = 0


class WeeklyReportData(BaseModel):
    """Top-level data structure for report rendering."""

    username: str
    since: datetime
    until: datetime
    repos_analyzed: list[str]
    commits_analyzed: int = 0
    estimated_hours: TimeEstimate = Field(default_factory=TimeEstimate)
    top_strengths: list[Theme] = Field(default_factory=list)
    top_improvements: list[Theme] = Field(default_factory=list)
    quality_summary: QualitySummary = Field(default_factory=QualitySummary)
    caveats: list[str] = Field(default_factory=list)
    per_commit_results: list[dict[str, Any]] = Field(default_factory=list)
    mimo_used: bool = False
